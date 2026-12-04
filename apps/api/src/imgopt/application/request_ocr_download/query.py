from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from imgopt.domain.ocr import OcrArtifact
from imgopt.domain.values import JobId


@dataclass(frozen=True, slots=True)
class RequestOcrDownloadQuery:
    job_id: JobId
    artifact: str


@dataclass(frozen=True, slots=True)
class OcrDownloadTicket:
    url: str
    filename: str
    expires_at: datetime
    artifact: OcrArtifact
