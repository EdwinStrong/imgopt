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
    assert container.origin_secret is None


def test_aws_profile_requires_origin_secret_parameter() -> None:
    settings = Settings(
        _env_file=None,
        app_profile="aws",
        cloudfront_key_pair_id="K-LOCAL",
        captcha_mode="fake",
    )

    with pytest.raises(ValueError, match="IMGOPT_ORIGIN_SECRET_PARAM"):
        build_container(settings)


def test_aws_profile_loads_origin_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSecrets:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get(self, _name: str) -> str:
            return "loaded-origin-secret"

    monkeypatch.setattr("imgopt.bootstrap.SsmParameterStore", FakeSecrets)
    settings = Settings(
        _env_file=None,
        app_profile="aws",
        aws_endpoint_url="http://localhost:4566",
        cloudfront_key_pair_id="K-LOCAL",
        origin_secret_param="/imgopt/dev/origin/secret",
        captcha_mode="fake",
    )

    container = build_container(settings)

    assert container.origin_secret == "loaded-origin-secret"


def test_aws_turnstile_requires_expected_hostname(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeSecrets:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get(self, _name: str) -> str:
            return "secret"

    monkeypatch.setattr("imgopt.bootstrap.SsmParameterStore", FakeSecrets)
    settings = Settings(
        _env_file=None,
        app_profile="aws",
        aws_endpoint_url="http://localhost:4566",
        cloudfront_key_pair_id="K-LOCAL",
        origin_secret_param="/imgopt/dev/origin/secret",
        captcha_mode="turnstile",
        turnstile_hostname=None,
    )

    with pytest.raises(ValueError, match="IMGOPT_TURNSTILE_HOSTNAME"):
        build_container(settings)
