#!/usr/bin/env python3
"""Download the public OCR corpus used by the local spike.

The corpus is intentionally outside the repository (`.local/ocr-corpus`) so
real or copyrighted documents never end up in a commit. Every download is
recorded with its SHA-256 in `manifest.json`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "imgopt-ocr-spike/0.1 (+https://github.com/EdwinStrong/imgopt)"

ASSETS: list[dict[str, Any]] = [
    {
        "id": "boe-constitution",
        "url": "https://www.boe.es/biblioteca_juridica/codigos/pdf/151_Constitucion_Espanola.pdf",
        "path": "boe-constitution.pdf",
        "kind": "digital-pdf",
        "language": "es",
        "license": "CC BY-NC-ND 4.0",
        "source": "Boletín Oficial del Estado",
    },
    {
        "id": "quixote-1882-p100",
        "url": "https://archive.org/download/elingeniosohida00puiggoog/page/n100_w1600.jpg",
        "path": "quixote-1882/p100.jpg",
        "kind": "scan",
        "language": "ca",
        "license": "Public domain",
        "source": "Internet Archive, El ingenioso hidalgo don Quijote de la Mancha (1882)",
    },
    {
        "id": "quixote-1882-p101",
        "url": "https://archive.org/download/elingeniosohida00puiggoog/page/n101_w1600.jpg",
        "path": "quixote-1882/p101.jpg",
        "kind": "scan",
        "language": "ca",
        "license": "Public domain",
        "source": "Internet Archive, El ingenioso hidalgo don Quijote de la Mancha (1882)",
    },
    {
        "id": "quixote-1882-p102",
        "url": "https://archive.org/download/elingeniosohida00puiggoog/page/n102_w1600.jpg",
        "path": "quixote-1882/p102.jpg",
        "kind": "scan",
        "language": "ca",
        "license": "Public domain",
        "source": "Internet Archive, El ingenioso hidalgo don Quijote de la Mancha (1882)",
    },
    {
        "id": "quixote-1882-text",
        "url": "https://archive.org/download/elingeniosohida00puiggoog/elingeniosohida00puiggoog_djvu.txt",
        "path": "quixote-1882/djvu.txt",
        "kind": "reference-text",
        "language": "ca",
        "license": "Public domain",
        "source": "Internet Archive OCR text",
    },
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, destination: Path, force: bool) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and not force:
        return {
            "bytes": destination.stat().st_size,
            "sha256": sha256(destination),
            "cached": True,
        }

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    print(f"download {url}", flush=True)
    with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as out:
        while chunk := response.read(1024 * 1024):
            out.write(chunk)
    temporary.replace(destination)
    return {
        "bytes": destination.stat().st_size,
        "sha256": sha256(destination),
        "cached": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(".local/ocr-corpus"),
        help="directory for the downloaded corpus",
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    manifest: list[dict[str, Any]] = []
    for asset in ASSETS:
        destination = args.out / asset["path"]
        try:
            metadata = download(asset["url"], destination, args.force)
        except Exception as error:  # noqa: BLE001 - report and continue with the rest
            print(f"failed {asset['id']}: {error}", file=sys.stderr)
            continue
        entry = {**asset, **metadata, "local_path": str(destination)}
        manifest.append(entry)
        print(
            f"  {asset['id']}: {metadata['bytes']} bytes "
            f"sha256={metadata['sha256'][:16]}…",
            flush=True,
        )

    manifest_path = args.out / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {manifest_path} ({len(manifest)} assets)")
    return 0 if manifest else 1


if __name__ == "__main__":
    raise SystemExit(main())
