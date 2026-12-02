"""Create a reproducible zip archive from a directory tree.

The Lambda artifact is hashed by Terraform, so identical sources must produce
identical bytes. Entries are sorted, timestamps are fixed and Unix modes are
preserved; directory entries are omitted because every extractor recreates
them from the file paths.

Usage: python3 zip_tree.py <source-dir> <destination.zip>
"""

from __future__ import annotations

import os
import stat
import sys
import zipfile
from collections.abc import Iterator

FIXED_TIMESTAMP = (2020, 1, 1, 0, 0, 0)
IGNORED_DIRECTORIES = {"__pycache__", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
IGNORED_SUFFIXES = {".pyc", ".pyo"}


def iter_entries(source: str) -> Iterator[tuple[str, str]]:
    """Yield ``(absolute_path, archive_name)`` pairs in a stable order.

    Args:
        source: Directory to walk.

    Yields:
        The on-disk path and its forward-slash archive name.
    """
    entries: list[tuple[str, str]] = []
    for directory, dirnames, filenames in os.walk(source):
        dirnames[:] = [name for name in dirnames if name not in IGNORED_DIRECTORIES]
        for filename in filenames:
            if os.path.splitext(filename)[1] in IGNORED_SUFFIXES:
                continue
            path = os.path.join(directory, filename)
            if not os.path.isfile(path):
                continue
            name = os.path.relpath(path, source).replace(os.sep, "/")
            entries.append((name, path))
    for name, path in sorted(entries):
        yield path, name


def main(source: str, destination: str) -> None:
    """Write every regular file under ``source`` into ``destination``.

    Args:
        source: Directory whose files become the archive contents.
        destination: Path of the zip file to create.
    """
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, name in iter_entries(source):
            info = zipfile.ZipInfo(name, FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (
                stat.S_IFREG | stat.S_IMODE(os.stat(path).st_mode)
            ) << 16
            with open(path, "rb") as handle:
                archive.writestr(info, handle.read())


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: zip_tree.py <source-dir> <destination.zip>")
    main(sys.argv[1], sys.argv[2])
