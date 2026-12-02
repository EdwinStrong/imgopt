from __future__ import annotations

from typing import Protocol

from imgopt.domain.ocr import OcrJob
from imgopt.domain.values import JobId


class OcrJobRepository(Protocol):
    """Persistence port for OCR jobs.

    The API only creates and reads jobs. The Rust OCR Lambda owns the
    conditional writes that move a job through processing, success and failure.
    """

    def add(self, job: OcrJob) -> None: ...

    def get(self, job_id: JobId) -> OcrJob | None: ...
