#!/usr/bin/env python3
"""Download the PP-OCRv6 models used by the local OCR spike.

Models are cached in `.local/ocr-models` and mounted into the spike container
as `$OAR_HOME`. No model is downloaded at runtime by the product code.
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
RELEASE = "https://github.com/GreatV/oar-ocr/releases/download/v0.7.0"

MODELS: list[dict[str, Any]] = [
    {"id": "pp-ocrv6-tiny-det", "file": "pp-ocrv6_tiny_det.onnx"},
    {"id": "pp-ocrv6-tiny-rec", "file": "pp-ocrv6_tiny_rec.onnx"},
    {"id": "pp-ocrv6-tiny-dict", "file": "ppocrv6_tiny_dict.txt"},
    {"id": "pp-ocrv6-small-det", "file": "pp-ocrv6_small_det.onnx"},
    {"id": "pp-ocrv6-small-rec", "file": "pp-ocrv6_small_rec.onnx"},
    {"id": "pp-ocrv6-dict", "file": "ppocrv6_dict.txt"},
    {"id": "pp-ocrv6-medium-det", "file": "pp-ocrv6_medium_det.onnx"},
    {"id": "pp-ocrv6-medium-rec", "file": "pp-ocrv6_medium_rec.onnx"},
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, destination: Path) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and destination.stat().st_size > 0:
        return {"bytes": destination.stat().st_size, "sha256": sha256(destination), "cached": True}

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
    parser.add_argument("--out", type=Path, default=Path(".local/ocr-models"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    manifest: list[dict[str, Any]] = []
    for model in MODELS:
        destination = args.out / model["file"]
        if args.force and destination.is_file():
            destination.unlink()
        try:
            metadata = download(f"{RELEASE}/{model['file']}", destination)
        except Exception as error:  # noqa: BLE001
            print(f"failed {model['id']}: {error}", file=sys.stderr)
            continue
        manifest.append({**model, **metadata, "local_path": str(destination)})
        print(
            f"  {model['file']}: {metadata['bytes']} bytes "
            f"sha256={metadata['sha256'][:16]}…",
            flush=True,
        )

    manifest_path = args.out / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {manifest_path} ({len(manifest)} files)")
    return 0 if manifest else 1


if __name__ == "__main__":
    raise SystemExit(main())
