from __future__ import annotations

from datetime import timedelta

import pytest

from imgopt.domain.errors import (
    InvalidJobId,
    InvalidTransition,
    InvalidUpload,
    JobNotFound,
    JobNotReady,
    UnsupportedContentType,
    UploadTooLarge,
    VariantUnavailable,
)
from imgopt.domain.job import JobError, JobStage, JobStatus
from imgopt.domain.values import (
    ContentType,
    ImageLimits,
    JobId,
    VariantId,
    normalize_filename,
    parse_content_type,
)
from tests.helpers import FIXED_NOW, pending_job, succeeded_job

pytestmark = pytest.mark.unit


def test_create_starts_in_pending_upload() -> None:
    job = pending_job()
    assert job.status is JobStatus.PENDING_UPLOAD
    assert job.progress == 0
    assert job.stage is None
    assert job.expires_at == FIXED_NOW + timedelta(hours=24)


def test_domain_flow_pending_processing_succeeded() -> None:
    job = pending_job()
    job = job.mark_processing(now=FIXED_NOW, attempts=1)
    assert job.status is JobStatus.PROCESSING
    assert job.stage is JobStage.DOWNLOADING
    assert job.attempts == 1

    job = job.with_progress(stage=JobStage.ENCODING, progress=60, now=FIXED_NOW)
    assert job.progress == 60

    succeeded = succeeded_job(job_id=job.id)
    assert succeeded.status is JobStatus.SUCCEEDED
    assert succeeded.progress == 100
    assert succeeded.stage is JobStage.DONE
    assert succeeded.variants[0].id is VariantId.AVIF
    variant = succeeded.download_variant(VariantId.AVIF, now=FIXED_NOW)
    assert variant.bytes == 612_004


def test_duplicate_processing_transition_is_rejected() -> None:
    job = pending_job().mark_processing(now=FIXED_NOW, attempts=1)
    with pytest.raises(InvalidTransition):
        job.mark_processing(now=FIXED_NOW, attempts=2)


def test_cannot_succeed_from_pending_upload() -> None:
    with pytest.raises(InvalidTransition):
        pending_job().succeed(variants=(), now=FIXED_NOW)


def test_fail_is_allowed_while_processing() -> None:
    job = pending_job().mark_processing(now=FIXED_NOW, attempts=1)
    failed = job.fail(
        error=JobError(code="bad_image", message="The file is not an image."),
        now=FIXED_NOW,
    )
    assert failed.status is JobStatus.FAILED
    assert failed.stage is None
    assert failed.error is not None


def test_expired_job_is_not_readable() -> None:
    job = pending_job()
    later = FIXED_NOW + timedelta(hours=25)
    with pytest.raises(JobNotFound):
        job.assert_readable(later)

    succeeded = succeeded_job()
    with pytest.raises(JobNotFound):
        succeeded.download_variant(VariantId.AVIF, now=later)


def test_download_before_success_is_conflict() -> None:
    job = pending_job().mark_processing(now=FIXED_NOW, attempts=1)
    with pytest.raises(JobNotReady):
        job.download_variant(VariantId.AVIF, now=FIXED_NOW)


def test_unknown_variant_is_gone() -> None:
    job = succeeded_job()
    with pytest.raises(VariantUnavailable):
        job.download_variant(VariantId.THUMB, now=FIXED_NOW)


def test_progress_is_monotonic_and_capped() -> None:
    job = pending_job().mark_processing(now=FIXED_NOW, attempts=1)
    high = job.with_progress(stage=JobStage.ENCODING, progress=70, now=FIXED_NOW)
    low = high.with_progress(stage=JobStage.UPLOADING, progress=10, now=FIXED_NOW)
    assert low.progress == 70
    with pytest.raises(InvalidTransition):
        pending_job().with_progress(stage=JobStage.ENCODING, progress=10, now=FIXED_NOW)


def test_filename_is_stripped_of_paths_and_controls() -> None:
    assert normalize_filename("../../etc/passwd.jpg") == "passwd.jpg"
    assert normalize_filename(r"C:\photos\foto final.png") == "foto final.png"
    assert normalize_filename("foo\x00bar\x1f.jpg") == "foobar.jpg"


def test_empty_filename_is_invalid() -> None:
    with pytest.raises(InvalidUpload):
        normalize_filename("..")


def test_long_filename_keeps_extension() -> None:
    name = normalize_filename(("a" * 300) + ".jpeg")
    assert len(name) <= 180
    assert name.endswith(".jpeg")


def test_content_type_parsing() -> None:
    assert parse_content_type("IMAGE/PNG") is ContentType.PNG
    with pytest.raises(UnsupportedContentType):
        parse_content_type("image/gif")


def test_upload_limits() -> None:
    limits = ImageLimits(max_bytes=100, max_pixels=1_000_000, max_side=2_000)
    assert (
        limits.validate_upload(filename="a.jpg", content_type=ContentType.JPEG, size=100) == "a.jpg"
    )
    with pytest.raises(UploadTooLarge):
        limits.validate_upload(filename="a.jpg", content_type=ContentType.JPEG, size=101)
    with pytest.raises(InvalidUpload):
        limits.validate_upload(filename="a.jpg", content_type=ContentType.JPEG, size=0)
    with pytest.raises(InvalidUpload):
        limits.validate_dimensions(width=3000, height=100)
    with pytest.raises(InvalidUpload):
        limits.validate_dimensions(width=2000, height=2000)


def test_job_id_parse_rejects_garbage() -> None:
    with pytest.raises(InvalidJobId):
        JobId.parse("not-a-uuid")
