"""Offline checks for resumable range downloads and verified archive promotion."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import hashlib
from http.client import IncompleteRead
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts import fetch_travistorrent as downloader


PAYLOAD = b"abcdefghijklmnopq"


class RangeResponse(io.BytesIO):
    def __init__(
        self, start: int, end: int, *, status: int = 206, body: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(PAYLOAD[start:end + 1] if body is None else body)
        self.status = status
        self.headers = {
            "Content-Range": f"bytes {start}-{end}/{len(PAYLOAD)}",
            "Content-Length": str(end - start + 1),
        }
        if headers:
            self.headers.update(headers)


class FetchTravisTorrentTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.prefix = self.directory / (downloader.FILENAME + ".part")
        self.target = self.directory / downloader.FILENAME
        self.cache = self.directory / (downloader.FILENAME + ".ranges")
        self.assembled = self.directory / (downloader.FILENAME + ".assembled.part")
        self.calls: list[tuple[int, int]] = []
        self.enterContext(patch.object(downloader, "EXPECTED_SIZE", len(PAYLOAD)))
        self.enterContext(patch.object(downloader, "CHUNK_SIZE", 4))
        self.enterContext(patch.object(
            downloader, "EXPECTED_MD5", hashlib.md5(PAYLOAD, usedforsecurity=False).hexdigest(),
        ))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.enterContext(patch.object(downloader.time, "sleep"))
        self.open_mock = self.enterContext(patch.object(
            downloader, "urlopen", side_effect=self.open_response,
        ))

    def open_response(self, request, timeout):
        self.assertEqual(timeout, 30)
        self.assertEqual(request.full_url, downloader.SOURCE_URL)
        self.assertEqual(request.get_header("Accept-encoding"), "identity")
        value = request.get_header("Range")
        start, end = map(int, value.removeprefix("bytes=").split("-"))
        self.calls.append((start, end))
        return RangeResponse(start, end)

    def test_content_range_requires_exact_offsets_and_publisher_size(self) -> None:
        downloader.validate_content_range("bytes 0-3/17", 0, 3)
        for value in (None, "bytes 1-3/17", "bytes 0-4/17", "bytes 0-3/18", "bytes */17", "garbage"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                downloader.validate_content_range(value, 0, 3)

    def test_prefix_is_preserved_and_separate_assembly_is_verified(self) -> None:
        self.prefix.write_bytes(PAYLOAD[:5])
        self.assembled.write_bytes(b"leftover interrupted assembly")
        result = downloader.fetch(self.directory)
        self.assertEqual(result, self.target)
        self.assertEqual(result.read_bytes(), PAYLOAD)
        self.assertEqual(self.prefix.read_bytes(), PAYLOAD[:5])
        self.assertEqual(sorted(self.calls), [(5, 8), (9, 12), (13, 16)])
        self.assertFalse(self.assembled.exists())
        manifest = json.loads((self.directory / "source.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["bytes"], len(PAYLOAD))
        self.assertEqual(manifest["sha256"], hashlib.sha256(PAYLOAD).hexdigest())

    def test_download_without_a_prefix_covers_the_archive(self) -> None:
        self.assertEqual(downloader.fetch(self.directory).read_bytes(), PAYLOAD)
        self.assertEqual(sorted(self.calls), [(0, 3), (4, 7), (8, 11), (12, 15), (16, 16)])
        self.assertFalse(self.prefix.exists())

    def test_completed_cache_resumes_without_network(self) -> None:
        self.prefix.write_bytes(PAYLOAD[:5])
        downloader.fetch(self.directory)
        self.target.unlink()
        self.open_mock.reset_mock()
        self.assertEqual(downloader.fetch(self.directory).read_bytes(), PAYLOAD)
        self.open_mock.assert_not_called()

    def test_invalid_length_cache_is_downloaded_again(self) -> None:
        self.prefix.write_bytes(PAYLOAD[:5])
        downloader.fetch(self.directory)
        self.target.unlink()
        (self.cache / "bytes-000000005-000000008.chunk").write_bytes(b"xx")
        self.calls.clear()
        self.assertEqual(downloader.fetch(self.directory).read_bytes(), PAYLOAD)
        self.assertEqual(self.calls, [(5, 8)])

    def test_interrupted_chunk_is_not_treated_as_a_completed_range(self) -> None:
        self.cache.mkdir()
        incomplete = self.cache / "bytes-000000000-000000003.incomplete"
        incomplete.write_bytes(PAYLOAD[:4])
        chunk = downloader.download_chunk(self.cache, 0, 3)
        self.assertEqual(chunk.read_bytes(), PAYLOAD[:4])
        self.open_mock.assert_called_once()
        self.assertFalse(incomplete.exists())

    def test_ignored_http_range_preserves_prefix_and_never_promotes_target(self) -> None:
        self.prefix.write_bytes(PAYLOAD[:5])
        self.open_mock.side_effect = lambda *args, **kwargs: RangeResponse(5, 8, status=200)
        with self.assertRaisesRegex(ValueError, "does not support"):
            downloader.fetch(self.directory, workers=1)
        self.assertEqual(self.prefix.read_bytes(), PAYLOAD[:5])
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.cache.glob("*.chunk")))

    def test_incorrect_content_range_is_rejected_before_writing(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = lambda *args, **kwargs: RangeResponse(1, 4)
        with self.assertRaisesRegex(ValueError, "Content-Range"):
            downloader.download_chunk(self.cache, 0, 3)
        self.assertFalse(list(self.cache.iterdir()))

    def test_incorrect_content_length_is_rejected_before_writing(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = lambda *args, **kwargs: RangeResponse(
            0, 3, headers={"Content-Length": "3"},
        )
        with self.assertRaisesRegex(ValueError, "Content-Length"):
            downloader.download_chunk(self.cache, 0, 3)
        self.assertFalse(list(self.cache.iterdir()))

    def test_unexpected_content_encoding_is_rejected(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = lambda *args, **kwargs: RangeResponse(
            0, 3, headers={"Content-Encoding": "gzip"},
        )
        with self.assertRaisesRegex(ValueError, "Content-Encoding"):
            downloader.download_chunk(self.cache, 0, 3)
        self.assertFalse(list(self.cache.iterdir()))

    def test_short_responses_retry_twice_and_commit_only_complete_bytes(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = [
            RangeResponse(0, 3, body=b"ab"), RangeResponse(0, 3, body=b"abc"), RangeResponse(0, 3),
        ]
        chunk = downloader.download_chunk(self.cache, 0, 3)
        self.assertEqual(chunk.read_bytes(), PAYLOAD[:4])
        self.assertEqual(self.open_mock.call_count, 3)
        self.assertFalse(chunk.with_suffix(".incomplete").exists())

    def test_truncated_http_stream_is_retried(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = [IncompleteRead(b"a", 3), RangeResponse(0, 3)]
        chunk = downloader.download_chunk(self.cache, 0, 3)
        self.assertEqual(chunk.read_bytes(), PAYLOAD[:4])
        self.assertEqual(self.open_mock.call_count, 2)

    def test_exhausted_short_responses_never_become_complete_cache(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = lambda *args, **kwargs: RangeResponse(0, 3, body=b"ab")
        with self.assertRaisesRegex(OSError, "Incomplete range"):
            downloader.download_chunk(self.cache, 0, 3)
        self.assertEqual(self.open_mock.call_count, 3)
        self.assertFalse(list(self.cache.glob("*.chunk")))

    def test_response_longer_than_requested_range_is_rejected(self) -> None:
        self.cache.mkdir()
        self.open_mock.side_effect = lambda *args, **kwargs: RangeResponse(0, 3, body=b"abcde")
        with self.assertRaisesRegex(ValueError, "exceeds requested range"):
            downloader.download_chunk(self.cache, 0, 3)
        self.assertFalse(list(self.cache.glob("*.chunk")))

    def test_checksum_mismatch_never_promotes_target_or_changes_prefix(self) -> None:
        self.prefix.write_bytes(PAYLOAD[:5])
        with patch.object(downloader, "EXPECTED_MD5", "0" * 32):
            with self.assertRaisesRegex(ValueError, "publisher's size/checksum"):
                downloader.fetch(self.directory)
        self.assertFalse(self.target.exists())
        self.assertEqual(self.prefix.read_bytes(), PAYLOAD[:5])

    def test_verified_existing_archive_does_not_access_network(self) -> None:
        self.target.write_bytes(PAYLOAD)
        self.assertEqual(downloader.fetch(self.directory), self.target)
        self.open_mock.assert_not_called()

    def test_invalid_existing_archive_is_preserved_and_rejected(self) -> None:
        self.target.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "Existing archive"):
            downloader.fetch(self.directory)
        self.assertEqual(self.target.read_bytes(), b"bad")
        self.open_mock.assert_not_called()

    def test_oversized_prefix_is_rejected_without_network(self) -> None:
        self.prefix.write_bytes(PAYLOAD + b"x")
        with self.assertRaisesRegex(ValueError, "larger than"):
            downloader.fetch(self.directory)
        self.assertEqual(self.prefix.read_bytes(), PAYLOAD + b"x")
        self.open_mock.assert_not_called()

    def test_changed_prefix_aborts_assembly(self) -> None:
        self.prefix.write_bytes(PAYLOAD[:5])
        with self.assertRaisesRegex(ValueError, "prefix changed"):
            downloader.assemble_archive(self.prefix, 4, [], self.assembled)
        self.assertFalse(self.assembled.exists())

    def test_nonpositive_worker_count_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "at least 1"):
            downloader.fetch(self.directory, workers=0)
        self.open_mock.assert_not_called()


class SourceSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        names = (
            "SOURCE_NAME", "SOURCE_URL", "SOURCE_PAGE", "FILENAME", "EXPECTED_SIZE", "EXPECTED_MD5",
            "SOURCE_LICENSE", "SOURCE_LICENSE_URL", "SOURCE_VERSION_NOTE",
        )
        self.enterContext(patch.multiple(downloader, **{name: getattr(downloader, name) for name in names}))
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_exact_source_has_separate_output_and_publisher_fingerprint(self) -> None:
        output = downloader.configure_source("exact")
        self.assertEqual(output, downloader.ROOT / "data/raw/travistorrent/exact")
        self.assertEqual(downloader.FILENAME, "travistorrent_8_2_2017.csv.gz")
        self.assertEqual(downloader.EXPECTED_SIZE, 192085208)
        self.assertEqual(downloader.EXPECTED_MD5, "d7c919cea5974a5aa6d68b31bf0bbe2a")
        self.assertIn("archive.org/download/", downloader.SOURCE_URL)
        self.assertIn("CC BY-NC-ND 3.0", downloader.SOURCE_LICENSE)

    def test_figshare_retains_original_output_and_fingerprint(self) -> None:
        downloader.configure_source("exact")
        output = downloader.configure_source("figshare")
        self.assertEqual(output, downloader.ROOT / "data/raw/travistorrent")
        self.assertEqual(downloader.FILENAME, "final-2017-01-25.csv.gz")
        self.assertEqual(downloader.EXPECTED_SIZE, 264607174)
        self.assertEqual(downloader.EXPECTED_MD5, "5d359345fecf0bf47be6edb10b5aae58")
        self.assertIn("CC BY 4.0", downloader.SOURCE_LICENSE)

    def test_cli_defaults_to_exact_source(self) -> None:
        with patch.object(downloader.sys, "argv", ["fetch_travistorrent.py"]):
            with patch.object(downloader, "fetch", return_value=Path("archive.gz")) as fetch:
                self.assertEqual(downloader.main(), 0)
        fetch.assert_called_once_with(downloader.ROOT / "data/raw/travistorrent/exact", workers=4)
        self.assertEqual(downloader.SOURCE_NAME, "exact")

    def test_cli_allows_figshare_output_and_worker_overrides(self) -> None:
        arguments = [
            "fetch_travistorrent.py", "--source", "figshare", "--output-dir", "custom", "--workers", "8",
        ]
        with patch.object(downloader.sys, "argv", arguments):
            with patch.object(downloader, "fetch", return_value=Path("archive.gz")) as fetch:
                self.assertEqual(downloader.main(), 0)
        fetch.assert_called_once_with(Path("custom"), workers=8)
        self.assertEqual(downloader.SOURCE_NAME, "figshare")


if __name__ == "__main__":
    unittest.main()
