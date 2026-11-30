from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        app_profile="local",
        local_storage_dir=tmp_path / "storage",
        local_base_url="http://testserver",
        public_base_url="http://testserver",
        max_upload_bytes=25 * 1024 * 1024,
        rate_limit_per_hour=10,
        openapi_docs=True,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client
