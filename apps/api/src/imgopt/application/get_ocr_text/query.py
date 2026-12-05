from __future__ import annotations

from dataclasses import dataclass

from imgopt.domain.values import JobId


@dataclass(frozen=True, slots=True)
class GetOcrTextQuery:
    job_id: JobId


@dataclass(frozen=True, slots=True)
class OcrText:
    text: str
