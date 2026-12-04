#!/usr/bin/env python3
"""Package the OCR Lambda ZIP: bootstrap, native libraries and one model set.

The artifact is laid out for an AWS `provided.al2023` custom runtime:

    bootstrap
    libonnxruntime.so.1
    libonnxruntime_providers_shared.so
    libpdfium.so
    models/pp-ocrv6_*_det.onnx
    models/pp-ocrv6_*_rec.onnx
    models/ppocrv6_*_dict.txt

The Lambda environment must set:

    LD_LIBRARY_PATH=/var/task
    PDFIUM_LIB_PATH=/var/task
    OCR_MODELS_DIR=/var/task/models

Example:
    python scripts/ocr/package_lambda.py \
        --binary .local/ocr-out/lambda/bootstrap \
        --libs .local/ocr-out/lambda \
        --models .local/ocr-models --size small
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

# Source name in the build output -> name inside the Lambda ZIP.
LIBS = (
    ("libonnxruntime.so.1", "libonnxruntime.so.1"),
    ("libonnxruntime_providers_shared.so", "libonnxruntime_providers_shared.so"),
    ("libpdfium.so", "libpdfium.so"),
)

MODEL_SHA256 = {model["file"]: model["sha256"] for model in MODEL_MANIFEST}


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

    out = args.out or Path("build/ocr.zip")
    out.parent.mkdir(parents=True, exist_ok=True)

    entries: list[tuple[Path, str]] = [(args.binary, "bootstrap")]
    entries.extend((args.libs / source, name) for source, name in LIBS)
    entries.extend((args.models / name, f"models/{name}") for name in MODELS[args.size])

    missing = [str(source) for source, _ in entries if not source.is_file()]
    if missing:
        raise SystemExit("missing artifact inputs:\n  " + "\n  ".join(missing))

    raw = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for source, name in entries:
            if name.startswith("models/"):
                expected = MODEL_SHA256.get(source.name)
                if expected is None:
                    raise SystemExit(f"no pinned checksum for model {source.name}")
                actual = sha256(source)
                if actual != expected:
                    raise SystemExit(
                        f"checksum mismatch for {source.name}: "
                        f"expected {expected}, got {actual}"
                    )
            raw += source.stat().st_size
            archive.write(source, name)
            if name == "bootstrap":
                info = archive.getinfo(name)
                info.external_attr = (stat.S_IFREG | 0o755) << 16

    size = out.stat().st_size
    print(
        f"lambda {args.size}: raw={raw / 1024 / 1024:.1f} MiB "
        f"zip={size / 1024 / 1024:.1f} MiB -> {out}"
    )
    if size > 50 * 1024 * 1024:
        print("WARNING: artifact exceeds the 50 MiB direct Lambda ZIP limit; use S3.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
