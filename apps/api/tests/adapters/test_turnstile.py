from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from imgopt.adapters.outbound.aws.turnstile import TurnstileVerifier
from imgopt.domain.errors import CaptchaRejected, CaptchaUnavailable

pytestmark = pytest.mark.component

HOSTNAME = "imgopt-dev.edwinpacheco.me"
ACTION = "imgopt-upload"


class FakeResponse:
    def __init__(self, *, status_code: int = 200, payload: Any = None) -> None:
        self.status_code = status_code
        self._payload = payload

    def json(self) -> Any:
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


def _verifier(*, clock: Callable[[], float] | None = None) -> TurnstileVerifier:
    return TurnstileVerifier(
        secret_provider=lambda: "turnstile-secret",
        expected_hostname=HOSTNAME,
        expected_action=ACTION,
        clock=clock,
    )


def _patch_post(monkeypatch: pytest.MonkeyPatch, response: FakeResponse) -> list[dict[str, str]]:
    calls: list[dict[str, str]] = []

    def fake_post(_url: str, *, data: dict[str, str], timeout: float) -> FakeResponse:
        del timeout
        calls.append(data)
        return response

    monkeypatch.setattr("imgopt.adapters.outbound.aws.turnstile.httpx.post", fake_post)
    return calls


def test_accepts_matching_hostname_and_action(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _patch_post(
        monkeypatch,
        FakeResponse(payload={"success": True, "hostname": HOSTNAME, "action": ACTION}),
    )

    _verifier().verify(token="token", remote_ip="203.0.113.10")

    assert calls == [
        {
            "secret": "turnstile-secret",
            "response": "token",
            "remoteip": "203.0.113.10",
        }
    ]


def test_rejects_unsuccessful_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_post(monkeypatch, FakeResponse(payload={"success": False}))

    with pytest.raises(CaptchaRejected):
        _verifier().verify(token="token", remote_ip="203.0.113.10")


def test_rejects_a_different_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_post(
        monkeypatch,
        FakeResponse(
            payload={
                "success": True,
                "hostname": "attacker.example",
                "action": ACTION,
            }
        ),
    )

    with pytest.raises(CaptchaRejected):
        _verifier().verify(token="token", remote_ip="203.0.113.10")


def test_rejects_a_missing_hostname(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_post(monkeypatch, FakeResponse(payload={"success": True, "action": ACTION}))

    with pytest.raises(CaptchaRejected):
        _verifier().verify(token="token", remote_ip="203.0.113.10")


def test_rejects_a_different_action(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_post(
        monkeypatch,
        FakeResponse(
            payload={
                "success": True,
                "hostname": HOSTNAME,
                "action": "other-action",
            }
        ),
    )

    with pytest.raises(CaptchaRejected):
        _verifier().verify(token="token", remote_ip="203.0.113.10")


def test_rejects_a_missing_action(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_post(monkeypatch, FakeResponse(payload={"success": True, "hostname": HOSTNAME}))

    with pytest.raises(CaptchaRejected):
        _verifier().verify(token="token", remote_ip="203.0.113.10")


def test_rejects_an_oversized_token_without_calling_siteverify(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _patch_post(monkeypatch, FakeResponse(payload={"success": True}))

    with pytest.raises(CaptchaRejected):
        _verifier().verify(token="x" * 2049, remote_ip="203.0.113.10")

    assert calls == []


def test_server_errors_are_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_post(monkeypatch, FakeResponse(status_code=503))

    with pytest.raises(CaptchaUnavailable):
        _verifier().verify(token="token", remote_ip="203.0.113.10")


def test_rejects_a_replayed_token_without_calling_siteverify_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _patch_post(
        monkeypatch,
        FakeResponse(payload={"success": True, "hostname": HOSTNAME, "action": ACTION}),
    )
    verifier = _verifier(clock=lambda: 1000.0)

    verifier.verify(token="single-use", remote_ip="203.0.113.10")

    with pytest.raises(CaptchaRejected):
        verifier.verify(token="single-use", remote_ip="203.0.113.10")

    assert len(calls) == 1


def test_accepts_a_token_again_after_the_replay_window(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = _patch_post(
        monkeypatch,
        FakeResponse(payload={"success": True, "hostname": HOSTNAME, "action": ACTION}),
    )
    now = [1000.0]
    verifier = _verifier(clock=lambda: now[0])

    verifier.verify(token="single-use", remote_ip="203.0.113.10")
    now[0] += 301.0
    verifier.verify(token="single-use", remote_ip="203.0.113.10")

    assert len(calls) == 2


def test_does_not_cache_failed_verifications(monkeypatch: pytest.MonkeyPatch) -> None:
    responses = [
        FakeResponse(payload={"success": False}),
        FakeResponse(payload={"success": True, "hostname": HOSTNAME, "action": ACTION}),
    ]
    calls: list[dict[str, str]] = []

    def fake_post(_url: str, *, data: dict[str, str], timeout: float) -> FakeResponse:
        del timeout
        calls.append(data)
        return responses.pop(0)

    monkeypatch.setattr("imgopt.adapters.outbound.aws.turnstile.httpx.post", fake_post)
    verifier = _verifier(clock=lambda: 1000.0)

    with pytest.raises(CaptchaRejected):
        verifier.verify(token="retry-me", remote_ip="203.0.113.10")

    verifier.verify(token="retry-me", remote_ip="203.0.113.10")

    assert len(calls) == 2
