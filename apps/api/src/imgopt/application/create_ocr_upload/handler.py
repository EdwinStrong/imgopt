from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from imgopt.application.create_ocr_upload.command import CreateOcrUploadCommand
from imgopt.application.ports import (
    CaptchaVerifier,
    Clock,
    IdGenerator,
    ObjectStorage,
    RateLimiter,
    UploadTicket,
)
from imgopt.domain.errors import RateLimited
from imgopt.domain.ocr import OcrContentType, OcrJob, OcrLimits, OcrSource, ocr_upload_key
from imgopt.domain.ocr_repository import OcrJobRepository


@dataclass(frozen=True, slots=True)
class CreateOcrUploadConfig:
    limits: OcrLimits
    job_ttl: timedelta
    upload_ttl: timedelta
    rate_limit_per_hour: int


@dataclass(frozen=True, slots=True)
class CreateOcrUploadResult:
    job: OcrJob
    upload: UploadTicket


class CreateOcrUploadHandler:
    """Validates an OCR upload, checks the rate limit, then Turnstile, then reserves a job."""

    def __init__(
        self,
        *,
        jobs: OcrJobRepository,
        storage: ObjectStorage,
        captcha: CaptchaVerifier,
        rate_limiter: RateLimiter,
        clock: Clock,
        ids: IdGenerator,
        config: CreateOcrUploadConfig,
    ) -> None:
        self._jobs = jobs
        self._storage = storage
        self._captcha = captcha
        self._rate_limiter = rate_limiter
        self._clock = clock
        self._ids = ids
        self._config = config

    def handle(self, command: CreateOcrUploadCommand) -> CreateOcrUploadResult:
        content_type = OcrContentType.parse(command.content_type)
        filename = self._config.limits.validate_upload(
            filename=command.filename,
            content_type=content_type,
            size=command.size,
        )

        decision = self._rate_limiter.hit(
            subject=command.remote_ip or "unknown",
            limit=self._config.rate_limit_per_hour,
            window_seconds=3600,
        )
        if not decision.allowed:
            raise RateLimited(
                "Upload limit reached. Try again later.",
                retry_after=decision.retry_after,
            )

        self._captcha.verify(
            token=command.turnstile_token,
            remote_ip=command.remote_ip,
        )

        now = self._clock.now()
        job_id = self._ids.new_job_id()
        job = OcrJob.create(
            job_id=job_id,
            source=OcrSource(
                key=ocr_upload_key(job_id),
                filename=filename,
                content_type=content_type,
                bytes=command.size,
            ),
            now=now,
            ttl=self._config.job_ttl,
        )
        self._jobs.add(job)

        ticket = self._storage.create_upload_ticket(
            job_id=job.id,
            content_type=content_type,
            size=command.size,
            expires_in=int(self._config.upload_ttl.total_seconds()),
            key=job.source.key,
        )
        return CreateOcrUploadResult(job=job, upload=ticket)
