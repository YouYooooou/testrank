"""Execution must never write Maven output into the raw source archive."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts import run_maven_capture as runner


class MavenCapturePathTests(unittest.TestCase):
    def test_raw_repository_is_refused_before_probes_or_output_creation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repository = root / "data/raw/source-worktree"
            repository.mkdir(parents=True)
            output = root / "output"
            with patch.object(runner, "ROOT", root), patch.object(runner, "_maven_executable") as executable:
                with self.assertRaisesRegex(ValueError, "data/raw"):
                    runner.run_maven_capture(root / "absent.sqlite", repository, "fixture", "run-1", output_dir=output)
            executable.assert_not_called()
            self.assertFalse(output.exists())
            self.assertFalse((root / "absent.sqlite").exists())


if __name__ == "__main__":
    unittest.main()
