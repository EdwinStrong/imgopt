from __future__ import annotations

import pytest

from imgopt.adapters.outbound.local.fake_captcha import FakeCaptchaVerifier
from imgopt.bootstrap import build_container
from imgopt.config import Settings

pytestmark = pytest.mark.component


def test_local_captcha_mode_uses_fake_verifier(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IMGOPT_CAPTCHA", "fake")
    settings = Settings(
        _env_file=None,
        app_profile="aws",
        cloudfront_key_pair_id="K-LOCAL",
        cloudfront_base_url="http://localhost:8080",
        aws_endpoint_url="http://localhost:4566",
        s3_public_endpoint="http://localhost:4566",
    )

    container = build_container(settings)

    assert isinstance(container.captcha, FakeCaptchaVerifier)
    assert container.settings.cloudfront_base_url == "http://localhost:8080"
