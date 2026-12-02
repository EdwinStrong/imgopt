from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from imgopt.application.create_upload.command import CreateUploadCommand
from imgopt.domain.job import Job, JobStage, JobVariant, SourceImage
from imgopt.domain.ocr import (
    OcrArtifact,
    OcrArtifactId,
    OcrContentType,
    OcrJob,
    OcrJobStage,
    OcrSource,
    ocr_output_key,
    ocr_upload_key,
)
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


def pending_ocr_job(*, job_id: JobId | None = None, now: datetime = FIXED_NOW) -> OcrJob:
    job_id = job_id or JobId.new()
    return OcrJob.create(
        job_id=job_id,
        source=OcrSource(
            key=ocr_upload_key(job_id),
            filename="escaneo.pdf",
            content_type=OcrContentType.PDF,
            bytes=1_241_173,
        ),
        now=now,
        ttl=timedelta(hours=24),
    )


def succeeded_ocr_job(*, job_id: JobId | None = None, now: datetime = FIXED_NOW) -> OcrJob:
    job = pending_ocr_job(job_id=job_id, now=now).mark_processing(now=now, attempts=1)
    job = job.with_progress(stage=OcrJobStage.RECOGNIZING, progress=60, now=now)
    artifacts = (
        OcrArtifact(
            id=OcrArtifactId.JSON,
            format="json",
            bytes=3_007,
            pages=1,
            text_pages=0,
            ocr_pages=1,
            confidence=0.993,
            s3_key=ocr_output_key(job.id, OcrArtifactId.JSON),
        ),
        OcrArtifact(
            id=OcrArtifactId.MARKDOWN,
            format="md",
            bytes=1_204,
            pages=1,
            text_pages=0,
            ocr_pages=1,
            confidence=0.993,
            s3_key=ocr_output_key(job.id, OcrArtifactId.MARKDOWN),
        ),
    )
    return job.succeed(artifacts=artifacts, now=now)
