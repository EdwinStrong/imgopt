from __future__ import annotations

from pathlib import Path

import pytest
from fetch_models import MODELS, verify


def test_every_model_pins_a_sha256() -> None:
    assert MODELS

    for model in MODELS:
        digest = model["sha256"]
        assert len(digest) == 64
        assert int(digest, 16) >= 0


def test_verify_rejects_a_checksum_mismatch(tmp_path: Path) -> None:
    model = tmp_path / "model.onnx"
    model.write_bytes(b"not the pinned model")

    with pytest.raises(ValueError, match="checksum mismatch"):
        verify(model, "0" * 64)
