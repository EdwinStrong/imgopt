#!/usr/bin/env python3
"""Prepare the local corpus for the OCR spike inside the Linux container.

Renders a few pages of a real digital Spanish PDF at 300 DPI, builds a scanned
PDF from public-domain page images, and creates a slightly rotated "photo"
variant to exercise orientation handling.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import img2pdf
from PIL import Image

ROOT = Path("/corpus")
PREPARED = ROOT / "prepared"
BOE = ROOT / "boe-constitution.pdf"
QUIXOTE = ROOT / "quixote-1882"


def run(*args: str) -> None:
    print("+", " ".join(args), flush=True)
    subprocess.run(args, check=True)


def prepare_boe() -> list[dict[str, object]]:
    pages_dir = PREPARED / "boe"
    pages_dir.mkdir(parents=True, exist_ok=True)
    info = subprocess.run(
        ["pdfinfo", str(BOE)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    page_count = next(
        int(line.split(":", 1)[1]) for line in info.splitlines() if line.startswith("Pages:")
    )
    # Pages 9-12 are the start of the Constitution itself (prose), not the
    # cover/index pages 3-6. Prose gives a meaningful CER without dot leaders.
    first, last = 9, min(12, page_count)
    for stale in pages_dir.glob("page-*.png"):
        stale.unlink()
    for dpi in (200, 300):
        run(
            "pdftoppm",
            "-f",
            str(first),
            "-l",
            str(last),
            "-r",
            str(dpi),
            "-png",
            str(BOE),
            str(pages_dir / f"page-{dpi}"),
        )
    run(
        "pdftotext",
        "-f",
        str(first),
        "-l",
        str(last),
        "-layout",
        str(BOE),
        str(pages_dir / "reference.txt"),
    )

    entries: list[dict[str, object]] = []
    for dpi in (200, 300):
        for image in sorted(pages_dir.glob(f"page-{dpi}-*.png")):
            entries.append(
                {
                    "id": f"boe-{image.stem}",
                    "image": str(image),
                    "kind": "digital-rendered",
                    "language": "es",
                    "dpi": dpi,
                }
            )
    entries.append(
        {
            "id": "boe-reference",
            "text": str(pages_dir / "reference.txt"),
            "kind": "reference-text",
            "pages": f"{first}-{last}",
        }
    )
    return entries


def prepare_quixote() -> list[dict[str, object]]:
    scans = sorted(QUIXOTE.glob("p*.jpg"))
    if not scans:
        return []
    prepared = PREPARED / "quixote"
    prepared.mkdir(parents=True, exist_ok=True)

    for scan in scans:
        shutil.copy2(scan, prepared / scan.name)

    scanned_pdf = prepared / "quixote-scan.pdf"
    with scanned_pdf.open("wb") as handle:
        handle.write(img2pdf.convert([str(path) for path in scans]))

    rendered_dir = prepared / "rendered"
    rendered_dir.mkdir(parents=True, exist_ok=True)
    run(
        "pdftoppm",
        "-r",
        "300",
        "-png",
        str(scanned_pdf),
        str(rendered_dir / "page"),
    )

    mixed_pdf = prepared / "mixed.pdf"
    if BOE.is_file():
        boe_page = prepared / "boe-page-9.pdf"
        run("pdfseparate", "-f", "9", "-l", "9", str(BOE), str(boe_page))
        run("pdfunite", str(boe_page), str(scanned_pdf), str(mixed_pdf))

    source = scans[0]
    photo = prepared / "quixote-photo.jpg"
    with Image.open(source) as image:
        rotated = image.convert("RGB").rotate(1.8, resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white")
        rotated.thumbnail((1600, 2200))
        rotated.save(photo, "JPEG", quality=82)

    entries: list[dict[str, object]] = [
        {
            "id": "quixote-scan-pdf",
            "pdf": str(scanned_pdf),
            "kind": "scanned-pdf",
            "language": "es",
            "pages": len(scans),
        },
        {
            "id": "quixote-photo",
            "image": str(photo),
            "kind": "photo",
            "language": "es",
        },
        {
            "id": "quixote-reference",
            "text": str(QUIXOTE / "djvu.txt"),
            "kind": "reference-text",
        },
    ]
    if mixed_pdf.is_file():
        entries.append(
            {
                "id": "mixed-pdf",
                "pdf": str(mixed_pdf),
                "kind": "mixed-pdf",
                "language": "es",
                "pages": len(scans) + 1,
            }
        )
    for image in sorted(rendered_dir.glob("page-*.png")):
        entries.append(
            {
                "id": f"quixote-rendered-{image.stem}",
                "image": str(image),
                "kind": "scanned-rendered",
                "language": "es",
                "dpi": 300,
            }
        )
    return entries


def main() -> int:
    PREPARED.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, object]] = []
    if BOE.is_file():
        entries.extend(prepare_boe())
    if QUIXOTE.is_dir():
        entries.extend(prepare_quixote())
    (PREPARED / "manifest.json").write_text(
        json.dumps(entries, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(entries, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
