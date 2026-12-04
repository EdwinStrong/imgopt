#!/usr/bin/env python3
"""Run the OCR benchmark matrix against the local Lambda-like container.

Each configuration is executed with Docker `--cpus`/`--memory` limits that
approximate a Lambda memory setting. The runner captures the CLI stage timings,
the stats JSON, wall time, estimated GB-s and text drift against the baseline.

Examples:
    python scripts/ocr/bench_matrix.py --list-configs
    python scripts/ocr/bench_matrix.py --configs baseline,single,quad --repeats 3
    python scripts/ocr/bench_matrix.py --configs baseline,tuned --fixture boe10.pdf
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from bench import cer, normalize

TIMINGS_RE = re.compile(r"^timings ms: (.+)$", re.MULTILINE)
STAGES = ("inspect", "text_layer", "render", "decode", "ocr", "ocr_wall", "total")


@dataclass(frozen=True)
class RunConfig:
    """One benchmark point: container limits plus OCR runtime tuning."""

    name: str
    cpus: float
    memory_mb: int
    threads: int
    workers: int = 1
    dpi: int = 300
    det_limit: int = 960
    size: str = "small"
    region_batch: int | None = None
    image_batch: int | None = None
    opt_level: int = 1
    allow_spinning: bool | None = None
    pages: str | None = None


CONFIGS: dict[str, RunConfig] = {
    # Current production shape: 2 vCPU, 2 intra-op threads.
    "baseline": RunConfig(name="baseline", cpus=2, memory_mb=3008, threads=2),
    # One page worker: the unit cost used by architecture A and B.
    "single": RunConfig(name="single", cpus=1, memory_mb=1769, threads=1),
    # Four independent page workers, for the parallel scaling curve.
    "quad": RunConfig(name="quad", cpus=4, memory_mb=7076, threads=4),
    # Cheap tuning probe: Level3, 16 recognition crops per inference.
    "tuned": RunConfig(
        name="tuned",
        cpus=1,
        memory_mb=1769,
        threads=1,
        region_batch=16,
        opt_level=3,
    ),
    # Architecture A: in-process page workers. Lambda maps 1,769 MB to one
    # vCPU, so 7,077 MB is 4 vCPU and 8,846 MB is the 5-vCPU tier.
    "workers4": RunConfig(
        name="workers4",
        cpus=4,
        memory_mb=7077,
        threads=1,
        workers=4,
        opt_level=3,
        allow_spinning=False,
    ),
    "workers5": RunConfig(
        name="workers5",
        cpus=5,
        memory_mb=8846,
        threads=1,
        workers=5,
        opt_level=3,
        allow_spinning=False,
    ),
    # Five workers on the 4-vCPU/7,077 MB tier: useful as the oversubscription
    # control, not as a deployable shape.
    "workers5_4vcpu": RunConfig(
        name="workers5_4vcpu",
        cpus=4,
        memory_mb=7077,
        threads=1,
        workers=5,
        opt_level=3,
        allow_spinning=False,
    ),
}


def parse_timings(stdout: str) -> dict[str, int]:
    """Parse the CLI `timings ms:` line into a stage -> milliseconds map."""
    match = TIMINGS_RE.search(stdout)
    if match is None:
        raise ValueError("CLI output does not contain a 'timings ms:' line")
    values: dict[str, int] = {}
    for item in match.group(1).split():
        key, separator, raw = item.partition("=")
        if not separator:
            raise ValueError(f"malformed timing item: {item}")
        values[f"{key}_ms"] = int(raw)
    missing = [f"{stage}_ms" for stage in STAGES if f"{stage}_ms" not in values]
    if missing:
        raise ValueError(f"CLI output is missing stages: {', '.join(missing)}")
    return values


def build_docker_command(
    config: RunConfig,
    *,
    image: str,
    fixture: Path,
    out_dir: Path,
    models_dir: Path,
    fixture_mount: str = "/in",
    models_mount: str = "/models",
    container_out: str = "/out",
) -> list[str]:
    """Build the docker invocation for one run without touching the filesystem."""
    fixture = fixture.resolve()
    models_dir = models_dir.resolve()
    out_dir = out_dir.resolve()
    container_fixture = f"{fixture_mount}/{fixture.name}"
    command = [
        "docker",
        "run",
        "--rm",
        f"--cpus={config.cpus}",
        f"--memory={config.memory_mb}m",
        # Lambda has no swap; matching the two limits prevents a
        # memory-starved run from thrashing instead of failing fast.
        f"--memory-swap={config.memory_mb}m",
        "-v",
        f"{fixture}:{container_fixture}:ro",
        "-v",
        f"{models_dir}:{models_mount}:ro",
        "-v",
        f"{out_dir}:{container_out}",
        image,
        "--input",
        container_fixture,
        "--out",
        f"{container_out}/document.json",
        "--markdown",
        f"{container_out}/document.md",
        "--stats-out",
        f"{container_out}/stats.json",
        "--models",
        models_mount,
        "--size",
        config.size,
        "--threads",
        str(config.threads),
        "--workers",
        str(config.workers),
        "--dpi",
        str(config.dpi),
        "--det-limit",
        str(config.det_limit),
        "--opt-level",
        str(config.opt_level),
    ]
    if config.region_batch is not None:
        command.extend(["--region-batch", str(config.region_batch)])
    if config.image_batch is not None:
        command.extend(["--image-batch", str(config.image_batch)])
    if config.allow_spinning is not None:
        command.extend(
            ["--allow-spinning", "true" if config.allow_spinning else "false"]
        )
    if config.pages:
        command.extend(["--pages", config.pages])
    return command


def summarize(config: RunConfig, runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Median/p95 wall and stage times plus the Lambda GB-s estimate."""
    if not runs:
        raise ValueError("cannot summarize an empty run list")
    walls = sorted(float(run["wall_s"]) for run in runs)
    median_wall = statistics.median(walls)
    p95_index = max(0, math.ceil(0.95 * len(walls)) - 1)
    summary: dict[str, Any] = {
        "name": config.name,
        "cpus": config.cpus,
        "memory_mb": config.memory_mb,
        "threads": config.threads,
        "workers": config.workers,
        "runs": len(runs),
        "median_wall_s": round(median_wall, 3),
        "p95_wall_s": round(walls[p95_index], 3),
        "min_wall_s": round(walls[0], 3),
        "max_wall_s": round(walls[-1], 3),
        # Lambda bills allocated memory for the whole invocation.
        "gbs": round(config.memory_mb / 1024 * median_wall, 2),
    }
    for stage in STAGES:
        values = [int(run["timings"].get(f"{stage}_ms", 0)) for run in runs]
        summary[f"median_{stage}_ms"] = round(statistics.median(values))
    peak_rss = [int(run["stats"].get("peak_rss_kb", 0)) for run in runs]
    summary["median_peak_rss_kb"] = round(statistics.median(peak_rss))
    summary["max_peak_rss_kb"] = max(peak_rss)
    summary["max_rss_pct"] = round(max(peak_rss) / (config.memory_mb * 1024) * 100, 1)
    return summary


def compare_documents(
    baseline: dict[str, Any], candidate: dict[str, Any]
) -> dict[str, Any]:
    """Compare page text by page number and report CER drift against baseline."""
    baseline_pages = {
        int(page["number"]): page.get("text", "") for page in baseline.get("pages", [])
    }
    candidate_pages = {
        int(page["number"]): page.get("text", "") for page in candidate.get("pages", [])
    }
    numbers = sorted(set(baseline_pages) | set(candidate_pages))
    changed: list[int] = []
    distances: list[float] = []
    for number in numbers:
        reference = normalize(baseline_pages.get(number, ""))
        hypothesis = normalize(candidate_pages.get(number, ""))
        distance = cer(reference, hypothesis)
        distances.append(distance)
        if reference != hypothesis:
            changed.append(number)
    return {
        "identical": not changed,
        "pages": len(numbers),
        "changed_pages": changed,
        "mean_cer": round(statistics.fmean(distances), 6) if distances else 0.0,
        "max_cer": round(max(distances), 6) if distances else 0.0,
    }


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def run_config(
    config: RunConfig,
    *,
    image: str,
    fixture: Path,
    models_dir: Path,
    out_root: Path,
    repeats: int,
    timeout_s: int,
    label: str = "run",
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Execute one config `repeats` times and return metadata plus documents."""
    runs: list[dict[str, Any]] = []
    documents: list[dict[str, Any]] = []
    for index in range(1, repeats + 1):
        run_dir = out_root / config.name / f"{label}-{index}"
        run_dir.mkdir(parents=True, exist_ok=True)
        command = build_docker_command(
            config,
            image=image,
            fixture=fixture,
            out_dir=run_dir,
            models_dir=models_dir,
        )
        started = time.monotonic()
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        wall_s = time.monotonic() - started
        (run_dir / "stdout.log").write_text(completed.stdout, encoding="utf-8")
        (run_dir / "stderr.log").write_text(completed.stderr, encoding="utf-8")
        if completed.returncode != 0:
            tail = "\n".join(completed.stderr.strip().splitlines()[-20:])
            raise RuntimeError(
                f"{config.name} {label}-{index} failed with exit {completed.returncode}:\n{tail}"
            )
        timings = parse_timings(completed.stdout)
        stats = _load_json(run_dir / "stats.json")
        document = _load_json(run_dir / "document.json")
        runs.append(
            {
                "config": asdict(config),
                "run": index,
                "label": label,
                "wall_s": round(wall_s, 3),
                "timings": timings,
                "stats": stats,
                "command": command,
            }
        )
        documents.append(document)
    return runs, documents


def _quality(
    baseline_documents: list[dict[str, Any]],
    candidate_documents: list[dict[str, Any]],
) -> dict[str, Any]:
    if not baseline_documents:
        return {}
    comparisons = [
        compare_documents(baseline_documents[0], candidate)
        for candidate in candidate_documents
    ]
    return {
        "all_identical": all(item["identical"] for item in comparisons),
        "worst_mean_cer": round(max(item["mean_cer"] for item in comparisons), 6),
        "worst_max_cer": round(max(item["max_cer"] for item in comparisons), 6),
        "changed_pages": sorted(
            {page for item in comparisons for page in item["changed_pages"]}
        ),
    }


def _write_outputs(
    out_root: Path,
    summaries: list[dict[str, Any]],
    results: list[dict[str, Any]],
) -> None:
    (out_root / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (out_root / "summary.json").write_text(
        json.dumps(summaries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    with (out_root / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
        fieldnames = sorted({key for summary in summaries for key in summary})
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(summaries)


def _print_table(summaries: list[dict[str, Any]]) -> None:
    header = (
        f"{'config':<12} {'wall p50':>9} {'p95':>8} {'GB-s':>6} "
        f"{'OCR p50':>9} {'RSS%':>6} {'drift':>7}"
    )
    print(header)
    print("-" * len(header))
    for summary in summaries:
        if summary.get("failed"):
            print(f"{summary['name']:<12} FAILED: {summary.get('error', '')}")
            continue
        quality = summary.get("quality", {})
        if not quality:
            drift = "n/a"
        elif quality.get("all_identical"):
            drift = "same"
        else:
            drift = f"{quality.get('worst_mean_cer', 0):.5f}"
        ocr_wall = summary.get("median_ocr_wall_ms") or summary["median_ocr_ms"]
        print(
            f"{summary['name']:<12} {summary['median_wall_s']:>8.1f}s "
            f"{summary['p95_wall_s']:>7.1f}s {summary['gbs']:>6.0f} "
            f"{ocr_wall / 1000:>8.1f}s "
            f"{summary.get('max_rss_pct', 0):>5.1f}% {drift:>7}"
        )


def main(argv: list[str] | None = None) -> int:
    repo_root = Path(__file__).resolve().parents[2]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixtures-dir",
        type=Path,
        default=repo_root / ".local/ocr-corpus/fixtures",
    )
    parser.add_argument("--fixture", default="boe20.pdf")
    parser.add_argument(
        "--models-dir",
        type=Path,
        default=repo_root / ".local/ocr-models",
    )
    parser.add_argument("--image", default="imgopt-ocr-runtime")
    parser.add_argument(
        "--out",
        type=Path,
        default=repo_root / ".local/bench",
        help="results root (a timestamped directory is created inside)",
    )
    parser.add_argument(
        "--configs",
        default="baseline,single,quad",
        help=f"comma-separated: {', '.join(sorted(CONFIGS))} or a JSON file",
    )
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=0)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument(
        "--prepare", action="store_true", help="generate fixtures first"
    )
    parser.add_argument(
        "--build", action="store_true", help="rebuild the runtime image first"
    )
    parser.add_argument("--list-configs", action="store_true")
    args = parser.parse_args(argv)

    if args.list_configs:
        for config in CONFIGS.values():
            print(
                f"{config.name}: cpus={config.cpus} memory={config.memory_mb}MB "
                f"threads={config.threads} workers={config.workers} "
                f"region_batch={config.region_batch} opt_level={config.opt_level}"
            )
        return 0

    fixture = args.fixtures_dir / args.fixture
    if args.prepare or not fixture.is_file():
        prepare = [
            sys.executable,
            str(repo_root / "scripts/ocr/make_fixtures.py"),
        ]
        print("preparing fixtures:", " ".join(prepare))
        subprocess.run(prepare, cwd=repo_root, check=True)
    if not fixture.is_file():
        print(f"fixture not found: {fixture}", file=sys.stderr)
        return 2

    if args.build:
        print("building:", args.image)
        subprocess.run(
            ["docker", "build", "-f", "docker/ocr/Dockerfile", "-t", args.image, "."],
            cwd=repo_root,
            check=True,
        )

    if args.configs.endswith(".json"):
        raw = json.loads(Path(args.configs).read_text(encoding="utf-8"))
        configs = [RunConfig(**item) for item in raw]
    else:
        names = [name.strip() for name in args.configs.split(",") if name.strip()]
        unknown = [name for name in names if name not in CONFIGS]
        if unknown:
            print(f"unknown configs: {', '.join(unknown)}", file=sys.stderr)
            return 2
        configs = [CONFIGS[name] for name in names]
    if not configs:
        print("no configs selected", file=sys.stderr)
        return 2

    timestamp = time.strftime("%Y%m%d-%H%M%S")
    out_root = args.out / f"{fixture.stem}-{timestamp}"
    out_root.mkdir(parents=True, exist_ok=True)
    print(f"results: {out_root}")

    baseline_documents: list[dict[str, Any]] = []
    documents_by_config: dict[str, list[dict[str, Any]]] = {}
    summaries: list[dict[str, Any]] = []
    all_runs: list[dict[str, Any]] = []
    for config in configs:
        if args.warmup:
            print(f"{config.name}: {args.warmup} warmup run(s)")
            run_config(
                config,
                image=args.image,
                fixture=fixture,
                models_dir=args.models_dir,
                out_root=out_root,
                repeats=args.warmup,
                timeout_s=args.timeout,
                label="warmup",
            )
        print(f"{config.name}: {args.repeats} measured run(s)")
        try:
            runs, documents = run_config(
                config,
                image=args.image,
                fixture=fixture,
                models_dir=args.models_dir,
                out_root=out_root,
                repeats=args.repeats,
                timeout_s=args.timeout,
            )
        except (RuntimeError, subprocess.TimeoutExpired) as error:
            summary = {
                "name": config.name,
                "cpus": config.cpus,
                "memory_mb": config.memory_mb,
                "threads": config.threads,
                "workers": config.workers,
                "runs": 0,
                "failed": True,
                "error": str(error).splitlines()[0],
            }
            summaries.append(summary)
            print(f"{config.name}: FAILED - {summary['error']}", file=sys.stderr)
            continue
        summary = summarize(config, runs)
        if config.name == "baseline":
            baseline_documents = documents
        documents_by_config[config.name] = documents
        all_runs.extend(runs)
        summaries.append(summary)

    if baseline_documents:
        for summary in summaries:
            summary["quality"] = _quality(
                baseline_documents, documents_by_config.get(summary["name"], [])
            )

    _write_outputs(out_root, summaries, all_runs)
    _print_table(summaries)
    print(f"\nsummary: {out_root / 'summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
