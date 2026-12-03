from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from imgopt.adapters.inbound.http.app import create_app
from imgopt.adapters.inbound.http.router import client_ip
from imgopt.bootstrap import build_container
from imgopt.config import Settings
from imgopt.domain.errors import InvalidClientIp

pytestmark = pytest.mark.component


def _settings(profile: str, tmp_path: Path | None = None) -> Settings:
    return Settings(
        _env_file=None,
        app_profile=profile,  # type: ignore[arg-type]
        local_storage_dir=(tmp_path or Path(".local/storage")) / "storage",
        local_base_url="http://testserver",
        public_base_url="http://testserver",
    )


def _request(
    *,
    headers: dict[str, str] | None = None,
    client: tuple[str, int] = ("198.51.100.10", 1234),
) -> Request:
    raw_headers = [
        (name.lower().encode("latin-1"), value.encode("latin-1"))
        for name, value in (headers or {}).items()
    ]
    return Request(
        {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "https",
            "path": "/api/v1/uploads",
            "raw_path": b"/api/v1/uploads",
            "query_string": b"",
            "headers": raw_headers,
            "client": client,
            "server": ("testserver", 443),
        }
    )


def test_aws_uses_cf_connecting_ip() -> None:
    request = _request(headers={"CF-Connecting-IP": "203.0.113.77"})

    assert client_ip(request, _settings("aws")) == "203.0.113.77"


def test_aws_normalizes_ipv6() -> None:
    request = _request(headers={"CF-Connecting-IP": "2001:0db8::1"})

    assert client_ip(request, _settings("aws")) == "2001:db8::1"


def test_aws_missing_cf_connecting_ip_fails_closed() -> None:
    request = _request(headers={"X-Forwarded-For": "203.0.113.77"})

    with pytest.raises(InvalidClientIp):
        client_ip(request, _settings("aws"))


def test_aws_ignores_forwarded_for_and_viewer_address() -> None:
    request = _request(
        headers={
            "X-Forwarded-For": "203.0.113.77",
            "CloudFront-Viewer-Address": "198.51.100.20:443",
        }
    )

    with pytest.raises(InvalidClientIp):
        client_ip(request, _settings("aws"))


def test_aws_invalid_cf_connecting_ip_fails_closed() -> None:
    request = _request(headers={"CF-Connecting-IP": "not-an-ip"})

    with pytest.raises(InvalidClientIp):
        client_ip(request, _settings("aws"))


def test_local_profile_uses_the_socket_address() -> None:
    request = _request(headers={"CF-Connecting-IP": "203.0.113.77"})

    assert client_ip(request, _settings("local")) == "198.51.100.10"


def test_upload_without_trusted_ip_returns_400(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    local = _settings("local", tmp_path)
    aws = _settings("aws", tmp_path)
    container = replace(build_container(local), settings=aws)
    monkeypatch.setattr(
        "imgopt.adapters.inbound.http.app.build_container",
        lambda _: container,
    )

    with TestClient(create_app(aws)) as client:
        response = client.post(
            "/api/v1/uploads",
            json={
                "filename": "foto.jpg",
                "contentType": "image/jpeg",
                "bytes": 4_821_337,
                "tool": "optimize",
            },
            headers={"CF-Turnstile-Response": "test-token"},
        )

    assert response.status_code == 400
    assert response.json()["code"] == "invalid_client_ip"


def test_upload_uses_trusted_ip(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    local = _settings("local", tmp_path)
    aws = _settings("aws", tmp_path)
    container = replace(build_container(local), settings=aws)
    monkeypatch.setattr(
        "imgopt.adapters.inbound.http.app.build_container",
        lambda _: container,
    )

    with TestClient(create_app(aws)) as client:
        response = client.post(
            "/api/v1/uploads",
            json={
                "filename": "foto.jpg",
                "contentType": "image/jpeg",
                "bytes": 4_821_337,
                "tool": "optimize",
            },
            headers={
                "CF-Turnstile-Response": "test-token",
                "CF-Connecting-IP": "203.0.113.77",
            },
        )

    assert response.status_code == 201
