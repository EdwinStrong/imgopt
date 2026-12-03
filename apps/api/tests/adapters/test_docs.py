from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings

pytestmark = pytest.mark.component


def _settings(tmp_path: Path, *, openapi_docs: bool | None = None) -> Settings:
    values = {
        "app_profile": "local",
        "local_storage_dir": tmp_path / "storage",
        "local_base_url": "http://testserver",
        "public_base_url": "http://testserver",
    }
    if openapi_docs is not None:
        values["openapi_docs"] = openapi_docs
    return Settings(_env_file=None, **values)


def test_docs_are_disabled_by_default(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    assert settings.openapi_docs is False

    with TestClient(create_app(settings)) as client:
        openapi = client.get("/api/v1/openapi.json")
        docs = client.get("/api/v1/docs")

    assert openapi.status_code == 404
    assert docs.status_code == 404


def test_docs_can_be_enabled_locally(tmp_path: Path) -> None:
    settings = _settings(tmp_path, openapi_docs=True)

    with TestClient(create_app(settings)) as client:
        assert client.get("/api/v1/openapi.json").status_code == 200
        assert client.get("/api/v1/docs").status_code == 200
