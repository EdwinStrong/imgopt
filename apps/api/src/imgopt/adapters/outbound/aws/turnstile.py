from __future__ import annotations

from collections.abc import Callable

import httpx

from imgopt.domain.errors import CaptchaRejected, CaptchaUnavailable

_SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


class TurnstileVerifier:
    def __init__(
        self,
        *,
        secret_provider: Callable[[], str],
        siteverify_url: str = _SITEVERIFY_URL,
        timeout_seconds: float = 3.0,
    ) -> None:
        self._secret_provider = secret_provider
        self._siteverify_url = siteverify_url
        self._timeout = timeout_seconds

    def verify(self, *, token: str, remote_ip: str | None) -> None:
        if not token:
            raise CaptchaRejected("Verification failed. Try again.")

        payload = {"secret": self._secret_provider(), "response": token}
        if remote_ip:
            payload["remoteip"] = remote_ip

        try:
            response = httpx.post(
                self._siteverify_url,
                data=payload,
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise CaptchaUnavailable("Verification is temporarily unavailable.") from exc

        if response.status_code >= 500:
            raise CaptchaUnavailable("Verification is temporarily unavailable.")
        if response.status_code >= 400:
            raise CaptchaRejected("Verification failed. Try again.")

        try:
            result = response.json()
        except ValueError as exc:
            raise CaptchaUnavailable("Verification is temporarily unavailable.") from exc

        if not result.get("success"):
            raise CaptchaRejected("Verification failed. Try again.")
