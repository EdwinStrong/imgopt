from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum

from imgopt.domain.errors import (
    ArtifactUnavailable,
    InvalidTransition,
    InvalidUpload,
    JobNotFound,
    JobNotReady,
    UnsupportedContentType,
    UploadTooLarge,
)
from imgopt.domain.job import JobError
from imgopt.domain.values import JobId, normalize_filename


class OcrContentType(StrEnum):
    """Input types accepted by the local OCR pipeline."""

    PDF = "application/pdf"
    PNG = "image/png"
    JPEG = "image/jpeg"

    @property
    def extension(self) -> str:
        return {
            OcrContentType.PDF: "pdf",
            OcrContentType.PNG: "png",
            OcrContentType.JPEG: "jpg",
        }[self]

    @classmethod
    def parse(cls, raw: str) -> OcrContentType:
        value = (raw or "").strip().lower()
        if value == "image/jpg":
            value = OcrContentType.JPEG.value
        try:
            return cls(value)
        except ValueError as exc:
            raise UnsupportedContentType("Only PDF, PNG and JPEG files are accepted.") from exc


class OcrJobStatus(StrEnum):
    PENDING_UPLOAD = "pending_upload"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    EXPIRED = "expired"


class OcrJobStage(StrEnum):
    DOWNLOADING = "downloading"
    VALIDATING = "validating"
    RENDERING = "rendering"
    RECOGNIZING = "recognizing"
    UPLOADING = "uploading"
    FINALIZING = "finalizing"
    DONE = "done"


class OcrArtifactId(StrEnum):
    JSON = "json"
    MARKDOWN = "markdown"

    @property
    def extension(self) -> str:
        return "json" if self is OcrArtifactId.JSON else "md"

    @property
    def media_type(self) -> str:
        return (
            "application/json; charset=utf-8"
            if self is OcrArtifactId.JSON
            else "text/markdown; charset=utf-8"
        )


@dataclass(frozen=True, slots=True)
class OcrSource:
    key: str
    filename: str
    content_type: OcrContentType
    bytes: int


@dataclass(frozen=True, slots=True)
class OcrArtifact:
    id: OcrArtifactId
    format: str
    bytes: int
    pages: int
    text_pages: int
    ocr_pages: int
    confidence: float | None
    s3_key: str


@dataclass(frozen=True, slots=True)
class OcrJob:
    """Immutable OCR job aggregate.

    The API creates and reads jobs; the OCR Lambda owns the conditional writes
    that move a job through processing, success and failure.
    """

    id: JobId
    status: OcrJobStatus
    progress: int
    stage: OcrJobStage | None
    source: OcrSource
    artifacts: tuple[OcrArtifact, ...]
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
        source: OcrSource,
        now: datetime,
        ttl: timedelta,
    ) -> OcrJob:
        return cls(
            id=job_id,
            status=OcrJobStatus.PENDING_UPLOAD,
            progress=0,
            stage=None,
            source=source,
            artifacts=(),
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

    def mark_processing(self, *, now: datetime, attempts: int) -> OcrJob:
        if self.status is not OcrJobStatus.PENDING_UPLOAD:
            raise InvalidTransition(f"Cannot start a job in state {self.status}.")
        return replace(
            self,
            status=OcrJobStatus.PROCESSING,
            progress=5,
            stage=OcrJobStage.DOWNLOADING,
            updated_at=now,
            processing_started_at=now,
            attempts=attempts,
        )

    def with_progress(
        self,
        *,
        stage: OcrJobStage,
        progress: int,
        now: datetime,
    ) -> OcrJob:
        if self.status is not OcrJobStatus.PROCESSING:
            raise InvalidTransition(f"Cannot report progress for state {self.status}.")
        return replace(
            self,
            stage=stage,
            progress=max(self.progress, min(progress, 99)),
            updated_at=now,
        )

    def succeed(self, *, artifacts: tuple[OcrArtifact, ...], now: datetime) -> OcrJob:
        if self.status is not OcrJobStatus.PROCESSING:
            raise InvalidTransition(f"Cannot finish a job in state {self.status}.")
        if not artifacts:
            raise InvalidTransition("A successful OCR job needs at least one artifact.")
        return replace(
            self,
            status=OcrJobStatus.SUCCEEDED,
            progress=100,
            stage=OcrJobStage.DONE,
            artifacts=artifacts,
            error=None,
            updated_at=now,
        )

    def fail(self, *, error: JobError, now: datetime) -> OcrJob:
        if self.status not in {OcrJobStatus.PROCESSING, OcrJobStatus.PENDING_UPLOAD}:
            raise InvalidTransition(f"Cannot fail a job in state {self.status}.")
        return replace(
            self,
            status=OcrJobStatus.FAILED,
            stage=None,
            error=error,
            updated_at=now,
        )

    def expire(self, *, now: datetime) -> OcrJob:
        if self.status is OcrJobStatus.SUCCEEDED:
            raise InvalidTransition("A successful job cannot be expired before the TTL.")
        return replace(self, status=OcrJobStatus.EXPIRED, updated_at=now)

    def download_artifact(self, artifact_id: OcrArtifactId, *, now: datetime) -> OcrArtifact:
        self.assert_readable(now)
        if self.status is not OcrJobStatus.SUCCEEDED:
            raise JobNotReady("The job is still being processed.")
        for artifact in self.artifacts:
            if artifact.id is artifact_id:
                return artifact
        raise ArtifactUnavailable("That artifact is not available for this job.")


@dataclass(frozen=True, slots=True)
class OcrLimits:
    """Upload limits enforced by the API and the OCR worker."""

    max_bytes: int = 25 * 1024 * 1024
    max_pages: int = 20
    dpi: int = 300

    def validate_upload(
        self,
        *,
        filename: str,
        content_type: OcrContentType,
        size: int,
    ) -> str:
        normalized = normalize_filename(filename)
        if size <= 0:
            raise InvalidUpload("The file is empty.")
        if size > self.max_bytes:
            raise UploadTooLarge(
                f"The file exceeds the {self.max_bytes // (1024 * 1024)} MB limit."
            )
        if content_type not in set(OcrContentType):
            raise UnsupportedContentType("Only PDF, PNG and JPEG files are accepted.")
        return normalized


def ocr_upload_key(job_id: JobId) -> str:
    return f"ocr/uploads/{job_id}/original"


def ocr_output_key(job_id: JobId, artifact: OcrArtifactId) -> str:
    name = "document.json" if artifact is OcrArtifactId.JSON else "document.md"
    return f"outputs/ocr/{job_id}/{name}"
