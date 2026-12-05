from __future__ import annotations

from imgopt.adapters.inbound.http.schemas import (
    ConfigResponse,
    CreateUploadResponse,
    DownloadResponse,
    JobErrorSchema,
    JobSchema,
    LimitsSchema,
    OcrArtifactSchema,
    OcrConfigResponse,
    OcrCreateUploadResponse,
    OcrJobSchema,
    OcrLimitsSchema,
    OcrSourceSchema,
    OcrTextResponse,
    SourceSchema,
    ToolOptionSchema,
    UploadTicketSchema,
    VariantOptionSchema,
    VariantSchema,
)
from imgopt.application.create_ocr_upload.handler import CreateOcrUploadResult
from imgopt.application.create_upload.handler import CreateUploadResult
from imgopt.application.get_ocr_text.query import OcrText
from imgopt.application.request_download.query import DownloadTicket
from imgopt.application.request_ocr_download.query import OcrDownloadTicket
from imgopt.config import Settings
from imgopt.domain.job import Job
from imgopt.domain.ocr import OcrContentType, OcrJob
from imgopt.domain.values import INPUT_CONTENT_TYPES, VARIANT_SPECS


def _savings_pct(source_bytes: int, variant_bytes: int) -> float:
    if source_bytes <= 0:
        return 0.0
    value = (1 - (variant_bytes / source_bytes)) * 100
    return round(max(min(value, 100.0), 0.0), 1)


def to_job_schema(job: Job) -> JobSchema:
    return JobSchema(
        id=str(job.id),
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        source=SourceSchema(
            filename=job.source.filename,
            content_type=job.source.content_type,
            bytes=job.source.bytes,
            width=job.source.width,
            height=job.source.height,
        ),
        variants=[
            VariantSchema(
                id=variant.id,
                format=variant.format,
                label=variant.label,
                bytes=variant.bytes,
                width=variant.width,
                height=variant.height,
                savings_pct=_savings_pct(job.source.bytes, variant.bytes),
            )
            for variant in job.variants
        ],
        error=(
            JobErrorSchema(code=job.error.code, message=job.error.message) if job.error else None
        ),
        created_at=job.created_at,
        expires_at=job.expires_at,
    )


def to_create_upload_response(
    result: CreateUploadResult, *, access_token: str
) -> CreateUploadResponse:
    return CreateUploadResponse(
        job_id=str(result.job.id),
        access_token=access_token,
        status=result.job.status,
        expires_at=result.job.expires_at,
        upload=UploadTicketSchema(
            url=result.upload.url,
            fields=result.upload.fields,
            expires_at=result.upload.expires_at,
        ),
    )


def to_download_response(ticket: DownloadTicket) -> DownloadResponse:
    return DownloadResponse(
        url=ticket.url,
        filename=ticket.filename,
        expires_at=ticket.expires_at,
    )


def to_config_response(settings: Settings) -> ConfigResponse:
    return ConfigResponse(
        limits=LimitsSchema(
            max_upload_bytes=settings.max_upload_bytes,
            max_pixels=settings.max_pixels,
            max_side=settings.max_side,
            accepted_content_types=list(INPUT_CONTENT_TYPES),
        ),
        variants=[
            VariantOptionSchema(
                id=spec.id,
                label=spec.label,
                format_hint=spec.format_hint,
            )
            for spec in VARIANT_SPECS
        ],
        tools=[ToolOptionSchema(id="optimize", label="Optimize")],
        max_files=1,
        retention_hours=settings.job_ttl_hours,
    )


def to_ocr_job_schema(job: OcrJob) -> OcrJobSchema:
    return OcrJobSchema(
        id=str(job.id),
        status=job.status,
        progress=job.progress,
        stage=job.stage,
        source=OcrSourceSchema(
            filename=job.source.filename,
            content_type=job.source.content_type,
            bytes=job.source.bytes,
        ),
        artifacts=[
            OcrArtifactSchema(
                id=artifact.id,
                format=artifact.format,
                bytes=artifact.bytes,
                pages=artifact.pages,
                text_pages=artifact.text_pages,
                ocr_pages=artifact.ocr_pages,
                confidence=artifact.confidence,
            )
            for artifact in job.artifacts
        ],
        error=(
            JobErrorSchema(code=job.error.code, message=job.error.message) if job.error else None
        ),
        created_at=job.created_at,
        expires_at=job.expires_at,
    )


def to_create_ocr_upload_response(
    result: CreateOcrUploadResult, *, access_token: str
) -> OcrCreateUploadResponse:
    return OcrCreateUploadResponse(
        job_id=str(result.job.id),
        access_token=access_token,
        status=result.job.status,
        expires_at=result.job.expires_at,
        upload=UploadTicketSchema(
            url=result.upload.url,
            fields=result.upload.fields,
            expires_at=result.upload.expires_at,
        ),
    )


def to_ocr_download_response(ticket: OcrDownloadTicket) -> DownloadResponse:
    return DownloadResponse(
        url=ticket.url,
        filename=ticket.filename,
        expires_at=ticket.expires_at,
    )


def to_ocr_text_response(text: OcrText) -> OcrTextResponse:
    return OcrTextResponse(text=text.text)


def to_ocr_config_response(settings: Settings) -> OcrConfigResponse:
    return OcrConfigResponse(
        limits=OcrLimitsSchema(
            max_upload_bytes=settings.max_upload_bytes,
            max_pages=settings.ocr_max_pages,
            dpi=settings.ocr_dpi,
            accepted_content_types=list(OcrContentType),
        ),
        model_size=settings.ocr_model_size,
        retention_hours=settings.job_ttl_hours,
    )
