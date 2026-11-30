from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3

from imgopt.domain.job import (
    Job,
    JobError,
    JobStage,
    JobStatus,
    JobVariant,
    SourceImage,
)
from imgopt.domain.values import ContentType, JobId, VariantId

_META_SK = "META"


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _integer(value: Any) -> int:
    if isinstance(value, Decimal):
        return int(value)
    return int(value)


def job_to_item(job: Job) -> dict[str, Any]:
    item: dict[str, Any] = {
        "PK": f"JOB#{job.id}",
        "SK": _META_SK,
        "entity": "job",
        "status": job.status.value,
        "progress": job.progress,
        "source": {
            "key": job.source.key,
            "filename": job.source.filename,
            "contentType": job.source.content_type.value,
            "bytes": job.source.bytes,
        },
        "variants": [
            {
                "id": variant.id.value,
                "format": variant.format,
                "label": variant.label,
                "bytes": variant.bytes,
                "width": variant.width,
                "height": variant.height,
                "s3Key": variant.s3_key,
            }
            for variant in job.variants
        ],
        "createdAt": _iso(job.created_at),
        "updatedAt": _iso(job.updated_at),
        "expiresAt": int(job.expires_at.timestamp()),
        "attempts": job.attempts,
    }
    if job.stage is not None:
        item["stage"] = job.stage.value
    if job.source.width is not None:
        item["source"]["width"] = job.source.width
    if job.source.height is not None:
        item["source"]["height"] = job.source.height
    if job.error is not None:
        item["error"] = {"code": job.error.code, "message": job.error.message}
    if job.processing_started_at is not None:
        item["processingStartedAt"] = _iso(job.processing_started_at)
    return item


def item_to_job(item: dict[str, Any]) -> Job:
    source = item["source"]
    variants = tuple(
        JobVariant(
            id=VariantId(variant["id"]),
            format=variant["format"],
            label=variant["label"],
            bytes=_integer(variant["bytes"]),
            width=_integer(variant["width"]),
            height=_integer(variant["height"]),
            s3_key=variant["s3Key"],
        )
        for variant in item.get("variants", [])
    )
    error = item.get("error")
    processing_started_at = item.get("processingStartedAt")
    return Job(
        id=JobId.parse(item["PK"].removeprefix("JOB#")),
        status=JobStatus(item["status"]),
        progress=_integer(item["progress"]),
        stage=JobStage(item["stage"]) if item.get("stage") else None,
        source=SourceImage(
            key=source["key"],
            filename=source["filename"],
            content_type=ContentType(source["contentType"]),
            bytes=_integer(source["bytes"]),
            width=_integer(source["width"]) if source.get("width") is not None else None,
            height=_integer(source["height"]) if source.get("height") is not None else None,
        ),
        variants=variants,
        error=JobError(code=error["code"], message=error["message"]) if error else None,
        created_at=_parse_iso(item["createdAt"]),
        updated_at=_parse_iso(item["updatedAt"]),
        expires_at=datetime.fromtimestamp(_integer(item["expiresAt"]), UTC),
        attempts=_integer(item.get("attempts", 0)),
        processing_started_at=(
            _parse_iso(processing_started_at) if processing_started_at else None
        ),
    )


class DynamoJobRepository:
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

    def add(self, job: Job) -> None:
        self._table.put_item(
            Item=job_to_item(job),
            ConditionExpression="attribute_not_exists(PK)",
        )

    def get(self, job_id: JobId) -> Job | None:
        response = self._table.get_item(
            Key={"PK": f"JOB#{job_id}", "SK": _META_SK},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return item_to_job(item) if item else None
