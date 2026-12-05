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


def test_local_container_issues_and_verifies_job_tokens(tmp_path) -> None:
    from datetime import timedelta

    from imgopt.domain.values import JobId

    settings = Settings(
        _env_file=None,
        app_profile="local",
        local_storage_dir=tmp_path / "storage",
    )
    container = build_container(settings)
    job_id = JobId.new()
    token = container.job_tokens.issue(
        job_id=job_id,
        expires_at=container.clock.now() + timedelta(minutes=5),
    )
    container.job_tokens.verify(token=token, job_id=job_id, now=container.clock.now())


def test_aws_profile_rejects_empty_job_token_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSecrets:
        def __init__(self, **_kwargs: object) -> None:
            pass

        def get(self, name: str) -> str:
            return "" if name == "/imgopt/dev/job-token/secret" else "secret"

    monkeypatch.setattr("imgopt.bootstrap.SsmParameterStore", FakeSecrets)
    settings = Settings(
        _env_file=None,
        app_profile="aws",
        cloudfront_key_pair_id="K-LOCAL",
        origin_secret_param="/imgopt/dev/origin/secret",
        job_token_secret_param="/imgopt/dev/job-token/secret",
        captcha_mode="fake",
    )

    with pytest.raises(ValueError, match="job token secret parameter"):
        build_container(settings)
