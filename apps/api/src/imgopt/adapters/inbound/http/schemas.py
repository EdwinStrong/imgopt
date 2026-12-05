from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

from imgopt.domain.job import JobStage, JobStatus
from imgopt.domain.ocr import (
    OcrArtifactId,
    OcrContentType,
    OcrJobStage,
    OcrJobStatus,
)
from imgopt.domain.values import ContentType, VariantId


class APIModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


class UploadRequest(APIModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(examples=["image/jpeg"])
    bytes: int = Field(gt=0)
    tool: str = Field(default="optimize", examples=["optimize"])


class UploadTicketSchema(APIModel):
    url: str
    fields: dict[str, str] = Field(default_factory=dict)
    expires_at: datetime | None = None


class CreateUploadResponse(APIModel):
    job_id: str
    access_token: str
    status: JobStatus
    expires_at: datetime
    upload: UploadTicketSchema


class SourceSchema(APIModel):
    filename: str
    content_type: ContentType
    bytes: int
    width: int | None = None
    height: int | None = None


class VariantSchema(APIModel):
    id: VariantId
    format: str
    label: str
    bytes: int
    width: int
    height: int
    savings_pct: float


class JobErrorSchema(APIModel):
    code: str
    message: str


class JobSchema(APIModel):
    id: str
    status: JobStatus
    progress: int = Field(ge=0, le=100)
    stage: JobStage | None = None
    source: SourceSchema
    variants: list[VariantSchema]
    error: JobErrorSchema | None = None
    created_at: datetime
    expires_at: datetime


class DownloadResponse(APIModel):
    url: str
    filename: str
    expires_at: datetime


class LimitsSchema(APIModel):
    max_upload_bytes: int
    max_pixels: int
    max_side: int
    accepted_content_types: list[ContentType]


class VariantOptionSchema(APIModel):
    id: VariantId
    label: str
    format_hint: str


class ToolOptionSchema(APIModel):
    id: str
    label: str


class ConfigResponse(APIModel):
    limits: LimitsSchema
    variants: list[VariantOptionSchema]
    tools: list[ToolOptionSchema]
    max_files: int
    retention_hours: int


class ProblemResponse(APIModel):
    type: str
    title: str
    status: int
    detail: str
    code: str
    retry_after: int | None = None


class OcrUploadRequest(APIModel):
    filename: str = Field(min_length=1, max_length=255)
    content_type: str = Field(examples=["application/pdf"])
    bytes: int = Field(gt=0)


class OcrSourceSchema(APIModel):
    filename: str
    content_type: OcrContentType
    bytes: int


class OcrArtifactSchema(APIModel):
    id: OcrArtifactId
    format: str
    bytes: int
    pages: int
    text_pages: int
    ocr_pages: int
    confidence: float | None = None


class OcrJobSchema(APIModel):
    id: str
    status: OcrJobStatus
    progress: int = Field(ge=0, le=100)
    stage: OcrJobStage | None = None
    source: OcrSourceSchema
    artifacts: list[OcrArtifactSchema]
    error: JobErrorSchema | None = None
    created_at: datetime
    expires_at: datetime


class OcrTextResponse(APIModel):
    text: str


class OcrCreateUploadResponse(APIModel):
    job_id: str
    access_token: str
    status: OcrJobStatus
    expires_at: datetime
    upload: UploadTicketSchema


class OcrLimitsSchema(APIModel):
    max_upload_bytes: int
    max_pages: int
    dpi: int
    accepted_content_types: list[OcrContentType]


class OcrConfigResponse(APIModel):
    limits: OcrLimitsSchema
    model_size: str
    retention_hours: int
