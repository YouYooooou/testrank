"""Read verified SQLite snapshots and publish a database/manifest pair defensively.

The database and manifest are replaced separately. An interruption between those
operations leaves an inconsistent pair, which verified readers refuse to use.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from typing import Iterator


def file_state(path: Path) -> tuple[int, int] | None:
    """Return size and nanosecond modification time without creating the path."""
    try:
        state = Path(path).stat()
    except FileNotFoundError:
        return None
    return state.st_size, state.st_mtime_ns


def no_sidecars(path: Path) -> None:
    """Require a closed, checkpointed SQLite file, including empty sidecars."""
    path = Path(path)
    for suffix in ("-wal", "-shm", "-journal"):
        if path.with_name(path.name + suffix).exists():
            raise ValueError(f"SQLite sidecar present; use a closed, checkpointed database: {path.name}{suffix}")


def file_sha256(path: Path) -> str:
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _manifest_fields(manifest: object, database: Path) -> dict:
    if not isinstance(manifest, dict):
        raise ValueError("Snapshot manifest must be a JSON object")
    if type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1:
        raise ValueError("Unsupported snapshot manifest schema")
    if manifest.get("database") != database.name:
        raise ValueError("Snapshot manifest identifies another database")
    if not isinstance(manifest.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", manifest["sha256"]):
        raise ValueError("Snapshot manifest has no valid SHA-256")
    capture = manifest.get("capture_completed_at")
    if not isinstance(capture, str):
        raise ValueError("Snapshot manifest has no capture timestamp")
    try:
        parsed = datetime.fromisoformat(capture)
    except ValueError as exc:
        raise ValueError("Invalid snapshot capture timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("Snapshot capture timestamp must explicitly use UTC")
    return manifest


def _report_matches(database: sqlite3.Connection, path: Path, manifest: dict) -> None:
    try:
        row = database.execute("SELECT value_json FROM provenance WHERE key='target_report'").fetchone()
        report = json.loads(row[0]) if row else None
    except (sqlite3.Error, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Snapshot has no valid target report provenance") from exc
    if not isinstance(report, dict):
        raise ValueError("Snapshot has no target report provenance")
    if type(report.get("schema_version")) is not int or report["schema_version"] != manifest["schema_version"]:
        raise ValueError("Manifest schema differs from target report provenance")
    if report.get("capture_completed_at") != manifest["capture_completed_at"]:
        raise ValueError("Manifest capture differs from target report provenance")
    report_database = report.get("database")
    if not isinstance(report_database, str) or Path(report_database).name != path.name:
        raise ValueError("Manifest database differs from target report provenance")
    if "policy_version" in manifest and report.get("policy_version") != manifest["policy_version"]:
        raise ValueError("Manifest policy differs from target report provenance")
    if "source_sha256" in manifest:
        source = report.get("source")
        if not isinstance(source, dict) or source.get("sha256") != manifest["source_sha256"]:
            raise ValueError("Manifest source differs from target report provenance")
    if "training_enabled" in manifest:
        readiness = report.get("readiness")
        if (not isinstance(readiness, dict)
                or type(manifest["training_enabled"]) is not bool
                or readiness.get("training_enabled") is not manifest["training_enabled"]):
            raise ValueError("Manifest readiness differs from target report provenance")


@contextmanager
def readonly_snapshot(path: Path, *, verify_manifest: bool = False) -> Iterator[sqlite3.Connection]:
    """Yield a read-only transaction, rejecting changing files and inconsistent pairs."""
    path = Path(path).resolve()
    before = file_state(path)
    if before is None or not path.is_file():
        raise ValueError(f"Snapshot database not found: {path}")
    no_sidecars(path)
    manifest_path = path.with_suffix(".manifest.json")
    manifest_state = None
    manifest_bytes = None
    manifest = None
    if verify_manifest:
        manifest_state = file_state(manifest_path)
        try:
            manifest_bytes = manifest_path.read_bytes()
            manifest = _manifest_fields(json.loads(manifest_bytes), path)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Snapshot manifest is not valid JSON") from exc
        if file_state(manifest_path) != manifest_state:
            raise ValueError("Snapshot manifest changed while it was read")
        if file_sha256(path) != manifest["sha256"]:
            raise ValueError("Snapshot database does not match its manifest SHA-256")
        if file_state(path) != before:
            raise ValueError("Snapshot database changed while it was verified")

    database = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    database.row_factory = sqlite3.Row
    try:
        database.execute("BEGIN")
        database.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()
        no_sidecars(path)
        if file_state(path) != before:
            raise ValueError("Snapshot database changed before its transaction opened")
        if verify_manifest:
            _report_matches(database, path, manifest)
        yield database
    finally:
        database.close()
        no_sidecars(path)
        if file_state(path) != before:
            raise ValueError("Snapshot database changed during reading")
        if verify_manifest:
            if (file_state(manifest_path) != manifest_state
                    or manifest_path.read_bytes() != manifest_bytes):
                raise ValueError("Snapshot manifest changed during reading")
            if file_sha256(path) != manifest["sha256"]:
                raise ValueError("Snapshot database changed during reading")


def publish_snapshot(
    building: Path,
    destination: Path,
    manifest: dict,
    *,
    expected_database_state: tuple[int, int] | None,
    expected_manifest_state: tuple[int, int] | None,
) -> dict:
    """Publish a closed database then its manifest after validating both inputs.

    These are two separate replacements. Readers verify the pair and fail closed
    if publication is interrupted between the two operations.
    """
    building, destination = Path(building).resolve(), Path(destination).resolve()
    manifest_path = destination.with_suffix(".manifest.json")
    if building in (destination, manifest_path):
        raise ValueError("Building database must be separate from published files")
    if not building.is_file():
        raise ValueError(f"Building database not found: {building}")
    destination.parent.mkdir(parents=True, exist_ok=True)

    def unchanged_destination() -> None:
        no_sidecars(destination)
        if file_state(destination) != expected_database_state:
            raise ValueError("Destination database changed; existing file preserved")
        if file_state(manifest_path) != expected_manifest_state:
            raise ValueError("Destination manifest changed; existing file preserved")

    unchanged_destination()
    no_sidecars(building)
    building_state = file_state(building)
    published = dict(manifest)
    published.update(database=destination.name, sha256=file_sha256(building))
    _manifest_fields(published, destination)
    with readonly_snapshot(building) as database:
        _report_matches(database, destination, published)
    if file_state(building) != building_state:
        raise ValueError("Building database changed during publication validation")

    temporary_manifest: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=destination.parent,
            prefix=destination.name + ".manifest-", suffix=".tmp", delete=False,
        ) as temporary:
            temporary_manifest = Path(temporary.name)
            json.dump(published, temporary, ensure_ascii=False, indent=2, allow_nan=False)
            temporary.write("\n")
            temporary.flush()
            os.fsync(temporary.fileno())
        unchanged_destination()
        no_sidecars(building)
        if file_state(building) != building_state:
            raise ValueError("Building database changed before publication")
        building.replace(destination)
        temporary_manifest.replace(manifest_path)
        return published
    finally:
        if temporary_manifest is not None:
            temporary_manifest.unlink(missing_ok=True)
