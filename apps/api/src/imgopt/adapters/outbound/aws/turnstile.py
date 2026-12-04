from __future__ import annotations

import hashlib
import threading
import time
from collections.abc import Callable

import httpx

from imgopt.domain.errors import CaptchaRejected, CaptchaUnavailable

_SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
_MAX_TOKEN_LENGTH = 2048
_REPLAY_WINDOW_SECONDS = 300.0
_MAX_REPLAY_ENTRIES = 4096


class TurnstileVerifier:
    """Verify Turnstile tokens and reject replays seen by this process.

    Cloudflare tokens are single use, but concurrent requests can reach two
    Lambda instances before either has consumed the token. This in-process
    cache is defense in depth for the common warm-instance case; it is not a
    replacement for a cross-instance store.
    """

    def __init__(
        self,
        *,
        secret_provider: Callable[[], str],
        expected_hostname: str,
        expected_action: str,
        siteverify_url: str = _SITEVERIFY_URL,
        timeout_seconds: float = 3.0,
        clock: Callable[[], float] | None = None,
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
        self._clock = clock or time.monotonic
        self._seen_tokens: dict[bytes, float] = {}
        self._seen_tokens_lock = threading.Lock()

    def verify(self, *, token: str, remote_ip: str | None) -> None:
        """Verify a token for the expected hostname, action, and remote IP."""
        if not token or len(token) > _MAX_TOKEN_LENGTH:
            raise CaptchaRejected("Verification failed. Try again.")

        fingerprint = hashlib.sha256(token.encode("utf-8")).digest()
        if not self._reserve(fingerprint):
            raise CaptchaRejected("Verification failed. Try again.")

        try:
            self._verify_with_siteverify(token=token, remote_ip=remote_ip)
        except Exception:
            # A failed verification did not consume the token, so a legitimate
            # retry must be allowed.
            self._forget(fingerprint)
            raise

    def _verify_with_siteverify(self, *, token: str, remote_ip: str | None) -> None:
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

    def _reserve(self, fingerprint: bytes) -> bool:
        now = self._clock()
        with self._seen_tokens_lock:
            self._prune_locked(now)
            if fingerprint in self._seen_tokens:
                return False
            self._seen_tokens[fingerprint] = now + _REPLAY_WINDOW_SECONDS
            return True

    def _forget(self, fingerprint: bytes) -> None:
        with self._seen_tokens_lock:
            self._seen_tokens.pop(fingerprint, None)

    def _prune_locked(self, now: float) -> None:
        expired = [token for token, expires_at in self._seen_tokens.items() if expires_at <= now]
        for token in expired:
            del self._seen_tokens[token]

        if len(self._seen_tokens) < _MAX_REPLAY_ENTRIES:
            return

        oldest = min(self._seen_tokens, key=self._seen_tokens.__getitem__)
        del self._seen_tokens[oldest]
