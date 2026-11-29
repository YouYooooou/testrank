"""Verified snapshots fail closed on changing files and interrupted publication."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts.target_snapshot import (
    file_sha256, file_state, no_sidecars, publish_snapshot, readonly_snapshot,
)


class TargetSnapshotTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.destination = self.root / "targets.sqlite"

    def make_database(self, path: Path, *, destination: Path | None = None, capture: str = "2016-01-01T10:00:00+00:00") -> dict:
        report = {
            "schema_version": 1, "policy_version": "fixture-v1", "capture_completed_at": capture,
            "database": str(destination or path), "source": {"sha256": "a" * 64},
            "readiness": {"training_enabled": False},
        }
        with closing(sqlite3.connect(path)) as database, database:
            database.execute("CREATE TABLE provenance(key TEXT PRIMARY KEY,value_json TEXT)")
            database.execute("INSERT INTO provenance VALUES ('target_report',?)", (json.dumps(report),))
            database.execute("CREATE TABLE observations(value TEXT)")
            database.execute("INSERT INTO observations VALUES ('fixture')")
        return {key: report[key] for key in ("schema_version", "policy_version", "capture_completed_at")} | {
            "source_sha256": "a" * 64, "training_enabled": False,
        }

    def make_snapshot(self) -> dict:
        manifest = self.make_database(self.destination)
        manifest.update(database=self.destination.name, sha256=file_sha256(self.destination))
        self.destination.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    def test_verified_read_is_readonly_returns_named_rows_and_closes_connection(self) -> None:
        self.make_snapshot()
        before = file_sha256(self.destination)
        with readonly_snapshot(self.destination, verify_manifest=True) as database:
            self.assertIsInstance(database.execute("SELECT * FROM observations").fetchone(), sqlite3.Row)
            with self.assertRaises(sqlite3.OperationalError):
                database.execute("INSERT INTO observations VALUES ('forbidden')")
        with self.assertRaises(sqlite3.ProgrammingError):
            database.execute("SELECT 1")
        self.assertEqual(file_sha256(self.destination), before)

    def test_missing_source_is_not_created(self) -> None:
        self.assertIsNone(file_state(self.destination))
        with self.assertRaises(ValueError):
            with readonly_snapshot(self.destination):
                self.fail("Missing source opened")
        self.assertFalse(self.destination.exists())

    def test_all_empty_sqlite_sidecars_are_refused(self) -> None:
        for suffix in ("-wal", "-shm", "-journal"):
            with self.subTest(sidecar=suffix):
                path = self.root / f"source{suffix}.sqlite"
                self.make_database(path)
                sidecar = path.with_name(path.name + suffix)
                sidecar.write_bytes(b"")
                with self.assertRaises(ValueError):
                    no_sidecars(path)
                with self.assertRaises(ValueError):
                    with readonly_snapshot(path):
                        self.fail("Source with sidecar opened")
                self.assertTrue(sidecar.exists())

    def test_manifest_must_match_database_and_embedded_report(self) -> None:
        original = self.make_snapshot()
        variants = {
            "database": "another.sqlite", "schema_version": 2, "sha256": "0" * 64,
            "capture_completed_at": "2016-01-01T11:00:00+00:00", "policy_version": "other-v2",
            "source_sha256": "b" * 64, "training_enabled": True,
        }
        for key, value in variants.items():
            with self.subTest(field=key):
                manifest = dict(original)
                manifest[key] = value
                self.destination.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(ValueError):
                    with readonly_snapshot(self.destination, verify_manifest=True):
                        self.fail("Mismatched manifest accepted")

    def test_manifest_capture_requires_explicit_utc(self) -> None:
        original = self.make_snapshot()
        for capture in (None, "not-a-date", "2016-01-01T10:00:00", "2016-01-01T11:00:00+01:00"):
            with self.subTest(capture=capture):
                manifest = dict(original, capture_completed_at=capture)
                self.destination.with_suffix(".manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
                with self.assertRaises(ValueError):
                    with readonly_snapshot(self.destination, verify_manifest=True):
                        self.fail("Capture without explicit UTC accepted")

    def test_modified_database_is_not_accepted_under_its_previous_manifest(self) -> None:
        self.make_snapshot()
        with closing(sqlite3.connect(self.destination)) as database, database:
            database.execute("INSERT INTO observations VALUES ('modified')")
        with self.assertRaises(ValueError):
            with readonly_snapshot(self.destination, verify_manifest=True):
                self.fail("Modified snapshot accepted")

    def test_absent_or_corrupt_manifest_is_refused(self) -> None:
        self.make_database(self.destination)
        with self.assertRaises((ValueError, FileNotFoundError)):
            with readonly_snapshot(self.destination, verify_manifest=True):
                self.fail("Missing manifest accepted")
        self.destination.with_suffix(".manifest.json").write_bytes(b"{invalid-json")
        with self.assertRaises(ValueError):
            with readonly_snapshot(self.destination, verify_manifest=True):
                self.fail("Corrupt manifest accepted")

    def test_manifest_change_while_reading_is_detected_on_exit(self) -> None:
        self.make_snapshot()
        manifest_path = self.destination.with_suffix(".manifest.json")
        with self.assertRaises(ValueError):
            with readonly_snapshot(self.destination, verify_manifest=True):
                manifest_path.write_bytes(manifest_path.read_bytes() + b"\n")

    def test_publication_replaces_closed_pair_and_does_not_modify_supplied_manifest(self) -> None:
        self.make_snapshot()
        building = self.root / "building.sqlite"
        manifest = self.make_database(building, destination=self.destination, capture="2017-01-01T10:00:00+00:00")
        original = dict(manifest)
        manifest_path = self.destination.with_suffix(".manifest.json")
        published = publish_snapshot(
            building, self.destination, manifest,
            expected_database_state=file_state(self.destination),
            expected_manifest_state=file_state(manifest_path),
        )
        self.assertEqual(manifest, original)
        self.assertFalse(building.exists())
        self.assertEqual(published["sha256"], file_sha256(self.destination))
        self.assertEqual(published["database"], self.destination.name)
        self.assertEqual(json.loads(manifest_path.read_text(encoding="utf-8")), published)
        with readonly_snapshot(self.destination, verify_manifest=True) as database:
            self.assertEqual(database.execute("SELECT COUNT(*) FROM observations").fetchone()[0], 1)
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_changed_destination_or_manifest_preserves_existing_pair(self) -> None:
        self.make_snapshot()
        manifest_path = self.destination.with_suffix(".manifest.json")
        before = self.destination.read_bytes(), manifest_path.read_bytes()
        for changed in ("database", "manifest"):
            with self.subTest(changed=changed):
                building = self.root / f"building-{changed}.sqlite"
                manifest = self.make_database(building, destination=self.destination)
                with self.assertRaises(ValueError):
                    publish_snapshot(
                        building, self.destination, manifest,
                        expected_database_state=None if changed == "database" else file_state(self.destination),
                        expected_manifest_state=None if changed == "manifest" else file_state(manifest_path),
                    )
                self.assertEqual((self.destination.read_bytes(), manifest_path.read_bytes()), before)
                self.assertTrue(building.exists())

    def test_empty_destination_sidecar_blocks_replacement(self) -> None:
        self.make_snapshot()
        before = self.destination.read_bytes()
        building = self.root / "building.sqlite"
        manifest = self.make_database(building, destination=self.destination)
        self.destination.with_name(self.destination.name + "-journal").write_bytes(b"")
        with self.assertRaises(ValueError):
            publish_snapshot(
                building, self.destination, manifest,
                expected_database_state=file_state(self.destination),
                expected_manifest_state=file_state(self.destination.with_suffix(".manifest.json")),
            )
        self.assertEqual(self.destination.read_bytes(), before)
        self.assertTrue(building.exists())

    def test_interrupted_second_replacement_leaves_a_pair_readers_refuse(self) -> None:
        self.make_snapshot()
        building = self.root / "building.sqlite"
        manifest = self.make_database(building, destination=self.destination, capture="2017-01-01T10:00:00+00:00")
        manifest_path = self.destination.with_suffix(".manifest.json")
        original_replace = Path.replace

        def interrupted_replace(source: Path, target: Path):
            if Path(target).resolve() == manifest_path.resolve():
                raise OSError("Synthetic interruption before replacing manifest")
            return original_replace(source, target)

        with patch.object(Path, "replace", interrupted_replace):
            with self.assertRaises(OSError):
                publish_snapshot(
                    building, self.destination, manifest,
                    expected_database_state=file_state(self.destination),
                    expected_manifest_state=file_state(manifest_path),
                )
        with self.assertRaises(ValueError):
            with readonly_snapshot(self.destination, verify_manifest=True):
                self.fail("Interrupted publication accepted")
        self.assertEqual(list(self.root.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
