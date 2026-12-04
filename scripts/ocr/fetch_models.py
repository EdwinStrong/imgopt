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
    {
        "id": "pp-ocrv6-tiny-det",
        "file": "pp-ocrv6_tiny_det.onnx",
        "sha256": "193bab7a04fca699a6c82e6abb5b81bdb28177f0abd4062552b04908dafb19f8",
    },
    {
        "id": "pp-ocrv6-tiny-rec",
        "file": "pp-ocrv6_tiny_rec.onnx",
        "sha256": "9ef676d6ed3c88256a2d92c640c44f25b0c40947e111b14b8be8f594091563e6",
    },
    {
        "id": "pp-ocrv6-tiny-dict",
        "file": "ppocrv6_tiny_dict.txt",
        "sha256": "c5cbe34ef40c29c4df07ed012bf96569cb69a2d2a01a07027e9f13cb832bd9cd",
    },
    {
        "id": "pp-ocrv6-small-det",
        "file": "pp-ocrv6_small_det.onnx",
        "sha256": "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e",
    },
    {
        "id": "pp-ocrv6-small-rec",
        "file": "pp-ocrv6_small_rec.onnx",
        "sha256": "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634",
    },
    {
        "id": "pp-ocrv6-dict",
        "file": "ppocrv6_dict.txt",
        "sha256": "b5f2bfe2bdd9448429e3e82b51c789775d9b42f2403d082b00662eb77e401c5d",
    },
    {
        "id": "pp-ocrv6-medium-det",
        "file": "pp-ocrv6_medium_det.onnx",
        "sha256": "eb13b44b25bb36f89528b68720af8a61d9cf381176107f465db1757b65d086e1",
    },
    {
        "id": "pp-ocrv6-medium-rec",
        "file": "pp-ocrv6_medium_rec.onnx",
        "sha256": "9c09abf0957f7968c7586464b7397b84ad2387a0497a351af40e9acc71b673ba",
    },
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify(path: Path, expected_sha256: str) -> str:
    """Return the file digest, failing closed on a checksum mismatch."""
    actual = sha256(path)
    if actual != expected_sha256:
        raise ValueError(
            f"checksum mismatch for {path.name}: "
            f"expected {expected_sha256}, got {actual}"
        )
    return actual


def download(url: str, destination: Path, expected_sha256: str) -> dict[str, Any]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and destination.stat().st_size > 0:
        digest = verify(destination, expected_sha256)
        return {"bytes": destination.stat().st_size, "sha256": digest, "cached": True}

    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    print(f"download {url}", flush=True)
    with (
        urllib.request.urlopen(request, timeout=120) as response,
        temporary.open("wb") as out,
    ):
        while chunk := response.read(1024 * 1024):
            out.write(chunk)
    temporary.replace(destination)
    try:
        digest = verify(destination, expected_sha256)
    except ValueError:
        destination.unlink(missing_ok=True)
        raise
    return {
        "bytes": destination.stat().st_size,
        "sha256": digest,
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
            metadata = download(
                f"{RELEASE}/{model['file']}",
                destination,
                model["sha256"],
            )
        except Exception as error:  # noqa: BLE001
            print(f"failed {model['id']}: {error}", file=sys.stderr)
            continue
        manifest.append(
            {
                **model,
                **metadata,
                "expected_sha256": model["sha256"],
                "local_path": str(destination),
            }
        )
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
