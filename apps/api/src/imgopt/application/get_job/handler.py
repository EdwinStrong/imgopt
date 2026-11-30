from __future__ import annotations

from imgopt.application.get_job.query import GetJobQuery
from imgopt.application.ports import Clock
from imgopt.domain.errors import JobNotFound
from imgopt.domain.job import Job
from imgopt.domain.job_repository import JobRepository


class GetJobHandler:
    def __init__(self, *, jobs: JobRepository, clock: Clock) -> None:
        self._jobs = jobs
        self._clock = clock

    def handle(self, query: GetJobQuery) -> Job:
        job = self._jobs.get(query.job_id)
        if job is None:
            raise JobNotFound("This job has expired or does not exist.")
        job.assert_readable(self._clock.now())
        return job
