from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from imgopt.application.create_upload.command import CreateUploadCommand
from imgopt.domain.job import Job, JobStage, JobVariant, SourceImage
from imgopt.domain.values import ContentType, JobId, VariantId

FIXED_NOW = datetime(2026, 11, 29, 18, 0, tzinfo=UTC)


@dataclass
class FrozenClock:
    current: datetime = FIXED_NOW

    def now(self) -> datetime:
        return self.current

    def advance(self, **kwargs: float) -> None:
        self.current = self.current + timedelta(**kwargs)


class StubIds:
    def __init__(self, job_id: JobId) -> None:
        self._job_id = job_id

    def new_job_id(self) -> JobId:
        return self._job_id


def upload_command(**overrides: object) -> CreateUploadCommand:
    values: dict[str, object] = {
        "filename": "foto.jpg",
        "content_type": "image/jpeg",
        "size": 4_821_337,
        "tool": "optimize",
        "turnstile_token": "test-token",
        "remote_ip": "203.0.113.10",
    }
    values.update(overrides)
    return CreateUploadCommand(**values)  # type: ignore[arg-type]


def pending_job(*, job_id: JobId | None = None, now: datetime = FIXED_NOW) -> Job:
    job_id = job_id or JobId.new()
    return Job.create(
        job_id=job_id,
        source=SourceImage(
            key=f"uploads/{job_id}/original",
            filename="foto.jpg",
            content_type=ContentType.JPEG,
            bytes=4_821_337,
        ),
        now=now,
        ttl=timedelta(hours=24),
    )


def succeeded_job(*, job_id: JobId | None = None, now: datetime = FIXED_NOW) -> Job:
    job = pending_job(job_id=job_id, now=now).mark_processing(now=now, attempts=1)
    variant = JobVariant(
        id=VariantId.AVIF,
        format="avif",
        label="AVIF",
        bytes=612_004,
        width=4032,
        height=3024,
        s3_key=f"outputs/{job.id}/avif",
    )
    job = job.with_progress(stage=JobStage.ENCODING, progress=60, now=now)
    return job.succeed(
        variants=(variant,),
        now=now,
        width=4032,
        height=3024,
    )


def expired_job(*, now: datetime = FIXED_NOW) -> Job:
    job = pending_job(now=now - timedelta(hours=25))
    return replace(job, expires_at=now - timedelta(hours=1))
