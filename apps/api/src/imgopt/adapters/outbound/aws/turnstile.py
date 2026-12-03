from __future__ import annotations

from collections.abc import Callable

import httpx

from imgopt.domain.errors import CaptchaRejected, CaptchaUnavailable

_SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
_MAX_TOKEN_LENGTH = 2048


class TurnstileVerifier:
    def __init__(
        self,
        *,
        secret_provider: Callable[[], str],
        expected_hostname: str,
        expected_action: str,
        siteverify_url: str = _SITEVERIFY_URL,
        timeout_seconds: float = 3.0,
    ) -> None:
        if not expected_hostname:
            raise ValueError("Turnstile expected hostname is required.")
        if not expected_action:
            raise ValueError("Turnstile expected action is required.")
        self._secret_provider = secret_provider
        self._expected_hostname = expected_hostname
        self._expected_action = expected_action
        self._siteverify_url = siteverify_url
        self._timeout = timeout_seconds

    def verify(self, *, token: str, remote_ip: str | None) -> None:
        if not token or len(token) > _MAX_TOKEN_LENGTH:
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

        if not isinstance(result, dict) or result.get("success") is not True:
            raise CaptchaRejected("Verification failed. Try again.")
        if result.get("hostname") != self._expected_hostname:
            raise CaptchaRejected("Verification failed. Try again.")
        if result.get("action") != self._expected_action:
            raise CaptchaRejected("Verification failed. Try again.")
