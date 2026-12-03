from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from imgopt.adapters.inbound.http.app import create_app
from imgopt.adapters.inbound.http.origin_auth import OriginAuthMiddleware
from imgopt.bootstrap import build_container
from imgopt.config import Settings

pytestmark = pytest.mark.component

HEADER = "X-Imgopt-Origin-Auth"
SECRET = "test-origin-secret"


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_profile="local",
        local_storage_dir=tmp_path / "storage",
        local_base_url="http://testserver",
        public_base_url="http://testserver",
    )


def _middleware_app(settings: Settings) -> FastAPI:
    app = FastAPI()
    app.add_middleware(OriginAuthMiddleware, secret=SECRET, settings=settings)

    @app.get("/api/v1/ping")
    def ping() -> dict[str, bool]:
        return {"ok": True}

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


def test_missing_origin_header_is_forbidden(tmp_path: Path) -> None:
    with TestClient(_middleware_app(_settings(tmp_path))) as client:
        response = client.get("/api/v1/ping")

    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "origin_forbidden"


def test_wrong_origin_header_is_forbidden(tmp_path: Path) -> None:
    with TestClient(_middleware_app(_settings(tmp_path))) as client:
        response = client.get("/api/v1/ping", headers={HEADER: "wrong"})

    assert response.status_code == 403
    assert response.json()["code"] == "origin_forbidden"


def test_correct_origin_header_is_accepted(tmp_path: Path) -> None:
    with TestClient(_middleware_app(_settings(tmp_path))) as client:
        response = client.get("/api/v1/ping", headers={HEADER: SECRET})

    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_root_healthcheck_does_not_require_origin_header(tmp_path: Path) -> None:
    with TestClient(_middleware_app(_settings(tmp_path))) as client:
        response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_create_app_enforces_origin_header_when_secret_is_configured(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    container = replace(build_container(settings), origin_secret=SECRET)
    monkeypatch.setattr(
        "imgopt.adapters.inbound.http.app.build_container",
        lambda _: container,
    )

    with TestClient(create_app(settings)) as client:
        rejected = client.get("/api/v1/config")
        accepted = client.get("/api/v1/config", headers={HEADER: SECRET})

    assert rejected.status_code == 403
    assert accepted.status_code == 200
