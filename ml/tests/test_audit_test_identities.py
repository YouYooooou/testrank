"""Static source evidence must never be confused with a runtime test identity."""

from __future__ import annotations

from contextlib import closing
import hashlib
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

from ml.scripts.audit_test_identities import audit_identities, parse_java_source


PROJECT = "example@project"


class JavaSourceParsingTests(unittest.TestCase):
    def test_line_comments_end_on_cr_lf_or_crlf_without_hiding_following_class(self) -> None:
        for separator in (b"\r", b"\n", b"\r\n"):
            with self.subTest(separator=separator):
                content = separator.join([b"package sample;", b"// comment", b"public class Real {}"])
                parsed = parse_java_source(content)
                self.assertEqual(parsed["issues"], [])
                self.assertEqual([(item["qualified_name"], item["line"]) for item in parsed["types"]], [("sample.Real", 3)])

    def test_package_and_types_ignore_imports_comments_strings_and_characters(self) -> None:
        content = b'''/* package fake; public class CommentFake {} */
package example.real;
import elsewhere.Imported;
public class Actual {
    String fake = "class StringFake {} // package fake; /*";
    String url = "http://example.invalid";
    char brace = '}';
    // class LineCommentFake {}
}
'''
        parsed = parse_java_source(content)
        self.assertEqual(parsed["package"], "example.real")
        self.assertEqual([item["name"] for item in parsed["types"]], ["Actual"])
        actual = parsed["types"][0]
        self.assertEqual(actual["qualified_name"], "example.real.Actual")
        self.assertEqual(actual["kind"], "class")
        self.assertEqual(actual["line"], 4)
        self.assertEqual(parsed["issues"], [])

    def test_secondary_top_level_types_are_kept_and_nested_types_are_not_promoted(self) -> None:
        parsed = parse_java_source(b'''package example;
public class Outer {
    static class Nested {}
    void method() { class Local {} }
}
class Helper {}
''')
        self.assertEqual(
            {(item["name"], item["qualified_name"]) for item in parsed["types"]},
            {("Outer", "example.Outer"), ("Helper", "example.Helper")},
        )
        self.assertEqual(parsed["issues"], [])
        default_package = parse_java_source(b"class DefaultPackage {}")
        self.assertIsNone(default_package["package"])

    def test_unicode_escapes_and_text_blocks_are_explicitly_unsupported(self) -> None:
        cases = {
            "unicode_escape": b"package example; public cl\\u0061ss Hidden {}",
            "text_block": b'package example; class Actual { String s = """\nclass Fake {}\n"""; }',
        }
        for name, content in cases.items():
            with self.subTest(syntax=name):
                parsed = parse_java_source(content)
                self.assertTrue(parsed["issues"], "Unsupported syntax must be reported")
                self.assertTrue(all(isinstance(issue, str) for issue in parsed["issues"]))


class AuditTestIdentityTests(unittest.TestCase):
    def setUp(self) -> None:
        if shutil.which("git") is None:
            self.skipTest("Git is needed for the isolated archive fixtures")
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.checkout = self.directory / "repository"
        self.checkout.mkdir()
        self.git("init", "--quiet")
        self.git_dir = self.checkout / ".git"
        self.source = self.directory / "observations.sqlite"

    def git(self, *arguments: str) -> str:
        command = [
            "git", "-c", "user.name=TestRank Tests",
            "-c", "user.email=testrank-tests@example.invalid",
            "-c", "commit.gpgsign=false", *arguments,
        ]
        return subprocess.run(
            command, cwd=self.checkout, check=True, capture_output=True,
            text=True, encoding="utf-8", errors="strict",
        ).stdout.strip()

    def commit_sources(self, sources: dict[str, str]) -> str:
        for relative, content in sources.items():
            path = self.checkout / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "--quiet", "-m", "Synthetic Java source fixture")
        return self.git("rev-parse", "HEAD")

    def make_database(
        self,
        jobs: list[tuple[str, str | None, int]],
        executions: list[tuple[str, str, int]],
        commits: list[tuple[str, str, str]] | None = None,
    ) -> None:
        with closing(sqlite3.connect(self.source)) as database, database:
            database.executescript("""
                CREATE TABLE jobs(
                    project TEXT,job_id TEXT,original_commit TEXT,metadata_conflict INTEGER,
                    PRIMARY KEY(project,job_id)
                );
                CREATE TABLE job_commits(
                    project TEXT,job_id TEXT,commit_sha TEXT,source TEXT,
                    PRIMARY KEY(project,job_id,commit_sha,source)
                );
                CREATE TABLE test_executions(
                    execution_id INTEGER PRIMARY KEY,project TEXT,job_id TEXT,
                    test_name TEXT,failed_observed INTEGER
                );
            """)
            database.executemany(
                "INSERT INTO jobs VALUES(?,?,?,?)",
                ((PROJECT, job, sha, conflict) for job, sha, conflict in jobs),
            )
            database.executemany(
                "INSERT INTO test_executions(project,job_id,test_name,failed_observed) VALUES(?,?,?,?)",
                ((PROJECT, job, name, label) for job, name, label in executions),
            )
            database.executemany(
                "INSERT INTO job_commits VALUES(?,?,?,?)",
                ((PROJECT, job, sha, source) for job, sha, source in (commits or [])),
            )

    def audit(self) -> dict:
        return audit_identities(self.source, self.git_dir, PROJECT)

    def checks_by_job(self, report: dict) -> dict[str, dict]:
        return {str(check["job_id"]): check for check in report["checks"]}

    def test_declaration_package_not_path_suffix_determines_source_match(self) -> None:
        sha = self.commit_sources({
            "src/test/java/example/Expected.java": "package other; class Expected {}",
            "src/test/java/misplaced/Holder.java": "package example; class Secondary {}",
        })
        self.make_database(
            [("10", sha, 0), ("20", sha, 0)],
            [("10", "example.Expected", 0), ("20", "example.Secondary", 0)],
        )
        checks = self.checks_by_job(self.audit())
        self.assertEqual(checks["10"]["status"], "no_source_match")
        self.assertEqual(checks["20"]["status"], "source_match")
        self.assertEqual(checks["20"]["matches"][0]["path"], "src/test/java/misplaced/Holder.java")

    def test_inherited_tests_do_not_require_a_local_test_annotation(self) -> None:
        sha = self.commit_sources({
            "src/test/java/example/Base.java": (
                "package example; import org.junit.Test; "
                "abstract class Base { @Test public void inherited() {} }"
            ),
            "src/test/java/example/Child.java": "package example; public class Child extends Base {}",
        })
        self.make_database([("10", sha, 0)], [("10", "example.Child", 0)])
        check = self.audit()["checks"][0]
        self.assertEqual(check["status"], "source_match")
        self.assertEqual(check["matches"][0]["qualified_name"], "example.Child")

    def test_original_commit_is_used_without_falling_back_to_head(self) -> None:
        old = self.commit_sources({"src/test/java/example/Other.java": "package example; class Other {}"})
        head = self.commit_sources({"src/test/java/example/Expected.java": "package example; class Expected {}"})
        self.assertNotEqual(old, head)
        self.make_database(
            [("10", old, 0)], [("10", "example.Expected", 0)],
            [("10", head, "rtptorrent_built_commits")],
        )
        check = self.audit()["checks"][0]
        self.assertEqual(check["commit_sha"], old)
        self.assertEqual(check["status"], "no_source_match")
        self.assertEqual(check["matches"], [])

    def test_missing_commits_conflicts_and_unsupported_names_remain_unresolved(self) -> None:
        sha = self.commit_sources({"src/test/java/example/Expected.java": "package example; class Expected {}"})
        self.make_database(
            [("10", None, 0), ("20", "0" * 40, 0), ("30", sha, 1),
             ("40", sha, 0), ("50", sha, 0), ("60", sha, 0)],
            [("10", "example.Expected", 0), ("20", "example.Expected", 0),
             ("30", "example.Expected", 0), ("40", "proxy", 0),
             ("50", "example.Échec", 0), ("60", "example.Expected[case]", 0)],
        )
        checks = self.checks_by_job(self.audit())
        expected = {
            "10": "missing_original_commit", "20": "original_object_missing",
            "30": "metadata_conflict", "40": "unqualified_or_unsupported_name",
            "50": "unqualified_or_unsupported_name", "60": "unqualified_or_unsupported_name",
        }
        for job, status in expected.items():
            with self.subTest(job=job):
                self.assertEqual(checks[job]["status"], status)
                self.assertEqual(checks[job]["matches"], [])

    def test_two_source_paths_with_the_same_qualified_type_are_ambiguous(self) -> None:
        sha = self.commit_sources({
            "src/test/java/first/Shared.java": "package example; class Shared {}",
            "src/test/java/second/Shared.java": "package example; class Shared {}",
        })
        self.make_database([("10", sha, 0)], [("10", "example.Shared", 0)])
        check = self.audit()["checks"][0]
        self.assertEqual(check["status"], "ambiguous_source_match")
        self.assertEqual(len(check["matches"]), 2)

    def test_built_commit_list_is_not_used_to_choose_a_missing_original_commit(self) -> None:
        first = self.commit_sources({"src/test/java/example/Expected.java": "package example; class Expected {}"})
        second = self.commit_sources({"src/test/java/example/Other.java": "package example; class Other {}"})
        self.make_database(
            [("10", None, 0)], [("10", "example.Expected", 0)],
            [("10", first, "rtptorrent_built_commits"),
             ("10", second, "travistorrent:fixture:built_commits")],
        )
        check = self.audit()["checks"][0]
        self.assertEqual(check["status"], "missing_original_commit")
        self.assertIsNone(check["commit_sha"])
        self.assertEqual(check["matches"], [])

    def test_source_hash_labels_observations_and_blob_evidence_are_preserved(self) -> None:
        path = "src/test/java/example/Expected.java"
        sha = self.commit_sources({path: "package example;\npublic class Expected {}\n"})
        self.make_database(
            [("10", sha, 0)], [("10", "example.Expected", 0), ("10", "example.Expected", 1)],
        )
        before = self.source.read_bytes()
        expected_source_hash = hashlib.sha256(before).hexdigest()
        report = self.audit()
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(report["source"]["sha256"], expected_source_hash)
        self.assertIs(report["training_enabled"], False)
        self.assertEqual(report["totals"]["class_groups"], 1)
        self.assertEqual(report["totals"]["observations"], 2)
        self.assertEqual(report["totals"]["source_matches"], 1)
        check = report["checks"][0]
        self.assertEqual(check["project"], PROJECT)
        self.assertEqual(check["observation_count"], 2)
        self.assertEqual(check["status"], "source_match")
        match = check["matches"][0]
        self.assertEqual(match["path"], path)
        self.assertEqual(match["blob_sha"], self.git("rev-parse", sha + ":" + path))
        self.assertEqual(match["qualified_name"], "example.Expected")
        self.assertEqual(match["line"], 2)
        self.assertTrue(report["snapshots"])
        with closing(sqlite3.connect(self.source)) as database:
            labels = [row[0] for row in database.execute("SELECT failed_observed FROM test_executions ORDER BY execution_id")]
        self.assertEqual(labels, [0, 1])


if __name__ == "__main__":
    unittest.main()
