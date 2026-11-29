"""Freeze simple comparison orders from pre-execution history and a Git diff.

No order is applied to Surefire and no outcome from the current run is read.
The name heuristic is the maximum Jaccard overlap of ASCII CamelCase tokens
between a candidate's simple name and changed Java filenames, dropping a final
Test/Tests suffix on both sides. It does not establish a code dependency.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


POLICY = "local-comparison-plan-v1"
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SEED = 20261101
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
FULL_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})\Z")
QUALIFIED_CLASS = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+\Z")
TOKEN = re.compile(r"[A-Z]+(?=[A-Z][a-z]|[^A-Za-z]|$)|[A-Z]?[a-z]+|[0-9]+")
DIFF_OPTIONS = ("--no-ext-diff", "--no-textconv", "--no-renames", "--diff-algorithm=myers")


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _classes(classes: list[str]) -> list[str]:
    if not isinstance(classes, (list, tuple)) or not 1 <= len(classes) <= 1000:
        raise ValueError("Provide 1 to 1000 explicit qualified class names")
    if any(not isinstance(name, str) or len(name) > 500 or not QUALIFIED_CLASS.fullmatch(name) for name in classes):
        raise ValueError("Comparison candidates require qualified ASCII class names")
    if len(set(classes)) != len(classes):
        raise ValueError("Comparison candidates must be unique")
    return list(classes)


def _rows_by_class(rows: list[dict], classes: list[str], description: str) -> dict[str, dict]:
    if not isinstance(rows, (list, tuple)) or any(not isinstance(row, dict) for row in rows):
        raise ValueError(f"{description} must contain one row per candidate")
    result = {}
    for row in rows:
        name = row.get("classname")
        if not isinstance(name, str) or name not in classes or name in result:
            raise ValueError(f"{description} has a duplicate or unexpected candidate")
        result[name] = row
    if set(result) != set(classes):
        raise ValueError(f"{description} must cover the exact candidate population")
    return result


def _finite_nonnegative(value, description: str) -> None:
    try:
        valid = not isinstance(value, bool) and isinstance(value, (float, int)) and math.isfinite(value) and value >= 0
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError(f"{description} must be finite and nonnegative")


def _seed(seed: int) -> None:
    if type(seed) is not int or not 0 <= seed <= 2**63 - 1:
        raise ValueError("The random comparison seed must be an integer from 0 to 2**63-1")


def build_orders(classes: list[str], features: list[dict], class_change_features: list[dict],
                 seed: int = DEFAULT_SEED) -> dict:
    """Return five exact permutations; all score ties preserve selector order.

    The seeded order sorts SHA-256(canonical JSON [seed, classname]), avoiding
    global RNG state or a dependency on Python's shuffle implementation.
    Historical failure means at least one admissible earlier failure, without
    making an additional claim about its recency.
    """
    classes = _classes(classes)
    _seed(seed)
    history = _rows_by_class(features, classes, "History features")
    changes = _rows_by_class(class_change_features, classes, "Change features")
    for name in classes:
        row = history[name]
        failed = row.get("failed_history_count")
        if type(failed) is not int or failed < 0:
            raise ValueError("failed_history_count must be a nonnegative integer")
        if "history_count" in row and (type(row["history_count"]) is not int or row["history_count"] < failed):
            raise ValueError("History counts are inconsistent")
        if "mean_duration_seconds" not in row:
            raise ValueError("History duration must be explicit, including NULL when unknown")
        duration = row["mean_duration_seconds"]
        if duration is not None:
            _finite_nonnegative(duration, "Historical mean duration")
        score = changes[name].get("name_proximity_score")
        _finite_nonnegative(score, "Name proximity")
        if score > 1:
            raise ValueError("Name proximity must be between zero and one")
    position = {name: index for index, name in enumerate(classes)}
    return {
        "selector_declared": list(classes),
        "random_seeded": sorted(classes, key=lambda name: (_digest([seed, name]), position[name])),
        "history_failure_first": sorted(classes, key=lambda name: (
            not bool(history[name]["failed_history_count"]), position[name])),
        "short_history_duration_first": sorted(classes, key=lambda name: (
            history[name]["mean_duration_seconds"] is None,
            history[name]["mean_duration_seconds"] if history[name]["mean_duration_seconds"] is not None else 0,
            position[name])),
        "changed_name_proximity_first": sorted(classes, key=lambda name: (
            -changes[name]["name_proximity_score"], position[name])),
    }


def _git_environment() -> dict[str, str]:
    environment = os.environ.copy()
    environment.update({"GIT_NO_REPLACE_OBJECTS": "1", "GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0",
                        "GIT_ALLOW_PROTOCOL": ""})
    # Also apply the network restriction to the collector's Git subprocesses.
    try:
        count = int(environment.get("GIT_CONFIG_COUNT", "0"))
    except ValueError:
        raise ValueError("Invalid inherited Git configuration count") from None
    if not 0 <= count <= 10000:
        raise ValueError("Unsupported inherited Git configuration count")
    environment.update({"GIT_CONFIG_COUNT": str(count + 1), f"GIT_CONFIG_KEY_{count}": "protocol.allow",
                        f"GIT_CONFIG_VALUE_{count}": "never"})
    return environment


def _snapshot(repository: Path) -> dict:
    # Reuse the collector's exact context contract in a small isolated worker.
    # Its children inherit the safe Git environment, without temporarily
    # changing os.environ in the runner or affecting concurrent Python threads.
    environment = _git_environment()
    environment["PYTHONIOENCODING"] = "utf-8"
    code = ("import json,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); "
            "from ml.scripts.collect_prospective import _snapshot; "
            "print(json.dumps(_snapshot(Path(sys.argv[2])),ensure_ascii=False))")
    result = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT), str(repository)],
                            env=environment, stdin=subprocess.DEVNULL, capture_output=True, timeout=180)
    if len(result.stdout) > MAX_OUTPUT_BYTES:
        raise ValueError("Git context snapshot exceeds the 8 MiB output limit")
    if result.returncode:
        raise ValueError("Git context check failed: " + result.stderr.decode("utf-8", "replace").strip()[-2000:])
    return json.loads(_decode(result.stdout))


def _git_bytes(repository: Path, *arguments: str) -> bytes:
    result = subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "-c", "protocol.allow=never",
         "-C", str(repository), *arguments],
        env=_git_environment(), stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
    )
    if len(result.stdout) > MAX_OUTPUT_BYTES:
        raise ValueError("Git comparison exceeds the 8 MiB output limit")
    if result.returncode:
        message = result.stderr.decode("utf-8", "replace").strip()[:2000]
        raise ValueError(f"Git comparison failed: {message}")
    return result.stdout


def _decode(value: bytes) -> str:
    try:
        return value.decode("utf-8", "strict")
    except UnicodeDecodeError:
        raise ValueError("Comparison paths and metadata must be valid UTF-8") from None


def _nul_fields(data: bytes) -> list[bytes]:
    if not data:
        return []
    if not data.endswith(b"\0"):
        raise ValueError("Git comparison output must be NUL terminated")
    return data[:-1].split(b"\0")


def _parse_name_status(data: bytes) -> dict[str, str]:
    fields = _nul_fields(data)
    if len(fields) % 2:
        raise ValueError("Malformed Git name-status output")
    result = {}
    for index in range(0, len(fields), 2):
        status, path = _decode(fields[index]), _decode(fields[index + 1])
        if status not in ("A", "M", "D", "T") or not path or path in result:
            raise ValueError("Unexpected Git status or duplicate/empty path")
        result[path] = status
    return result


def _parse_numstat(data: bytes) -> dict[str, dict]:
    result = {}
    for record in _nul_fields(data):
        fields = record.split(b"\t", 2)
        if len(fields) != 3:
            raise ValueError("Malformed Git numstat output")
        added, deleted, raw_path = fields
        path = _decode(raw_path)
        if not path or path in result:
            raise ValueError("Duplicate or empty Git numstat path")
        binary = added == deleted == b"-"
        if not binary and (not re.fullmatch(rb"[0-9]+", added) or not re.fullmatch(rb"[0-9]+", deleted)):
            raise ValueError("Invalid Git line counts")
        result[path] = {"added_lines": None if binary else int(added),
                        "deleted_lines": None if binary else int(deleted), "binary": binary}
    return result


def _name_tokens(name: str) -> set[str]:
    stem = re.sub(r"Tests?$", "", name)
    return {token.lower() for token in TOKEN.findall(stem)}


def _change_features(classes: list[str], files: list[dict]) -> list[dict]:
    java_names = [(file["path"], _name_tokens(PurePosixPath(file["path"]).name[:-5]))
                  for file in files if file["is_java"]]
    result = []
    for name in classes:
        tokens = _name_tokens(name.rsplit(".", 1)[1])
        scored = [(path, len(tokens & changed) / len(tokens | changed) if tokens | changed else 0.0)
                  for path, changed in java_names]
        score = max((value for _, value in scored), default=0.0)
        result.append({"classname": name, "name_tokens": sorted(tokens), "name_proximity_score": score,
                       "best_matching_paths": [path for path, value in scored if score > 0 and value == score],
                       "changed_java_file_count": len(java_names)})
    return result


def prepare_comparison_plan(repository: Path, base_sha: str, head_sha: str, pom_sha256: str,
                            classes: list[str], features: list[dict], seed: int = DEFAULT_SEED) -> dict:
    """Read an immutable first-parent diff and verify the working context twice.

    Git's text/binary classification and line counts still depend on its local
    configuration and attributes. Name proximity is a filename heuristic only.
    Untracked inputs follow the collector's inventory contract; ignored inputs
    and the complete effective Maven environment are not certified.
    """
    classes = _classes(classes)
    _seed(seed)
    if any(not isinstance(sha, str) or not FULL_SHA.fullmatch(sha) for sha in (base_sha, head_sha)):
        raise ValueError("Base and head require complete lowercase Git object IDs")
    if not isinstance(pom_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", pom_sha256):
        raise ValueError("The expected POM requires a complete SHA-256")
    repository = Path(repository).resolve()
    before = _snapshot(repository)
    if before["head_sha"] != head_sha or before["pom_sha256"] != pom_sha256:
        raise ValueError("Git HEAD or POM does not match the recorded run context")
    for sha in (base_sha, head_sha):
        if _git_bytes(repository, "cat-file", "-t", sha).strip() != b"commit":
            raise ValueError("Base and head must identify commit objects, not tags or blobs")
    header = _git_bytes(repository, "cat-file", "-p", head_sha).split(b"\n\n", 1)[0]
    parents = [_decode(line[7:]) for line in header.splitlines() if line.startswith(b"parent ")]
    if not parents or parents[0] != base_sha:
        raise ValueError("Comparison base must be exactly the head commit's first parent")
    statuses = _parse_name_status(_git_bytes(repository, "diff", *DIFF_OPTIONS, "--name-status", "-z", base_sha, head_sha, "--"))
    counts = _parse_numstat(_git_bytes(repository, "diff", *DIFF_OPTIONS, "--numstat", "-z", base_sha, head_sha, "--"))
    if set(statuses) != set(counts):
        raise ValueError("Git changed-file and line-count inventories do not agree")
    files = [{"path": path, "status": statuses[path], **counts[path], "is_java": path.endswith(".java")}
             for path in sorted(statuses)]
    git_version = _decode(_git_bytes(repository, "--version")).strip()
    if not git_version.startswith("git version "):
        raise ValueError("Cannot identify the Git version")
    change = {"base_sha": base_sha, "head_sha": head_sha, "base_meaning": "exact_first_parent",
              "files": files, "file_count": len(files), "java_file_count": sum(file["is_java"] for file in files),
              "binary_file_count": sum(file["binary"] for file in files),
              "added_lines_known": sum(file["added_lines"] for file in files if not file["binary"]),
              "deleted_lines_known": sum(file["deleted_lines"] for file in files if not file["binary"]),
              "line_counts_complete": all(not file["binary"] for file in files),
              "git_version": git_version,
              "git_options": {"diff": list(DIFF_OPTIONS), "paths": "UTF-8, NUL separated",
                              "replace_objects": False, "lazy_fetch": False, "protocol_allow": "never",
                              "allowed_protocols": []}}
    change["snapshot_sha256"] = _digest(change)
    class_changes = _change_features(classes, files)
    orders = build_orders(classes, features, class_changes, seed)
    if _snapshot(repository) != before:
        raise ValueError("Git working context changed while preparing comparison orders")
    return {"policy_version": POLICY, "seed": seed, "change": change,
            "class_change_features": class_changes, "orders": orders,
            "random_method": "sha256-canonical-json-seed-classname-v1",
            "name_proximity_method": "maximum Jaccard of ASCII CamelCase filename/name tokens, dropping Test/Tests suffix",
            "ordering_applied": False, "model_used": False,
            "limits": ["Declared and simulated orders do not establish Surefire's actual execution order.",
                       "Name overlap does not establish a dependency or predict an observed failure.",
                       "Git text/binary classification and line counts depend on configuration and attributes.",
                       "Ignored inputs and the complete effective Maven environment are not certified."]}
