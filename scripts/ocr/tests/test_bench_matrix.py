from __future__ import annotations

from pathlib import Path

import pytest
from bench_matrix import (
    RunConfig,
    build_docker_command,
    compare_documents,
    parse_timings,
    summarize,
)


def test_parse_timings_reads_every_stage() -> None:
    stdout = (
        "input.pdf: 20 pages (0 text, 20 ocr) 149.4s\n"
        "timings ms: inspect=12 text_layer=0 render=6982 decode=41 "
        "ocr=140257 ocr_wall=70000 total=149355\n"
        "json: /out/document.json\n"
    )
    assert parse_timings(stdout) == {
        "inspect_ms": 12,
        "text_layer_ms": 0,
        "render_ms": 6982,
        "decode_ms": 41,
        "ocr_ms": 140257,
        "ocr_wall_ms": 70000,
        "total_ms": 149355,
    }


def test_parse_timings_rejects_missing_output() -> None:
    with pytest.raises(ValueError, match="timings"):
        parse_timings("no timings here")


def test_docker_command_carries_limits_and_tuning(tmp_path: Path) -> None:
    config = RunConfig(
        name="tuned",
        cpus=1.5,
        memory_mb=2048,
        threads=1,
        workers=5,
        region_batch=16,
        image_batch=2,
        opt_level=3,
        allow_spinning=False,
        pages="1-5",
    )
    command = build_docker_command(
        config,
        image="imgopt-ocr-runtime",
        fixture=tmp_path / "boe20.pdf",
        out_dir=tmp_path / "out",
        models_dir=tmp_path / "models",
    )
    joined = " ".join(command)
    assert "--cpus=1.5" in command
    assert "--memory=2048m" in command
    assert "--memory-swap=2048m" in command
    assert "boe20.pdf:/in/boe20.pdf:ro" in joined
    assert f"{tmp_path / 'models'}:/models:ro" in joined
    assert command[command.index("--threads") + 1] == "1"
    assert command[command.index("--workers") + 1] == "5"
    assert command[command.index("--region-batch") + 1] == "16"
    assert command[command.index("--image-batch") + 1] == "2"
    assert command[command.index("--opt-level") + 1] == "3"
    assert command[command.index("--allow-spinning") + 1] == "false"
    assert command[command.index("--pages") + 1] == "1-5"
    assert command[command.index("--stats-out") + 1] == "/out/stats.json"


def test_summarize_uses_median_and_estimates_gbs() -> None:
    config = RunConfig(name="baseline", cpus=2, memory_mb=2048, threads=2)
    runs = [
        {"wall_s": 10.0, "timings": {"ocr_ms": 9000}, "stats": {"ocr_ms": 9000}},
        {"wall_s": 14.0, "timings": {"ocr_ms": 13000}, "stats": {"ocr_ms": 13000}},
        {"wall_s": 12.0, "timings": {"ocr_ms": 11000}, "stats": {"ocr_ms": 11000}},
    ]
    summary = summarize(config, runs)
    assert summary["median_wall_s"] == 12.0
    assert summary["p95_wall_s"] == 14.0
    assert summary["gbs"] == pytest.approx(24.0)
    assert summary["median_ocr_ms"] == 11000
    assert summary["median_ocr_wall_ms"] == 0
    assert summary["workers"] == 1


def test_worker_configs_match_lambda_memory_tiers() -> None:
    from bench_matrix import CONFIGS

    five = CONFIGS["workers5"]
    assert (five.workers, five.memory_mb, five.cpus) == (5, 8846, 5)
    assert five.opt_level == 3
    assert five.allow_spinning is False
    four = CONFIGS["workers4"]
    assert (four.workers, four.memory_mb, four.cpus) == (4, 7077, 4)
    oversubscribed = CONFIGS["workers5_4vcpu"]
    assert (oversubscribed.workers, oversubscribed.memory_mb, oversubscribed.cpus) == (
        5,
        7077,
        4,
    )


def test_compare_documents_marks_identical_text() -> None:
    baseline = {
        "pages": [{"number": 1, "text": "hola mundo"}, {"number": 2, "text": "segunda"}]
    }
    same = {
        "pages": [{"number": 1, "text": "hola mundo"}, {"number": 2, "text": "segunda"}]
    }
    changed = {
        "pages": [
            {"number": 1, "text": "hola mundo!"},
            {"number": 2, "text": "segunda"},
        ]
    }

    identical = compare_documents(baseline, same)
    assert identical["identical"] is True
    assert identical["mean_cer"] == 0.0

    different = compare_documents(baseline, changed)
    assert different["identical"] is False
    assert different["changed_pages"] == [1]
    assert different["mean_cer"] > 0.0
