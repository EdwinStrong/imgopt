#!/usr/bin/env python3
"""Build deterministic OCR benchmark PDFs from the local corpus.

The source images live in `.local/ocr-corpus/prepared/` and are gitignored.
Outputs land in `.local/ocr-corpus/fixtures/`.

Pillow is required. When the host interpreter does not have it, the script
re-executes itself inside `imgopt-ocr-spike` (the phase-0 image already ships
Pillow) so the fixture generation stays one command.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
DPI = 300


def natural_key(value: str | Path) -> list[object]:
    """Sort `page-2` before `page-10`, with a stable fallback for text."""
    name = Path(value).name
    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", name)
    ]


def repeat_to(pages: list[Path], count: int) -> list[Path]:
    """Cycle `pages` until `count` entries; keep the source order."""
    if not pages or count <= 0:
        return []
    return [pages[index % len(pages)] for index in range(count)]


def page_files(directory: Path) -> list[Path]:
    """Return image pages in natural filename order."""
    return sorted(
        (path for path in directory.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES),
        key=natural_key,
    )


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_pdf(images: Iterable[Path], output: Path) -> None:
    """Write one lossless RGB PDF with all images, preserving pixel dimensions."""
    from PIL import Image

    frames = [Image.open(path).convert("RGB") for path in images]
    if not frames:
        raise ValueError(f"no images for {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    frames[0].save(
        output,
        "PDF",
        save_all=True,
        append_images=frames[1:],
        resolution=DPI,
    )
    for frame in frames:
        frame.close()


def build_pdf_from_jpegs(images: Iterable[Path], output: Path) -> None:
    """Embed JPEG pages directly with `/DCTDecode`, avoiding a lossless re-encode.

    Pillow's PDF writer inflates RGB pages to Flate, which takes a 20-page
    dense scan well over the 25 MiB upload limit. This minimal writer keeps the
    original JPEG bytes and sets the page box so PDFium renders at native 300
    DPI dimensions.
    """
    from PIL import Image

    paths = list(images)
    if not paths:
        raise ValueError(f"no images for {output}")

    objects: list[bytes] = []
    page_objects: list[int] = []
    next_object = 3
    for path in paths:
        page_objects.append(next_object)
        next_object += 3

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    kids = " ".join(f"{number} 0 R" for number in page_objects)
    objects.append(
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_objects)} >>".encode("ascii")
    )

    for path, page_object in zip(paths, page_objects):
        with Image.open(path) as image:
            width, height = image.size
            mode = image.mode
        color_space = {
            "L": "/DeviceGray",
            "1": "/DeviceGray",
            "RGB": "/DeviceRGB",
            "CMYK": "/DeviceCMYK",
        }.get(mode)
        if color_space is None:
            raise SystemExit(f"unsupported JPEG color mode {mode} in {path}")
        jpeg = path.read_bytes()
        page_width = width * 72 / DPI
        page_height = height * 72 / DPI
        content = (
            f"q\n{page_width:.4f} 0 0 {page_height:.4f} 0 0 cm\n/Im0 Do\nQ\n"
        ).encode("ascii")
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_width:.4f} {page_height:.4f}] "
                f"/Resources << /XObject << /Im0 {page_object + 1} 0 R >> >> "
                f"/Contents {page_object + 2} 0 R >>"
            ).encode("ascii")
        )
        objects.append(
            (
                f"<< /Type /XObject /Subtype /Image /Width {width} /Height {height} "
                f"/ColorSpace {color_space} /BitsPerComponent 8 /Filter /DCTDecode "
                f"/Length {len(jpeg)} >>\nstream\n"
            ).encode("ascii")
            + jpeg
            + b"\nendstream"
        )
        objects.append(
            f"<< /Length {len(content)} >>\nstream\n".encode("ascii")
            + content
            + b"endstream"
        )

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        handle.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for number, body in enumerate(objects, 1):
            offsets.append(handle.tell())
            handle.write(f"{number} 0 obj\n".encode("ascii"))
            handle.write(body)
            handle.write(b"\nendobj\n")
        xref = handle.tell()
        handle.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        handle.write(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            handle.write(f"{offset:010d} 00000 n \n".encode("ascii"))
        handle.write(
            (
                f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
                f"startxref\n{xref}\n%%EOF\n"
            ).encode("ascii")
        )


def _have_pillow() -> bool:
    try:
        import PIL  # noqa: F401
    except ImportError:
        return False
    return True


def _reexec_in_docker(args: argparse.Namespace, image: str) -> int:
    repo_root = Path(__file__).resolve().parents[2].resolve()
    docker = shutil.which("docker")
    if os.name == "nt" and docker and not Path(docker).suffix:
        candidate = Path(docker).with_suffix(".exe")
        if candidate.is_file():
            docker = str(candidate)
    if docker is None:
        raise SystemExit(
            "Pillow is not installed and Docker is unavailable. "
            "Install Pillow or run this script from a machine with Docker."
        )

    mounts: dict[str, str] = {str(repo_root): "/repo"}
    container_paths: dict[str, str] = {}
    for label, path in (("corpus", args.corpus), ("out", args.out)):
        resolved = path.resolve()
        if resolved.is_relative_to(repo_root):
            container_paths[label] = (
                "/repo/" + resolved.relative_to(repo_root).as_posix()
            )
        else:
            target = f"/external/{label}"
            mounts[str(resolved)] = target
            container_paths[label] = target

    command = [docker, "run", "--rm"]
    for host, container in mounts.items():
        command.extend(["-v", f"{host}:{container}"])
    command.extend(
        [
            "-w",
            "/repo",
            "-e",
            "IMGOPT_FIXTURES_IN_DOCKER=1",
            "--entrypoint",
            "python3",
            image,
            "scripts/ocr/make_fixtures.py",
            "--corpus",
            container_paths["corpus"],
            "--out",
            container_paths["out"],
        ]
    )
    if args.force:
        command.append("--force")
    return subprocess.call(command)


def build(corpus: Path, out: Path, *, force: bool) -> dict[str, dict[str, object]]:
    """Build the fixture set and return its manifest."""
    boe_pages = page_files(corpus / "prepared" / "boe20")
    dense_source = corpus / "prepared" / "quixote"
    dense_pages = [dense_source / name for name in ("p100.jpg", "p101.jpg", "p102.jpg")]
    if len(boe_pages) < 20:
        raise SystemExit(
            f"need 20 BOE pages in {corpus / 'prepared' / 'boe20'}, found {len(boe_pages)}"
        )
    if not all(path.is_file() for path in dense_pages):
        raise SystemExit(
            f"need Quixote scans in {dense_source}: p100.jpg, p101.jpg, p102.jpg"
        )

    outputs: dict[str, tuple[list[Path], Path, Callable[[list[Path], Path], None]]] = {
        "boe20.pdf": (boe_pages[:20], out / "boe20.pdf", build_pdf),
        "boe10.pdf": (boe_pages[:10], out / "boe10.pdf", build_pdf),
        "boe5.pdf": (boe_pages[:5], out / "boe5.pdf", build_pdf),
        "dense20.pdf": (
            repeat_to(dense_pages, 20),
            out / "dense20.pdf",
            build_pdf_from_jpegs,
        ),
    }

    manifest: dict[str, dict[str, object]] = {}
    out.mkdir(parents=True, exist_ok=True)
    for name, (pages, destination, builder) in outputs.items():
        if force or not destination.is_file():
            builder(pages, destination)
        manifest[name] = {
            "pages": len(pages),
            "dpi": DPI,
            "bytes": destination.stat().st_size,
            "sha256": sha256(destination),
            "sources": [str(page.relative_to(corpus)) for page in pages],
        }

    copies = {
        "quixote3.pdf": corpus / "prepared" / "quixote" / "quixote-scan.pdf",
        "mixed.pdf": corpus / "prepared" / "quixote" / "mixed.pdf",
        "text-layer.pdf": Path(__file__).resolve().parents[2]
        / "tests"
        / "e2e"
        / "fixtures"
        / "ocr-text.pdf",
    }
    for name, source in copies.items():
        destination = out / name
        if source.is_file():
            if force or not destination.is_file():
                shutil.copyfile(source, destination)
            manifest[name] = {
                "pages": None,
                "bytes": destination.stat().st_size,
                "sha256": sha256(destination),
                "sources": [str(source)],
            }

    manifest_path = out / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--corpus",
        type=Path,
        default=Path(".local/ocr-corpus"),
        help="local corpus root (default: .local/ocr-corpus)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path(".local/ocr-corpus/fixtures"),
        help="fixture destination (default: .local/ocr-corpus/fixtures)",
    )
    parser.add_argument(
        "--force", action="store_true", help="rebuild existing fixtures"
    )
    parser.add_argument(
        "--docker-image",
        default="imgopt-ocr-spike",
        help="image used when Pillow is missing (default: imgopt-ocr-spike)",
    )
    args = parser.parse_args(argv)

    if not args.corpus.is_dir():
        raise SystemExit(f"corpus not found: {args.corpus}")
    if not _have_pillow():
        if os.environ.get("IMGOPT_FIXTURES_IN_DOCKER") == "1":
            raise SystemExit("Pillow is required inside the fixture container")
        return _reexec_in_docker(args, args.docker_image)

    manifest = build(args.corpus.resolve(), args.out.resolve(), force=args.force)
    for name, entry in manifest.items():
        print(f"{name}: {entry['pages'] or '?'} pages, {entry['bytes']} bytes")
    print(f"manifest: {(args.out / 'manifest.json').resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
