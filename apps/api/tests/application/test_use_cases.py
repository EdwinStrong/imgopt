from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from imgopt.adapters.outbound.local.fake_captcha import FakeCaptchaVerifier
from imgopt.adapters.outbound.local.fake_rate_limiter import InMemoryRateLimiter
from imgopt.adapters.outbound.local.in_memory_jobs import InMemoryJobRepository
from imgopt.adapters.outbound.local.local_storage import LocalObjectStorage
from imgopt.application.create_upload.handler import CreateUploadConfig, CreateUploadHandler
from imgopt.application.get_job.handler import GetJobHandler
from imgopt.application.get_job.query import GetJobQuery
from imgopt.application.request_download.handler import RequestDownloadHandler
from imgopt.application.request_download.query import RequestDownloadQuery
from imgopt.domain.errors import (
    CaptchaRejected,
    InvalidUpload,
    JobNotFound,
    JobNotReady,
    RateLimited,
    UnsupportedContentType,
    UploadTooLarge,
    VariantUnavailable,
)
from imgopt.domain.job import JobStatus
from imgopt.domain.values import ImageLimits, JobId, VariantId
from tests.helpers import (
    FIXED_NOW,
    FrozenClock,
    StubIds,
    expired_job,
    pending_job,
    succeeded_job,
    upload_command,
)


class RecordingSigner:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    def sign(self, *, key: str, filename: str, expires_at):
        self.calls.append({"key": key, "filename": filename, "expires_at": expires_at})
        return f"https://cdn.test/{key}?filename={filename}"


def build_handler(
    tmp_path: Path,
    *,
    clock: FrozenClock | None = None,
    rate_limit_per_hour: int = 20,
):
    clock = clock or FrozenClock()
    jobs = InMemoryJobRepository()
    storage = LocalObjectStorage(
        root=tmp_path / "storage",
        base_url="http://testserver",
        clock=clock,
    )
    handler = CreateUploadHandler(
        jobs=jobs,
        storage=storage,
        captcha=FakeCaptchaVerifier(),
        rate_limiter=InMemoryRateLimiter(),
        clock=clock,
        ids=StubIds(JobId.parse("7f1c0f7e-6a1e-4f0e-9f4e-2a1d6c3b8e11")),
        config=CreateUploadConfig(
            limits=ImageLimits(max_bytes=25 * 1024 * 1024),
            job_ttl=timedelta(hours=24),
            upload_ttl=timedelta(minutes=10),
            rate_limit_per_hour=rate_limit_per_hour,
        ),
    )
    return handler, jobs, clock, storage


def test_create_upload_persists_pending_job(tmp_path: Path) -> None:
    handler, jobs, clock, _ = build_handler(tmp_path)
    result = handler.handle(upload_command())

    assert result.job.status is JobStatus.PENDING_UPLOAD
    assert result.job.source.filename == "foto.jpg"
    assert result.job.source.key == f"uploads/{result.job.id}/original"
    assert result.job.expires_at == FIXED_NOW + timedelta(hours=24)
    assert jobs.get(result.job.id) == result.job
    assert result.upload.url.endswith(f"/api/v1/dev/uploads/{result.job.id}")
    assert result.upload.expires_at == clock.now() + timedelta(minutes=10)


def test_create_upload_rejects_bad_token(tmp_path: Path) -> None:
    handler, jobs, _, _ = build_handler(tmp_path)
    with pytest.raises(CaptchaRejected):
        handler.handle(upload_command(turnstile_token="invalid-token"))
    assert jobs.get(JobId.parse("7f1c0f7e-6a1e-4f0e-9f4e-2a1d6c3b8e11")) is None


def test_create_upload_rejects_unknown_tool(tmp_path: Path) -> None:
    handler, _, _, _ = build_handler(tmp_path)
    with pytest.raises(InvalidUpload):
        handler.handle(upload_command(tool="compress"))


def test_create_upload_rejects_gif(tmp_path: Path) -> None:
    handler, _, _, _ = build_handler(tmp_path)
    with pytest.raises(UnsupportedContentType):
        handler.handle(upload_command(content_type="image/gif"))


def test_create_upload_rejects_too_large(tmp_path: Path) -> None:
    handler, _, _, _ = build_handler(tmp_path)
    with pytest.raises(UploadTooLarge):
        handler.handle(upload_command(size=26 * 1024 * 1024))


def test_create_upload_rate_limit(tmp_path: Path) -> None:
    handler, _, _, _ = build_handler(tmp_path, rate_limit_per_hour=0)
    with pytest.raises(RateLimited) as error:
        handler.handle(upload_command())
    assert error.value.status == 429
    assert error.value.retry_after is not None


def test_get_job_returns_pending_job(tmp_path: Path) -> None:
    handler, jobs, clock, _ = build_handler(tmp_path)
    result = handler.handle(upload_command())
    get_job = GetJobHandler(jobs=jobs, clock=clock)
    assert get_job.handle(GetJobQuery(job_id=result.job.id)).id == result.job.id


def test_get_job_hides_missing_jobs() -> None:
    get_job = GetJobHandler(jobs=InMemoryJobRepository(), clock=FrozenClock())
    with pytest.raises(JobNotFound):
        get_job.handle(GetJobQuery(job_id=JobId.new()))


def test_request_download_signs_existing_variant() -> None:
    jobs = InMemoryJobRepository()
    job = succeeded_job()
    jobs.add(job)
    signer = RecordingSigner()
    handler = RequestDownloadHandler(
        jobs=jobs,
        signer=signer,
        clock=FrozenClock(),
        url_ttl=timedelta(minutes=10),
    )
    ticket = handler.handle(RequestDownloadQuery(job_id=job.id, variant="avif"))

    assert ticket.filename == "foto-avif.avif"
    assert ticket.url.startswith("https://cdn.test/outputs/")
    assert signer.calls[0]["key"] == f"outputs/{job.id}/avif"


def test_request_download_before_ready() -> None:
    jobs = InMemoryJobRepository()
    job = pending_job()
    jobs.add(job)
    handler = RequestDownloadHandler(
        jobs=jobs,
        signer=RecordingSigner(),
        clock=FrozenClock(),
        url_ttl=timedelta(minutes=10),
    )
    with pytest.raises(JobNotReady):
        handler.handle(RequestDownloadQuery(job_id=job.id, variant="avif"))


def test_request_download_unknown_variant() -> None:
    jobs = InMemoryJobRepository()
    job = succeeded_job()
    jobs.add(job)
    handler = RequestDownloadHandler(
        jobs=jobs,
        signer=RecordingSigner(),
        clock=FrozenClock(),
        url_ttl=timedelta(minutes=10),
    )
    with pytest.raises(VariantUnavailable):
        handler.handle(RequestDownloadQuery(job_id=job.id, variant="thumb"))


def test_request_download_expired_job() -> None:
    jobs = InMemoryJobRepository()
    job = expired_job()
    jobs.add(job)
    handler = RequestDownloadHandler(
        jobs=jobs,
        signer=RecordingSigner(),
        clock=FrozenClock(),
        url_ttl=timedelta(minutes=10),
    )
    with pytest.raises(JobNotFound):
        handler.handle(RequestDownloadQuery(job_id=job.id, variant="avif"))


def test_variant_enum_is_used() -> None:
    assert VariantId("avif") is VariantId.AVIF
