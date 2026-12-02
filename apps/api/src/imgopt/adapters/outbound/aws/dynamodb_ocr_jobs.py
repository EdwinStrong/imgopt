from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3

from imgopt.domain.job import JobError
from imgopt.domain.ocr import (
    OcrArtifact,
    OcrArtifactId,
    OcrContentType,
    OcrJob,
    OcrJobStage,
    OcrJobStatus,
    OcrSource,
)
from imgopt.domain.values import JobId

_META_SK = "META"
_JOB_PREFIX = "OCR_JOB#"


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _integer(value: Any) -> int:
    if isinstance(value, Decimal):
        return int(value)
    return int(value)


def _float(value: Any) -> float | None:
    if value is None:
        return None
    parsed = float(value)
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def job_to_item(job: OcrJob) -> dict[str, Any]:
    item: dict[str, Any] = {
        "PK": f"{_JOB_PREFIX}{job.id}",
        "SK": _META_SK,
        "entity": "ocr_job",
        "status": job.status.value,
        "progress": job.progress,
        "source": {
            "key": job.source.key,
            "filename": job.source.filename,
            "contentType": job.source.content_type.value,
            "bytes": job.source.bytes,
        },
        "createdAt": _iso(job.created_at),
        "updatedAt": _iso(job.updated_at),
        "expiresAt": int(job.expires_at.timestamp()),
        "attempts": job.attempts,
    }
    if job.stage is not None:
        item["stage"] = job.stage.value
    if job.error is not None:
        item["error"] = {"code": job.error.code, "message": job.error.message}
    if job.processing_started_at is not None:
        item["processingStartedAt"] = _iso(job.processing_started_at)
    if job.artifacts:
        by_id = {artifact.id: artifact for artifact in job.artifacts}
        json_artifact = by_id.get(OcrArtifactId.JSON)
        markdown_artifact = by_id.get(OcrArtifactId.MARKDOWN)
        if json_artifact is not None and markdown_artifact is not None:
            output: dict[str, Any] = {
                "jsonKey": json_artifact.s3_key,
                "markdownKey": markdown_artifact.s3_key,
                "jsonBytes": json_artifact.bytes,
                "markdownBytes": markdown_artifact.bytes,
                "pages": json_artifact.pages,
                "textPages": json_artifact.text_pages,
                "ocrPages": json_artifact.ocr_pages,
                "durationMs": 0,
            }
            if json_artifact.confidence is not None:
                output["confidence"] = json_artifact.confidence
            item["output"] = output
    return item


def item_to_job(item: dict[str, Any]) -> OcrJob:
    source = item["source"]
    error = item.get("error")
    processing_started_at = item.get("processingStartedAt")

    artifacts: tuple[OcrArtifact, ...] = ()
    output = item.get("output")
    if output:
        pages = _integer(output.get("pages", 0))
        text_pages = _integer(output.get("textPages", 0))
        ocr_pages = _integer(output.get("ocrPages", 0))
        confidence = _float(output.get("confidence"))
        artifacts = (
            OcrArtifact(
                id=OcrArtifactId.JSON,
                format="json",
                bytes=_integer(output.get("jsonBytes", 0)),
                pages=pages,
                text_pages=text_pages,
                ocr_pages=ocr_pages,
                confidence=confidence,
                s3_key=output["jsonKey"],
            ),
            OcrArtifact(
                id=OcrArtifactId.MARKDOWN,
                format="md",
                bytes=_integer(output.get("markdownBytes", 0)),
                pages=pages,
                text_pages=text_pages,
                ocr_pages=ocr_pages,
                confidence=confidence,
                s3_key=output["markdownKey"],
            ),
        )

    return OcrJob(
        id=JobId.parse(item["PK"].removeprefix(_JOB_PREFIX)),
        status=OcrJobStatus(item["status"]),
        progress=_integer(item["progress"]),
        stage=OcrJobStage(item["stage"]) if item.get("stage") else None,
        source=OcrSource(
            key=source["key"],
            filename=source["filename"],
            content_type=OcrContentType(source["contentType"]),
            bytes=_integer(source["bytes"]),
        ),
        artifacts=artifacts,
        error=JobError(code=error["code"], message=error["message"]) if error else None,
        created_at=_parse_iso(item["createdAt"]),
        updated_at=_parse_iso(item["updatedAt"]),
        expires_at=datetime.fromtimestamp(_integer(item["expiresAt"]), UTC),
        attempts=_integer(item.get("attempts", 0)),
        processing_started_at=(
            _parse_iso(processing_started_at) if processing_started_at else None
        ),
    )


class DynamoOcrJobRepository:
    def __init__(
        self,
        *,
        table_name: str,
        region: str,
        endpoint_url: str | None = None,
    ) -> None:
        self._table = boto3.resource(
            "dynamodb",
            region_name=region,
            endpoint_url=endpoint_url,
        ).Table(table_name)

    def add(self, job: OcrJob) -> None:
        self._table.put_item(
            Item=job_to_item(job),
            ConditionExpression="attribute_not_exists(PK)",
        )

    def get(self, job_id: JobId) -> OcrJob | None:
        response = self._table.get_item(
            Key={"PK": f"{_JOB_PREFIX}{job_id}", "SK": _META_SK},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return item_to_job(item) if item else None
