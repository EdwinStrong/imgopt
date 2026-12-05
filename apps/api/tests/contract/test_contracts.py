from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings
from imgopt.domain.job import JobStage, JobStatus
from imgopt.domain.ocr import OcrArtifactId, OcrContentType, OcrJobStage, OcrJobStatus
from imgopt.domain.values import ContentType, Tool, VariantId

pytestmark = pytest.mark.contract

ROOT = Path(__file__).resolve().parents[4]
CONTRACTS = ROOT / "packages" / "contracts"


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        app_profile="local",
        public_base_url="https://img.example.com",
        openapi_docs=True,
        cloudfront_domain="img.example.com",
    )


def test_enums_match_python() -> None:
    enums = json.loads((CONTRACTS / "enums.json").read_text(encoding="utf-8"))
    assert enums["jobStatus"] == [status.value for status in JobStatus]
    assert enums["jobStage"] == [stage.value for stage in JobStage]
    assert enums["variantId"] == [variant.value for variant in VariantId]
    assert enums["contentType"] == [content_type.value for content_type in ContentType]
    assert enums["tool"] == [tool.value for tool in Tool]
    assert enums["ocrJobStatus"] == [status.value for status in OcrJobStatus]
    assert enums["ocrJobStage"] == [stage.value for stage in OcrJobStage]
    assert enums["ocrContentType"] == [content_type.value for content_type in OcrContentType]
    assert enums["ocrArtifactId"] == [artifact.value for artifact in OcrArtifactId]


def test_fixtures_match_schema() -> None:
    import jsonschema

    schema = json.loads((CONTRACTS / "job.schema.json").read_text(encoding="utf-8"))
    fixture_dir = CONTRACTS / "fixtures"
    fixtures = sorted(fixture_dir.glob("*.json"))
    assert fixtures
    for fixture in fixtures:
        jsonschema.validate(
            json.loads(fixture.read_text(encoding="utf-8")),
            schema,
        )


def test_openapi_is_committed_and_current() -> None:
    committed = json.loads((CONTRACTS / "openapi.json").read_text(encoding="utf-8"))
    generated = create_app(_settings()).openapi()
    assert generated == committed


def test_openapi_documents_the_same_origin_contract() -> None:
    schema = json.loads((CONTRACTS / "openapi.json").read_text(encoding="utf-8"))
    assert set(schema["paths"]) == {
        "/api/v1/uploads",
        "/api/v1/jobs/{job_id}",
        "/api/v1/jobs/{job_id}/download/{variant}",
        "/api/v1/config",
        "/api/v1/ocr/uploads",
        "/api/v1/ocr/jobs/{job_id}",
        "/api/v1/ocr/jobs/{job_id}/download/{artifact}",
        "/api/v1/ocr/jobs/{job_id}/text",
        "/api/v1/ocr/config",
    }
    parameters = schema["paths"]["/api/v1/uploads"]["post"]["parameters"]
    names = {parameter["name"] for parameter in parameters}
    assert {"CF-Turnstile-Response", "x-amz-content-sha256"} <= names
    job_get = schema["paths"]["/api/v1/jobs/{job_id}"]["get"]
    assert "403" in job_get["responses"]
    assert "404" not in job_get["responses"]
    job_parameters = {parameter["name"] for parameter in job_get["parameters"]}
    assert "X-Imgopt-Job-Token" in job_parameters


def test_fixture_timestamps_are_utc() -> None:
    fixture = json.loads(
        (CONTRACTS / "fixtures" / "job-succeeded.json").read_text(encoding="utf-8")
    )
    created = datetime.fromisoformat(fixture["createdAt"].replace("Z", "+00:00"))
    assert created.tzinfo == UTC
