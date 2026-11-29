"""The future, concurrent builds and siblings cannot contribute prediction history."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.recover_metadata import available_history


class TemporalHistoryTests(unittest.TestCase):
    def test_only_finished_past_builds_can_inform_prediction(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "history.sqlite"
            with closing(sqlite3.connect(path)) as database, database:
                database.execute("CREATE TABLE jobs(project,job_id,build_id,started_at,finished_at,conflict)")
                database.executemany("INSERT INTO jobs VALUES ('owner@repo',?,?,?,?,?)", [
                    ("target", "5", "2016-01-01T10:00:00+00:00", None, 0),
                    ("past", "1", "2016-01-01T09:00:00+00:00", "2016-01-01T09:50:00+00:00", 0),
                    ("concurrent", "2", "2016-01-01T09:40:00+00:00", "2016-01-01T10:05:00+00:00", 0),
                    ("same_build", "5", "2016-01-01T09:00:00+00:00", "2016-01-01T09:59:00+00:00", 0),
                    ("unknown_finish", "3", "2016-01-01T08:00:00+00:00", None, 0),
                    ("conflict", "4", "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00", 1),
                    ("equal", "6", "2016-01-01T08:00:00+00:00", "2016-01-01T10:00:00+00:00", 0),
                ])
            self.assertEqual(available_history(path, "owner@repo", "target"), ["past"])
            with self.assertRaises(ValueError):
                available_history(path, "owner@repo", "missing")

    def test_missing_database_is_not_created(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.sqlite"
            with self.assertRaises(sqlite3.OperationalError):
                available_history(path, "owner@repo", "target")
            self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()
