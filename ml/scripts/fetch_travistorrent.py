"""Download the public TravisTorrent snapshot linked by its authors (stdlib only)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from http.client import IncompleteRead
from pathlib import Path
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[2]
SOURCES = {
    "exact": {
        "url": "https://archive.org/download/travistorrent_8_2_2017.csv/travistorrent_8_2_2017.csv.gz",
        "page": "https://archive.org/details/travistorrent_8_2_2017.csv",
        "filename": "travistorrent_8_2_2017.csv.gz",
        "size": 192085208,
        "md5": "d7c919cea5974a5aa6d68b31bf0bbe2a",
        "license": "CC BY-NC-ND 3.0 (Internet Archive record uploaded by Moritz Beller)",
        "license_url": "http://creativecommons.org/licenses/by-nc-nd/3.0/",
        "version_note": "Snapshot named by RTPTorrent, preserved in the author's Internet Archive record. Coverage must be measured.",
        "output_dir": "data/raw/travistorrent/exact",
    },
    "figshare": {
        "url": "https://ndownloader.figshare.com/files/34303124",
        "page": "https://figshare.com/articles/dataset/TravisTorrent/19314170",
        "filename": "final-2017-01-25.csv.gz",
        "size": 264607174,
        "md5": "5d359345fecf0bf47be6edb10b5aae58",
        "license": "CC BY 4.0 (TravisTorrent Figshare record; separate from RTPTorrent)",
        "license_url": "https://creativecommons.org/licenses/by/4.0/",
        "version_note": "Public preserved snapshot; not the exact travistorrent_8_2_2017.csv named by RTPTorrent. Coverage must be measured.",
        "output_dir": "data/raw/travistorrent",
    },
}
# Retain the original library defaults. The CLI selects its source explicitly.
SOURCE_NAME = "figshare"
SOURCE_URL = SOURCES[SOURCE_NAME]["url"]
SOURCE_PAGE = SOURCES[SOURCE_NAME]["page"]
FILENAME = SOURCES[SOURCE_NAME]["filename"]
EXPECTED_SIZE = SOURCES[SOURCE_NAME]["size"]
EXPECTED_MD5 = SOURCES[SOURCE_NAME]["md5"]
SOURCE_LICENSE = SOURCES[SOURCE_NAME]["license"]
SOURCE_LICENSE_URL = SOURCES[SOURCE_NAME]["license_url"]
SOURCE_VERSION_NOTE = SOURCES[SOURCE_NAME]["version_note"]
CHUNK_SIZE = 4 * 1024 * 1024
BUFFER_SIZE = 64 * 1024
DEFAULT_WORKERS = 4
REQUEST_TIMEOUT = 30
RETRIES = 2


def configure_source(name: str) -> Path:
    """Select one CLI source before starting any download workers."""
    global SOURCE_NAME, SOURCE_URL, SOURCE_PAGE, FILENAME, EXPECTED_SIZE, EXPECTED_MD5
    global SOURCE_LICENSE, SOURCE_LICENSE_URL, SOURCE_VERSION_NOTE
    source = SOURCES[name]
    SOURCE_NAME = name
    SOURCE_URL = source["url"]
    SOURCE_PAGE = source["page"]
    FILENAME = source["filename"]
    EXPECTED_SIZE = source["size"]
    EXPECTED_MD5 = source["md5"]
    SOURCE_LICENSE = source["license"]
    SOURCE_LICENSE_URL = source["license_url"]
    SOURCE_VERSION_NOTE = source["version_note"]
    return ROOT / source["output_dir"]


def fingerprints(path: Path) -> tuple[int, str, str]:
    md5 = hashlib.md5(usedforsecurity=False)
    sha256 = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            md5.update(block)
            sha256.update(block)
            size += len(block)
    return size, md5.hexdigest(), sha256.hexdigest()


def validate_content_range(value: str | None, start: int, end: int) -> None:
    """Reject ignored, incomplete, or differently positioned range responses."""
    match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", value or "")
    if match is None or tuple(map(int, match.groups())) != (start, end, EXPECTED_SIZE):
        raise ValueError(
            f"Range download requires Content-Range 'bytes {start}-{end}/{EXPECTED_SIZE}'; "
            f"received {value!r}. Existing archive and sequential prefix are unchanged."
        )


def download_chunk(cache_dir: Path, start: int, end: int) -> Path:
    """Cache only complete, validated ranges; never write to the sequential prefix."""
    expected_length = end - start + 1
    chunk = cache_dir / f"bytes-{start:09d}-{end:09d}.chunk"
    incomplete = chunk.with_suffix(".incomplete")
    if chunk.is_file() and chunk.stat().st_size == expected_length:
        return chunk
    for attempt in range(RETRIES + 1):
        # Resolve the official URL afresh: its redirect may contain an expiring URL.
        request = Request(
            SOURCE_URL,
            headers={
                "User-Agent": "TestRank-data-import/1.0",
                "Range": f"bytes={start}-{end}",
                "Accept-Encoding": "identity",
            },
        )
        try:
            with urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                if response.status != 206:
                    raise ValueError(
                        f"Server does not support the requested HTTP range (status {response.status}). "
                        "Existing archive and sequential prefix are unchanged."
                    )
                validate_content_range(response.headers.get("Content-Range"), start, end)
                if response.headers.get("Content-Encoding", "identity") != "identity":
                    raise ValueError(f"Unexpected Content-Encoding for range {start}-{end}")
                content_length = response.headers.get("Content-Length")
                if content_length is not None and int(content_length) != expected_length:
                    raise ValueError(f"Unexpected Content-Length for range {start}-{end}: {content_length}")
                written = 0
                with incomplete.open("wb") as stream:
                    while block := response.read(BUFFER_SIZE):
                        written += len(block)
                        if written > expected_length:
                            raise ValueError(f"Response exceeds requested range {start}-{end}")
                        stream.write(block)
                if written != expected_length:
                    raise OSError(f"Incomplete range {start}-{end}: {written}/{expected_length} bytes")
            incomplete.replace(chunk)
            return chunk
        except (OSError, IncompleteRead):
            if attempt == RETRIES:
                raise
            time.sleep(attempt + 1)
    raise AssertionError("Unreachable retry state")


def assemble_archive(prefix: Path, prefix_length: int, chunks: list[Path], assembled: Path) -> None:
    """Build a separate sequential file; an interrupted assembly is never a prefix."""
    if prefix.exists() and prefix.stat().st_size != prefix_length:
        raise ValueError("Sequential prefix changed during download; stop other download processes and retry")
    with assembled.open("wb") as destination:
        if prefix_length:
            with prefix.open("rb") as source:
                shutil.copyfileobj(source, destination, length=BUFFER_SIZE)
        for chunk in chunks:
            with chunk.open("rb") as source:
                shutil.copyfileobj(source, destination, length=BUFFER_SIZE)
    if prefix.exists() and prefix.stat().st_size != prefix_length:
        raise ValueError("Sequential prefix changed during assembly; stop other download processes and retry")


def fetch(output_dir: Path, *, workers: int = DEFAULT_WORKERS) -> Path:
    if workers < 1:
        raise ValueError("workers must be at least 1")
    output_dir.mkdir(parents=True, exist_ok=True)
    target = output_dir / FILENAME
    prefix = output_dir / (FILENAME + ".part")
    assembled = output_dir / (FILENAME + ".assembled.part")
    cache_dir = output_dir / (FILENAME + ".ranges")
    if target.exists():
        size, md5, sha256 = fingerprints(target)
        if (size, md5) != (EXPECTED_SIZE, EXPECTED_MD5):
            raise ValueError(f"Existing archive has an unexpected size/checksum: {target}")
        print("Existing archive verified; no download needed.", file=sys.stderr)
    else:
        # Only the old sequential downloader's .part is a contiguous prefix.
        # Parallel chunks and interrupted assemblies must never be treated as one.
        prefix_length = prefix.stat().st_size if prefix.exists() else 0
        if prefix_length > EXPECTED_SIZE:
            raise ValueError(f"Sequential prefix is larger than the expected archive: {prefix}")
        cache_dir.mkdir(exist_ok=True)
        ranges = [(start, min(start + CHUNK_SIZE, EXPECTED_SIZE) - 1)
                  for start in range(prefix_length, EXPECTED_SIZE, CHUNK_SIZE)]
        print(
            f"Preserving {prefix_length / (1024 * 1024):.1f} MiB sequential prefix; "
            f"fetching {len(ranges)} ranges with {workers} workers.",
            file=sys.stderr, flush=True,
        )
        chunks_by_start: dict[int, Path] = {}
        completed_bytes = prefix_length
        with ThreadPoolExecutor(max_workers=workers) as pool:
            pending = {pool.submit(download_chunk, cache_dir, start, end): (start, end)
                       for start, end in ranges}
            try:
                for future in as_completed(pending):
                    start, end = pending[future]
                    chunks_by_start[start] = future.result()
                    completed_bytes += end - start + 1
                    print(
                        f"Available {completed_bytes / (1024 * 1024):.1f} MiB / "
                        f"{EXPECTED_SIZE / (1024 * 1024):.1f} MiB",
                        file=sys.stderr, flush=True,
                    )
            except Exception:
                for future in pending:
                    future.cancel()
                raise
        chunks = [chunks_by_start[start] for start, _ in ranges]
        assemble_archive(prefix, prefix_length, chunks, assembled)
        size, md5, sha256 = fingerprints(assembled)
        if (size, md5) != (EXPECTED_SIZE, EXPECTED_MD5):
            raise ValueError("Downloaded archive does not match the publisher's size/checksum")
        assembled.replace(target)
    manifest = {
        "source": SOURCE_NAME,
        "source_page": SOURCE_PAGE,
        "download_url": SOURCE_URL,
        "filename": FILENAME,
        "bytes": size,
        "md5": md5,
        "sha256": sha256,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "license": SOURCE_LICENSE,
        "license_url": SOURCE_LICENSE_URL,
        "version_note": SOURCE_VERSION_NOTE,
    }
    (output_dir / "source.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", choices=tuple(SOURCES), default="exact",
                        help="Snapshot to download (default: exact, the snapshot named by RTPTorrent)")
    parser.add_argument("--output-dir", type=Path,
                        help="Override the source-specific data/raw/travistorrent output directory")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS)
    args = parser.parse_args()
    default_output_dir = configure_source(args.source)
    try:
        print(fetch(args.output_dir or default_output_dir, workers=args.workers))
    except (OSError, ValueError, IncompleteRead) as exc:
        print(f"Download failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
