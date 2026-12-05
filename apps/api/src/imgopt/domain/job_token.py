from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime

from imgopt.domain.errors import InvalidJobToken
from imgopt.domain.values import JobId

_VERSION = "v1"
_REJECTED = "A valid job token is required."


class JobTokenCodec:
    """Issues and verifies job-scoped HMAC tokens."""

    def __init__(self, secret: bytes) -> None:
        self._secret = secret

    def issue(self, *, job_id: JobId, expires_at: datetime) -> str:
        payload = f"{_VERSION}.{job_id}.{int(expires_at.timestamp())}"
        return f"{payload}.{self._mac(payload)}"

    def verify(self, *, token: str, job_id: JobId, now: datetime) -> None:
        try:
            version, raw_job_id, raw_expires, mac = token.split(".")
        except (AttributeError, ValueError):
            raise InvalidJobToken(_REJECTED) from None

        if version != _VERSION:
            raise InvalidJobToken(_REJECTED)
        if not mac.isascii():
            raise InvalidJobToken(_REJECTED)
        if not secrets.compare_digest(mac, self._mac(f"{version}.{raw_job_id}.{raw_expires}")):
            raise InvalidJobToken(_REJECTED)
        if raw_job_id != str(job_id):
            raise InvalidJobToken(_REJECTED)

        try:
            expires = int(raw_expires)
        except ValueError:
            raise InvalidJobToken(_REJECTED) from None
        if expires <= int(now.timestamp()):
            raise InvalidJobToken(_REJECTED)

    def _mac(self, payload: str) -> str:
        digest = hmac.new(self._secret, payload.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
