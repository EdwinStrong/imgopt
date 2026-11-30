from __future__ import annotations

from threading import Lock

from imgopt.domain.errors import InvalidTransition
from imgopt.domain.job import Job
from imgopt.domain.values import JobId


class InMemoryJobRepository:
    """Process-local repository used by the `local` profile and unit tests."""

    def __init__(self) -> None:
        self._jobs: dict[JobId, Job] = {}
        self._lock = Lock()

    def add(self, job: Job) -> None:
        with self._lock:
            if job.id in self._jobs:
                raise InvalidTransition("A job with that id already exists.")
            self._jobs[job.id] = job

    def get(self, job_id: JobId) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)

    def replace(self, job: Job) -> None:
        """Test helper: store a job without simulating a conditional write."""

        with self._lock:
            self._jobs[job.id] = job
