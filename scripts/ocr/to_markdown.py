#!/usr/bin/env python3
"""Render a spike OCR JSON result as Markdown.

This is a demo utility for the phase-0 spike. The Rust OCR core will own the
canonical Markdown/JSON rendering in phase 1.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("results", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    data = json.loads(args.results.read_text(encoding="utf-8"))
    lines = [f"# OCR: {args.results.stem}", ""]
    for index, page in enumerate(data.get("pages", []), 1):
        source = Path(page.get("input", "")).name
        lines.extend(
            [
                f"## Page {index}" + (f" ({source})" if source else ""),
                "",
                page.get("text", "").strip(),
                "",
            ]
        )
    markdown = "\n".join(lines).rstrip() + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(markdown, encoding="utf-8")
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
