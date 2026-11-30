from __future__ import annotations

from datetime import UTC, datetime

from imgopt.domain.values import JobId


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidGenerator:
    def new_job_id(self) -> JobId:
        return JobId.new()
