from __future__ import annotations

from imgopt.domain.ocr import OcrJob
from imgopt.domain.values import JobId


class InMemoryOcrJobRepository:
    def __init__(self) -> None:
        self._jobs: dict[JobId, OcrJob] = {}

    def add(self, job: OcrJob) -> None:
        self._jobs[job.id] = job

    def get(self, job_id: JobId) -> OcrJob | None:
        return self._jobs.get(job_id)

    def replace(self, job: OcrJob) -> None:
        self._jobs[job.id] = job
