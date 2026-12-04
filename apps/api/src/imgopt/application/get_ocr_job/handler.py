from __future__ import annotations

from imgopt.application.get_ocr_job.query import GetOcrJobQuery
from imgopt.application.ports import Clock
from imgopt.domain.errors import JobNotFound
from imgopt.domain.ocr import OcrJob
from imgopt.domain.ocr_repository import OcrJobRepository


class GetOcrJobHandler:
    def __init__(self, *, jobs: OcrJobRepository, clock: Clock) -> None:
        self._jobs = jobs
        self._clock = clock

    def handle(self, query: GetOcrJobQuery) -> OcrJob:
        job = self._jobs.get(query.job_id)
        if job is None:
            raise JobNotFound("This job has expired or does not exist.")
        job.assert_readable(self._clock.now())
        return job
