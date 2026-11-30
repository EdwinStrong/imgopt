from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from imgopt.domain.job import JobVariant
from imgopt.domain.values import JobId


@dataclass(frozen=True, slots=True)
class RequestDownloadQuery:
    job_id: JobId
    variant: str


@dataclass(frozen=True, slots=True)
class DownloadTicket:
    url: str
    filename: str
    expires_at: datetime
    variant: JobVariant
