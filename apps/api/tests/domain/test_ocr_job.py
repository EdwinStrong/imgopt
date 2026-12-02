from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from imgopt.domain.errors import JobNotFound, JobNotReady, UnsupportedContentType, UploadTooLarge
from imgopt.domain.ocr import (
    OcrArtifactId,
    OcrContentType,
    OcrJobStatus,
    OcrLimits,
    ocr_output_key,
    ocr_upload_key,
)
from imgopt.domain.values import JobId
from tests.helpers import FIXED_NOW, pending_ocr_job, succeeded_ocr_job


def test_create_uses_ocr_prefix_and_pending_state() -> None:
    job = pending_ocr_job()
    assert job.status is OcrJobStatus.PENDING_UPLOAD
    assert job.source.key == ocr_upload_key(job.id)
    assert job.source.key.startswith("ocr/uploads/")
    assert job.artifacts == ()
    assert job.expires_at == FIXED_NOW + timedelta(hours=24)


def test_success_requires_artifacts_and_exposes_downloads() -> None:
    job = succeeded_ocr_job()
    assert job.status is OcrJobStatus.SUCCEEDED
    assert job.progress == 100
    assert {artifact.id for artifact in job.artifacts} == {
        OcrArtifactId.JSON,
        OcrArtifactId.MARKDOWN,
    }
    markdown = job.download_artifact(OcrArtifactId.MARKDOWN, now=FIXED_NOW)
    assert markdown.s3_key == ocr_output_key(job.id, OcrArtifactId.MARKDOWN)
    assert markdown.s3_key.endswith("document.md")


def test_pending_jobs_cannot_be_downloaded() -> None:
    job = pending_ocr_job()
    with pytest.raises(JobNotReady):
        job.download_artifact(OcrArtifactId.JSON, now=FIXED_NOW)


def test_unknown_artifact_is_rejected_by_the_enum() -> None:
    with pytest.raises(ValueError):
        OcrArtifactId("pdf")


def test_expired_jobs_are_not_readable() -> None:
    job = pending_ocr_job()
    expired = replace(job, expires_at=FIXED_NOW - timedelta(seconds=1))
    with pytest.raises(JobNotFound):
        expired.download_artifact(OcrArtifactId.JSON, now=FIXED_NOW)


def test_limits_accept_pdf_png_jpeg_and_reject_others() -> None:
    limits = OcrLimits()
    assert (
        limits.validate_upload(
            filename="../../escaneo.pdf",
            content_type=OcrContentType.PDF,
            size=1024,
        )
        == "escaneo.pdf"
    )
    assert (
        limits.validate_upload(
            filename="foto.jpg",
            content_type=OcrContentType.parse("image/jpg"),
            size=1024,
        )
        == "foto.jpg"
    )
    with pytest.raises(UnsupportedContentType):
        OcrContentType.parse("image/gif")
    with pytest.raises(UploadTooLarge):
        limits.validate_upload(
            filename="grande.pdf",
            content_type=OcrContentType.PDF,
            size=limits.max_bytes + 1,
        )


def test_job_ids_are_opaque_uuids() -> None:
    job_id = JobId.parse("4de1e1b0-6f4c-4d5d-8f34-0f4f2f8d2f5a")
    assert str(job_id).endswith("2f5a")
