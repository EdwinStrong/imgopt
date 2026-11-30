from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from imgopt.domain.values import ContentType, JobId


@dataclass(frozen=True, slots=True)
class UploadTicket:
    url: str
    fields: dict[str, str] = field(default_factory=dict)
    expires_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after: int


class ObjectStorage(Protocol):
    def create_upload_ticket(
        self,
        *,
        job_id: JobId,
        content_type: ContentType,
        size: int,
        expires_in: int,
    ) -> UploadTicket: ...


class UrlSigner(Protocol):
    def sign(self, *, key: str, filename: str, expires_at: datetime) -> str: ...


class CaptchaVerifier(Protocol):
    """Raises CaptchaRejected or CaptchaUnavailable. Never returns a token."""

    def verify(self, *, token: str, remote_ip: str | None) -> None: ...


class RateLimiter(Protocol):
    def hit(self, *, subject: str, limit: int, window_seconds: int) -> RateLimitDecision: ...


class Clock(Protocol):
    def now(self) -> datetime: ...


class IdGenerator(Protocol):
    def new_job_id(self) -> JobId: ...
