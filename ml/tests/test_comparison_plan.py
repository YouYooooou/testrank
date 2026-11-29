"""Comparison plans use temporary Git repositories and never launch Maven."""

import copy
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts import comparison_plan as plans


class ComparisonOrderTests(unittest.TestCase):
    def setUp(self):
        self.classes = ["example.ZedTest", "example.AlphaTest", "example.BetaTest", "example.OtherTest"]
        self.features = [
            {"classname": self.classes[0], "history_count": 2, "failed_history_count": 0, "mean_duration_seconds": None},
            {"classname": self.classes[1], "history_count": 2, "failed_history_count": 1, "mean_duration_seconds": 3.0},
            {"classname": self.classes[2], "history_count": 4, "failed_history_count": 2, "mean_duration_seconds": 0.0},
            {"classname": self.classes[3], "history_count": 0, "failed_history_count": 0, "mean_duration_seconds": 3.0},
        ]
        self.changes = [{"classname": name, "name_proximity_score": score}
                        for name, score in zip(self.classes, (0, 0.5, 0.5, 1))]

    def test_five_exact_orders_and_stable_score_ties(self):
        orders = plans.build_orders(self.classes, self.features, self.changes)
        self.assertEqual(set(orders), {"selector_declared", "random_seeded", "history_failure_first",
                                      "short_history_duration_first", "changed_name_proximity_first"})
        for name, order in orders.items():
            with self.subTest(order=name):
                self.assertCountEqual(order, self.classes)
                self.assertEqual(len(order), len(set(order)))
        self.assertEqual(orders["selector_declared"], self.classes)
        self.assertEqual(orders["history_failure_first"], [self.classes[i] for i in (1, 2, 0, 3)])
        self.assertEqual(orders["short_history_duration_first"], [self.classes[i] for i in (2, 1, 3, 0)])
        self.assertEqual(orders["changed_name_proximity_first"], [self.classes[i] for i in (3, 1, 2, 0)])

    def test_seeded_order_is_recordable_deterministic_and_does_not_touch_global_rng(self):
        old_state = random.getstate()
        expected = sorted(self.classes, key=lambda name: hashlib.sha256(
            json.dumps([20261101, name], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        first = plans.build_orders(self.classes, self.features, self.changes)
        second = plans.build_orders(list(reversed(self.classes)), list(reversed(self.features)), list(reversed(self.changes)))
        self.assertEqual(first["random_seeded"], expected)
        self.assertEqual(second["random_seeded"], expected)
        self.assertEqual(random.getstate(), old_state)

    def test_inputs_are_not_mutated_and_returned_orders_are_independent(self):
        before = copy.deepcopy((self.classes, self.features, self.changes))
        result = plans.build_orders(self.classes, self.features, self.changes)
        self.assertEqual((self.classes, self.features, self.changes), before)
        result["selector_declared"].clear()
        self.assertEqual(len(self.classes), 4)
        self.assertEqual(len(result["random_seeded"]), 4)

    def test_population_counts_scores_and_unknown_duration_must_be_explicit(self):
        cases = []
        cases.append((self.classes + [self.classes[0]], self.features, self.changes, 1))
        cases.append((["Unqualified"], self.features, self.changes, 1))
        cases.append((self.classes, self.features[:-1], self.changes, 1))
        cases.append((self.classes, self.features + [self.features[0]], self.changes, 1))
        cases.append((self.classes, self.features, self.changes[:-1], 1))
        cases.append((self.classes, self.features, self.changes, True))
        cases.append((self.classes, self.features, self.changes, -1))
        cases.append((self.classes, self.features, self.changes, 2**63))
        for value in (-1, float("inf"), float("nan"), True, 10**1000):
            features = copy.deepcopy(self.features)
            features[0]["mean_duration_seconds"] = value
            cases.append((self.classes, features, self.changes, 1))
        for value in (-1, 1.1, float("nan"), None, True):
            changes = copy.deepcopy(self.changes)
            changes[0]["name_proximity_score"] = value
            cases.append((self.classes, self.features, changes, 1))
        for value in (-1, 0.5, True, 3):
            features = copy.deepcopy(self.features)
            features[0]["failed_history_count"] = value
            cases.append((self.classes, features, self.changes, 1))
        features = copy.deepcopy(self.features)
        del features[0]["mean_duration_seconds"]
        cases.append((self.classes, features, self.changes, 1))
        for index, arguments in enumerate(cases):
            with self.subTest(case=index), self.assertRaises(ValueError):
                plans.build_orders(*arguments)
        for seed in (0, 2**63 - 1):
            self.assertCountEqual(plans.build_orders(self.classes, self.features, self.changes, seed)["random_seeded"], self.classes)


class GitComparisonPlanTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.repository = (Path(self.temporary.name) / "repository with spaces").resolve()
        self.repository.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "core.autocrlf", "false")
        self.write("pom.xml", b"<project/>\n")
        self.write(".gitignore", b"target/\n")
        self.write("src/main/java/Widget.java", b"class Widget { int oldValue; }\n")
        self.write("README.md", b"old readme\n")
        self.base = self.commit("base")
        self.write("src/main/java/Widget.java", b"class Widget { int newValue; }\n")
        self.write("src/main/java/Other Value.java", b"class OtherValue {}\n")
        self.write("notes/échantillon.txt", "UTF-8 fixture\n".encode())
        self.write("binary.bin", b"\x00\x01\xff")
        self.head = self.commit("head")
        self.pom_sha256 = hashlib.sha256((self.repository / "pom.xml").read_bytes()).hexdigest()
        self.classes = ["example.OtherValueTest", "example.WidgetTest", "example.UnrelatedTest"]
        self.features = [{"classname": name, "history_count": 0, "failed_history_count": 0,
                          "mean_duration_seconds": None} for name in self.classes]

    def git(self, *arguments, data=None):
        result = subprocess.run(["git", "-C", str(self.repository), *arguments], input=data,
                                capture_output=True, check=True)
        return result.stdout.decode("utf-8").strip()

    def write(self, relative, content):
        path = self.repository / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def commit(self, message):
        self.git("add", "--all")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def plan(self, **options):
        arguments = {"repository": self.repository, "base_sha": self.base, "head_sha": self.head,
                     "pom_sha256": self.pom_sha256, "classes": self.classes, "features": self.features}
        arguments.update(options)
        return plans.prepare_comparison_plan(**arguments)

    def test_commit_diff_binary_counts_name_scores_hash_and_no_worktree_changes(self):
        before = plans._snapshot(self.repository)
        result = self.plan()
        self.assertEqual(plans._snapshot(self.repository), before)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(result["policy_version"], "local-comparison-plan-v1")
        self.assertIs(result["ordering_applied"], False)
        self.assertIs(result["model_used"], False)
        change = result["change"]
        files = {row["path"]: row for row in change["files"]}
        self.assertEqual(files["binary.bin"]["added_lines"], None)
        self.assertEqual(files["binary.bin"]["deleted_lines"], None)
        self.assertIs(files["binary.bin"]["binary"], True)
        self.assertEqual(files["src/main/java/Widget.java"]["status"], "M")
        self.assertEqual(files["src/main/java/Widget.java"]["added_lines"], 1)
        self.assertIn("notes/échantillon.txt", files)
        self.assertEqual(change["java_file_count"], 2)
        self.assertIs(change["line_counts_complete"], False)
        unhashed = {key: value for key, value in change.items() if key != "snapshot_sha256"}
        digest = hashlib.sha256(json.dumps(unhashed, ensure_ascii=False, sort_keys=True,
                                          separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        self.assertEqual(change["snapshot_sha256"], digest)
        scores = {row["classname"]: row for row in result["class_change_features"]}
        self.assertEqual(scores["example.WidgetTest"]["name_proximity_score"], 1)
        self.assertEqual(scores["example.OtherValueTest"]["name_proximity_score"], 1)
        self.assertEqual(scores["example.UnrelatedTest"]["name_proximity_score"], 0)
        self.assertEqual(result["orders"]["changed_name_proximity_first"], self.classes)
        self.assertIn("--diff-algorithm=myers", change["git_options"]["diff"])

    def test_readme_only_change_has_zero_java_overlap_not_unknown(self):
        previous = self.head
        self.write("README.md", b"new readme\n")
        self.head = self.commit("readme only")
        result = self.plan(base_sha=previous)
        self.assertEqual(result["change"]["java_file_count"], 0)
        self.assertEqual([row["name_proximity_score"] for row in result["class_change_features"]], [0, 0, 0])
        self.assertEqual(result["orders"]["changed_name_proximity_first"], self.classes)

    def test_rename_is_recorded_as_delete_and_add(self):
        previous = self.head
        self.git("mv", "src/main/java/Widget.java", "src/main/java/Renamed.java")
        self.head = self.commit("rename")
        result = self.plan(base_sha=previous)
        self.assertEqual({row["path"]: row["status"] for row in result["change"]["files"]}, {
            "src/main/java/Widget.java": "D", "src/main/java/Renamed.java": "A"})

    def test_only_full_commit_ids_and_exact_first_parent_are_accepted(self):
        invalid = ({"base_sha": "HEAD^"}, {"base_sha": self.base[:12]}, {"head_sha": "HEAD"},
                   {"head_sha": self.head[:12]}, {"base_sha": self.head}, {"pom_sha256": "bad"},
                   {"head_sha": self.base})
        for options in invalid:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.plan(**options)
        self.git("tag", "-a", "fixture-tag", "-m", "not a commit object", self.base)
        tag_sha = self.git("rev-parse", "fixture-tag")
        with self.assertRaises(ValueError):
            self.plan(base_sha=tag_sha)
        with self.assertRaises(ValueError):
            self.plan(base_sha="a" * 40)

    def test_older_ancestor_and_merge_second_parent_are_not_first_parent(self):
        older = self.base
        middle = self.head
        self.write("README.md", b"third\n")
        self.head = self.commit("third")
        with self.assertRaises(ValueError):
            self.plan(base_sha=older)
        self.plan(base_sha=middle)
        tree = self.git("rev-parse", "HEAD^{tree}")
        merge = self.git("commit-tree", tree, "-p", self.head, "-p", older, data=b"merge fixture\n")
        self.git("reset", "--hard", merge)
        self.head = merge
        with self.assertRaises(ValueError):
            self.plan(base_sha=older)

    def test_dirty_or_wrong_pom_context_is_refused(self):
        with self.assertRaises(ValueError):
            self.plan(pom_sha256="0" * 64)
        self.write("README.md", b"dirty worktree\n")
        with self.assertRaises(ValueError):
            self.plan()

    def test_context_is_rechecked_after_git_read(self):
        real_snapshot = plans._snapshot
        before = real_snapshot(self.repository)
        changed = copy.deepcopy(before)
        changed["head_sha"] = "0" * 40
        with patch.object(plans, "_snapshot", side_effect=[before, changed]):
            with self.assertRaises(ValueError):
                self.plan()

    def test_replace_refs_do_not_change_the_commit_diff(self):
        original = self.plan()
        replacement = self.git("commit-tree", self.git("rev-parse", self.base + "^{tree}"),
                               "-p", self.base, data=b"replacement fixture\n")
        self.git("replace", self.head, replacement)
        # Snapshot is still checked against the real clean worktree. Only Git's
        # interpreted diff/parent graph would have changed without the guard.
        actual = self.plan()
        self.assertEqual(actual["change"]["files"], original["change"]["files"])
        self.assertEqual(actual["change"]["snapshot_sha256"], original["change"]["snapshot_sha256"])

    def test_git_child_environment_disables_fetch_replace_and_external_diff(self):
        original_run = subprocess.run
        calls = []
        def observed_run(command, **options):
            if "--no-replace-objects" in command:
                calls.append((command, options["env"]))
            return original_run(command, **options)
        before = dict(os.environ)
        with patch.object(plans.subprocess, "run", side_effect=observed_run):
            self.plan()
        self.assertEqual(dict(os.environ), before)
        self.assertTrue(calls)
        for command, environment in calls:
            self.assertEqual(environment["GIT_NO_REPLACE_OBJECTS"], "1")
            self.assertEqual(environment["GIT_NO_LAZY_FETCH"], "1")
            self.assertEqual(environment["GIT_ALLOW_PROTOCOL"], "")
            self.assertIn("protocol.allow=never", command)
            if "diff" in command:
                for option in plans.DIFF_OPTIONS:
                    self.assertIn(option, command)


class GitOutputParsingTests(unittest.TestCase):
    def test_git_and_context_snapshot_outputs_are_bounded(self):
        result = subprocess.CompletedProcess([], 0, stdout=b"x" * (plans.MAX_OUTPUT_BYTES + 1), stderr=b"")
        with patch.object(plans.subprocess, "run", return_value=result):
            with self.assertRaises(ValueError):
                plans._git_bytes(Path.cwd(), "--version")
            with self.assertRaises(ValueError):
                plans._snapshot(Path.cwd())

    def test_nul_paths_preserve_spaces_tabs_newlines_and_utf8(self):
        paths = ["space name.java", "tab\tname.java", "line\nname.java", "échantillon.java"]
        statuses = b"".join(b"M\0" + path.encode() + b"\0" for path in paths)
        counts = b"".join(b"12\t3\t" + path.encode() + b"\0" for path in paths)
        self.assertEqual(plans._parse_name_status(statuses), {path: "M" for path in paths})
        parsed = plans._parse_numstat(counts)
        self.assertEqual(list(parsed), paths)
        for value in parsed.values():
            self.assertEqual(value, {"added_lines": 12, "deleted_lines": 3, "binary": False})

    def test_malformed_outputs_and_non_utf8_are_not_silently_interpreted(self):
        for data in (b"M\0path", b"M\0", b"R100\0old\0new\0", b"M\0same\0M\0same\0", b"M\0\xff\0"):
            with self.subTest(status=data), self.assertRaises(ValueError):
                plans._parse_name_status(data)
        for data in (b"1\t2\tpath", b"1\tpath\0", b"-\t0\tpath\0", b"-1\t2\tpath\0", b"0\t0\t\xff\0"):
            with self.subTest(counts=data), self.assertRaises(ValueError):
                plans._parse_numstat(data)
        self.assertEqual(plans._parse_name_status(b""), {})
        self.assertEqual(plans._parse_numstat(b""), {})


if __name__ == "__main__":
    unittest.main()
