from __future__ import annotations

from typing import Protocol

from imgopt.domain.job import Job
from imgopt.domain.values import JobId


class JobRepository(Protocol):
    """Persistence port for the job aggregate.

    The API only creates and reads jobs. The Rust worker owns the conditional
    writes that move a job through processing, success and failure.
    """

    def add(self, job: Job) -> None: ...

    def get(self, job_id: JobId) -> Job | None: ...
