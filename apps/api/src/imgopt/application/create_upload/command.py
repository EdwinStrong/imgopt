from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CreateUploadCommand:
    filename: str
    content_type: str
    size: int
    tool: str
    turnstile_token: str
    remote_ip: str | None
