from __future__ import annotations

from dataclasses import dataclass

from imgopt.domain.values import JobId


@dataclass(frozen=True, slots=True)
class GetJobQuery:
    job_id: JobId
