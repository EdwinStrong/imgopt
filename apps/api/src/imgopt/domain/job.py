from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from imgopt.domain.errors import (
    InvalidTransition,
    JobNotFound,
    JobNotReady,
    VariantUnavailable,
)
from imgopt.domain.values import ContentType, JobId, VariantId


class JobStatus(StrEnum):
    PENDING_UPLOAD = "pending_upload"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


class JobStage(StrEnum):
    DOWNLOADING = "downloading"
    VALIDATING = "validating"
    RESIZING = "resizing"
    ENCODING = "encoding"
    UPLOADING = "uploading"
    FINALIZING = "finalizing"
    DONE = "done"


@dataclass(frozen=True, slots=True)
class SourceImage:
    key: str
    filename: str
    content_type: ContentType
    bytes: int
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True, slots=True)
class JobVariant:
    id: VariantId
    format: str
    label: str
    bytes: int
    width: int
    height: int
    s3_key: str


@dataclass(frozen=True, slots=True)
class JobError:
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class Job:
    """Immutable job aggregate.

    Every state transition returns a new instance. Persistence adapters decide
    how to make those transitions atomic; the domain only enforces which ones
    are legal.
    """

    id: JobId
    status: JobStatus
    progress: int
    stage: JobStage | None
    source: SourceImage
    variants: tuple[JobVariant, ...]
    error: JobError | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    attempts: int = 0
    processing_started_at: datetime | None = None

    @classmethod
    def create(
        cls,
        *,
        job_id: JobId,
        source: SourceImage,
        now: datetime,
        ttl: timedelta,
    ) -> Job:
        return cls(
            id=job_id,
            status=JobStatus.PENDING_UPLOAD,
            progress=0,
            stage=None,
            source=source,
            variants=(),
            error=None,
            created_at=now,
            updated_at=now,
            expires_at=now + ttl,
        )

    def is_expired(self, now: datetime) -> bool:
        return now >= self.expires_at

    def assert_readable(self, now: datetime) -> None:
        if self.is_expired(now):
            raise JobNotFound("This job has expired or does not exist.")

    def mark_processing(self, *, now: datetime, attempts: int) -> Job:
        if self.status is not JobStatus.PENDING_UPLOAD:
            raise InvalidTransition(f"Cannot start a job in state {self.status}.")
        return replace(
            self,
            status=JobStatus.PROCESSING,
            progress=5,
            stage=JobStage.DOWNLOADING,
            updated_at=now,
            processing_started_at=now,
            attempts=attempts,
        )

    def with_progress(self, *, stage: JobStage, progress: int, now: datetime) -> Job:
        if self.status is not JobStatus.PROCESSING:
            raise InvalidTransition(f"Cannot report progress for state {self.status}.")
        bounded = max(self.progress, min(progress, 99))
        return replace(
            self,
            stage=stage,
            progress=bounded,
            updated_at=now,
        )

    def succeed(
        self,
        *,
        variants: tuple[JobVariant, ...],
        now: datetime,
        width: int | None = None,
        height: int | None = None,
    ) -> Job:
        if self.status is not JobStatus.PROCESSING:
            raise InvalidTransition(f"Cannot finish a job in state {self.status}.")
        if not variants:
            raise InvalidTransition("A successful job needs at least one variant.")
        return replace(
            self,
            status=JobStatus.SUCCEEDED,
            progress=100,
            stage=JobStage.DONE,
            variants=variants,
            error=None,
            updated_at=now,
            source=replace(
                self.source,
                width=width if width is not None else self.source.width,
                height=height if height is not None else self.source.height,
            ),
        )

    def fail(self, *, error: JobError, now: datetime) -> Job:
        if self.status not in {JobStatus.PROCESSING, JobStatus.PENDING_UPLOAD}:
            raise InvalidTransition(f"Cannot fail a job in state {self.status}.")
        return replace(
            self,
            status=JobStatus.FAILED,
            stage=None,
            error=error,
            updated_at=now,
        )

    def expire(self, *, now: datetime) -> Job:
        if self.status is JobStatus.SUCCEEDED:
            raise InvalidTransition("A successful job cannot be expired before the TTL.")
        return replace(
            self,
            status=JobStatus.EXPIRED,
            updated_at=now,
        )

    def download_variant(self, variant_id: VariantId, *, now: datetime) -> JobVariant:
        self.assert_readable(now)
        if self.status is not JobStatus.SUCCEEDED:
            raise JobNotReady("The job is still being processed.")
        for variant in self.variants:
            if variant.id is variant_id:
                return variant
        raise VariantUnavailable("That variant is not available for this job.")
