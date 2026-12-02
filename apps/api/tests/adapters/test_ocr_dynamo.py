from __future__ import annotations

from imgopt.adapters.outbound.aws.dynamodb_ocr_jobs import item_to_job, job_to_item
from imgopt.domain.ocr import OcrArtifactId, OcrJobStatus
from tests.helpers import pending_ocr_job, succeeded_ocr_job


def test_pending_item_matches_the_shared_dynamodb_shape() -> None:
    job = pending_ocr_job()
    item = job_to_item(job)
    assert item["PK"] == f"OCR_JOB#{job.id}"
    assert item["SK"] == "META"
    assert item["entity"] == "ocr_job"
    assert item["status"] == "pending_upload"
    assert item["source"]["key"] == f"ocr/uploads/{job.id}/original"
    assert item["source"]["contentType"] == "application/pdf"
    assert isinstance(item["expiresAt"], int)


def test_item_round_trip_preserves_artifacts() -> None:
    job = succeeded_ocr_job()
    restored = item_to_job(job_to_item(job))
    assert restored.id == job.id
    assert restored.status is OcrJobStatus.SUCCEEDED
    assert restored.source == job.source
    assert {artifact.id for artifact in restored.artifacts} == {
        OcrArtifactId.JSON,
        OcrArtifactId.MARKDOWN,
    }
    assert restored.artifacts[0].confidence == 0.993
    assert restored.artifacts[0].pages == 1
