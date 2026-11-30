from __future__ import annotations

from imgopt.domain.errors import CaptchaRejected, CaptchaUnavailable


class FakeCaptchaVerifier:
    """Deterministic verifier for local development and tests.

    Any non-empty token passes. Two reserved tokens simulate the failure modes.
    """

    def verify(self, *, token: str, remote_ip: str | None) -> None:
        del remote_ip
        if not token or token == "invalid-token":
            raise CaptchaRejected("Verification failed. Try again.")
        if token == "unavailable-token":
            raise CaptchaUnavailable("Verification is temporarily unavailable.")
