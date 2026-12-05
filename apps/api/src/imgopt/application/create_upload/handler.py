from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from imgopt.application.create_upload.command import CreateUploadCommand
from imgopt.application.ports import (
    CaptchaVerifier,
    Clock,
    IdGenerator,
    ObjectStorage,
    RateLimiter,
    UploadTicket,
)
from imgopt.domain.errors import InvalidUpload, RateLimited
from imgopt.domain.job import Job, SourceImage
from imgopt.domain.job_repository import JobRepository
from imgopt.domain.values import ImageLimits, Tool, parse_content_type


@dataclass(frozen=True, slots=True)
class CreateUploadConfig:
    limits: ImageLimits
    job_ttl: timedelta
    upload_ttl: timedelta
    rate_limit_per_hour: int


@dataclass(frozen=True, slots=True)
class CreateUploadResult:
    job: Job
    upload: UploadTicket


class CreateUploadHandler:
    """Validates an upload, checks the rate limit, then Turnstile, then reserves a job."""

    def __init__(
        self,
        *,
        jobs: JobRepository,
        storage: ObjectStorage,
        captcha: CaptchaVerifier,
        rate_limiter: RateLimiter,
        clock: Clock,
        ids: IdGenerator,
        config: CreateUploadConfig,
    ) -> None:
        self._jobs = jobs
        self._storage = storage
        self._captcha = captcha
        self._rate_limiter = rate_limiter
        self._clock = clock
        self._ids = ids
        self._config = config

    def handle(self, command: CreateUploadCommand) -> CreateUploadResult:
        if command.tool != Tool.OPTIMIZE.value:
            raise InvalidUpload("Unknown tool.")

        content_type = parse_content_type(command.content_type)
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
        job = Job.create(
            job_id=job_id,
            source=SourceImage(
                key=f"uploads/{job_id}/original",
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
        )
        return CreateUploadResult(job=job, upload=ticket)
