from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CreateOcrUploadCommand:
    filename: str
    content_type: str
    size: int
    turnstile_token: str
    remote_ip: str | None
