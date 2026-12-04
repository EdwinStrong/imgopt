#!/usr/bin/env python3
"""Package the OCR CLI, native libraries and one PP-OCRv6 model set.

The Lambda entrypoint is added in phase 2; this script produces the runtime
payload used by the local CLI and by the eventual S3 artifact.

Example:
    python scripts/ocr/package_artifact.py --binary target/release/imgopt-ocr \
        --libs .local/ocr-out/artifact --models .local/ocr-models --size small
"""

from __future__ import annotations

import argparse
import stat
import zipfile
from pathlib import Path

from fetch_models import MODELS as MODEL_MANIFEST
from fetch_models import sha256

MODELS = {
    "tiny": (
        "pp-ocrv6_tiny_det.onnx",
        "pp-ocrv6_tiny_rec.onnx",
        "ppocrv6_tiny_dict.txt",
    ),
    "small": (
        "pp-ocrv6_small_det.onnx",
        "pp-ocrv6_small_rec.onnx",
        "ppocrv6_dict.txt",
    ),
}

LIBS = (
    "libonnxruntime.so.1.28.0",
    "libonnxruntime_providers_shared.so",
    "libpdfium.so",
)

ORT_SYMLINK = ("libonnxruntime.so.1", "libonnxruntime.so.1.28.0")

MODEL_SHA256 = {model["file"]: model["sha256"] for model in MODEL_MANIFEST}


def symlink_entry(archive: zipfile.ZipFile, name: str, target: str) -> None:
    info = zipfile.ZipInfo(name)
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    archive.writestr(info, target)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument(
        "--libs",
        type=Path,
        required=True,
        help="Directory containing the ONNX Runtime and PDFium shared libraries",
    )
    parser.add_argument("--models", type=Path, default=Path(".local/ocr-models"))
    parser.add_argument("--size", choices=sorted(MODELS), default="small")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    out = args.out or Path(f".local/ocr-out/imgopt-ocr-{args.size}.zip")
    out.parent.mkdir(parents=True, exist_ok=True)

    entries: list[tuple[Path, str]] = [(args.binary, "imgopt-ocr")]
    entries.extend((args.libs / name, name) for name in LIBS)
    entries.extend((args.models / name, name) for name in MODELS[args.size])

    missing = [str(source) for source, _ in entries if not source.is_file()]
    if missing:
        raise SystemExit("missing artifact inputs:\n  " + "\n  ".join(missing))

    raw = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source, name in entries:
            expected = MODEL_SHA256.get(name)
            if expected is not None:
                actual = sha256(source)
                if actual != expected:
                    raise SystemExit(
                        f"checksum mismatch for {source.name}: "
                        f"expected {expected}, got {actual}"
                    )
            raw += source.stat().st_size
            archive.write(source, name)
            if name == "imgopt-ocr":
                info = archive.getinfo(name)
                info.external_attr = (stat.S_IFREG | 0o755) << 16
        symlink_entry(archive, ORT_SYMLINK[0], ORT_SYMLINK[1])

    size = out.stat().st_size
    print(
        f"{args.size}: raw={raw / 1024 / 1024:.1f} MiB "
        f"zip={size / 1024 / 1024:.1f} MiB -> {out}"
    )
    if size > 50 * 1024 * 1024:
        print("WARNING: artifact exceeds the 50 MiB direct Lambda ZIP limit; use S3.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
