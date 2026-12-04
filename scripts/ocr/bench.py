#!/usr/bin/env python3
"""Compare spike OCR output with a reference text and print quality metrics.

This is a benchmark harness, not product code. It uses `rapidfuzz` when
available and falls back to a small dynamic-programming edit distance.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import unicodedata
from pathlib import Path
from typing import Any

try:
    from rapidfuzz.distance import Levenshtein
except ImportError:  # pragma: no cover - the container installs rapidfuzz
    Levenshtein = None

ACCENTS = "áéíóúüñÁÉÍÓÚÜÑ"


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = text.replace("\u00ad", "").replace("\u00a0", " ")
    # PDF indexes use dot leaders; they are layout, not content.
    text = re.sub(r"(?:\.\s*){3,}", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return text.strip()


def edit_distance(left: str, right: str) -> int:
    if Levenshtein is not None:
        return int(Levenshtein.distance(left, right))
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for i, left_char in enumerate(left, 1):
        current = [i]
        for j, right_char in enumerate(right, 1):
            current.append(
                min(
                    previous[j] + 1,
                    current[j - 1] + 1,
                    previous[j - 1] + (left_char != right_char),
                )
            )
        previous = current
    return previous[-1]


def cer(reference: str, hypothesis: str) -> float:
    if not reference:
        return 0.0 if not hypothesis else 1.0
    return edit_distance(reference, hypothesis) / len(reference)


def wer(reference: str, hypothesis: str) -> float:
    ref_words = reference.split()
    hyp_words = hypothesis.split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0
    return edit_distance(" ".join(ref_words), " ".join(hyp_words)) / len(ref_words)


def accent_recall(reference: str, hypothesis: str) -> float:
    expected = sum(reference.count(char) for char in ACCENTS)
    if expected == 0:
        return 1.0
    found = sum(hypothesis.count(char) for char in ACCENTS)
    return min(found, expected) / expected


def sorted_lines(text: str) -> str:
    return "\n".join(sorted(line.strip() for line in text.splitlines() if line.strip()))


def flat(text: str) -> str:
    return re.sub(r"\s+", "", text)


def page_metrics(reference: str, page: dict[str, Any]) -> dict[str, Any]:
    hypothesis = normalize(page.get("text", ""))
    reference = normalize(reference)
    return {
        "input": page.get("input"),
        "width": page.get("width"),
        "height": page.get("height"),
        "inference_ms": page.get("inferenceMs"),
        "regions": len(page.get("regions", [])),
        "chars": len(hypothesis),
        "cer": cer(reference, hypothesis),
        "cer_flat": cer(flat(reference), flat(hypothesis)),
        "cer_sorted_lines": cer(normalize(sorted_lines(reference)), normalize(sorted_lines(hypothesis))),
        "wer": wer(reference, hypothesis),
        "accent_recall": accent_recall(reference, hypothesis),
        "avg_confidence": statistics.fmean(
            [region.get("confidence", 0.0) for region in page.get("regions", [])]
        )
        if page.get("regions")
        else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--label", default="boe")
    args = parser.parse_args()

    result = json.loads(args.results.read_text(encoding="utf-8"))
    pages = result.get("pages", [])
    references = [page for page in args.reference.read_text(encoding="utf-8").split("\f") if page.strip()]

    if len(references) != len(pages):
        print(
            f"warning: {len(pages)} OCR pages but {len(references)} reference pages; "
            "pairing by order"
        )

    metrics = [
        page_metrics(reference, page)
        for reference, page in zip(references, pages, strict=False)
    ]
    for metric in metrics:
        metric["label"] = args.label
        metric["model"] = result.get("model")
        metric["build_ms"] = result.get("buildMs")

    summary = {
        "label": args.label,
        "model": result.get("model"),
        "build_ms": result.get("buildMs"),
        "pages": len(metrics),
        "mean_cer": statistics.fmean(metric["cer"] for metric in metrics) if metrics else 1.0,
        "mean_cer_flat": statistics.fmean(metric["cer_flat"] for metric in metrics) if metrics else 1.0,
        "mean_wer": statistics.fmean(metric["wer"] for metric in metrics) if metrics else 1.0,
        "accent_recall": statistics.fmean(metric["accent_recall"] for metric in metrics) if metrics else 0.0,
        "mean_inference_ms": statistics.fmean(metric["inference_ms"] for metric in metrics) if metrics else 0.0,
        "p95_inference_ms": sorted(metric["inference_ms"] for metric in metrics)[
            max(0, int(len(metrics) * 0.95) - 1)
        ]
        if metrics
        else 0.0,
        "mean_confidence": statistics.fmean(metric["avg_confidence"] for metric in metrics) if metrics else 0.0,
        "page_metrics": metrics,
    }

    output = {"summary": summary}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
