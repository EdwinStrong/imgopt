from __future__ import annotations

from datetime import timedelta

import pytest

from imgopt.domain.errors import InvalidJobToken
from imgopt.domain.job_token import JobTokenCodec
from imgopt.domain.values import JobId
from tests.helpers import FIXED_NOW

pytestmark = pytest.mark.unit


def _codec() -> JobTokenCodec:
    return JobTokenCodec(secret=b"unit-test-secret-not-for-production")


def test_round_trip_accepts_its_own_token() -> None:
    codec = _codec()
    job_id = JobId.new()
    token = codec.issue(job_id=job_id, expires_at=FIXED_NOW + timedelta(hours=1))
    codec.verify(token=token, job_id=job_id, now=FIXED_NOW)


def test_rejects_token_for_another_job() -> None:
    codec = _codec()
    token = codec.issue(job_id=JobId.new(), expires_at=FIXED_NOW + timedelta(hours=1))
    with pytest.raises(InvalidJobToken):
        codec.verify(token=token, job_id=JobId.new(), now=FIXED_NOW)


def test_rejects_expired_token() -> None:
    codec = _codec()
    job_id = JobId.new()
    token = codec.issue(job_id=job_id, expires_at=FIXED_NOW)
    with pytest.raises(InvalidJobToken):
        codec.verify(token=token, job_id=job_id, now=FIXED_NOW)


def test_rejects_tampered_token() -> None:
    codec = _codec()
    job_id = JobId.new()
    token = codec.issue(job_id=job_id, expires_at=FIXED_NOW + timedelta(hours=1))
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    with pytest.raises(InvalidJobToken):
        codec.verify(token=tampered, job_id=job_id, now=FIXED_NOW)


@pytest.mark.parametrize("token", ["", "v1", "v1.nope", "v1.a.b.c.d", "v1.a.b.é"])
def test_rejects_malformed_token(token: str) -> None:
    with pytest.raises(InvalidJobToken):
        _codec().verify(token=token, job_id=JobId.new(), now=FIXED_NOW)
