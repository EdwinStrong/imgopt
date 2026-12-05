from __future__ import annotations

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings
from imgopt.domain.ocr import OcrJob
from tests.helpers import succeeded_ocr_job

pytestmark = pytest.mark.component


def _payload(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "filename": "escaneo.pdf",
        "contentType": "application/pdf",
        "bytes": 1_241_173,
    }
    body.update(overrides)
    return body


def _upload(client: TestClient, **overrides: object):
    return client.post(
        "/api/v1/ocr/uploads",
        json=_payload(**overrides),
        headers={
            "CF-Turnstile-Response": "test-token",
            "x-amz-content-sha256": "a" * 64,
        },
    )


def _job_headers(client: TestClient, job: OcrJob) -> dict[str, str]:
    token = client.app.state.container.job_tokens.issue(
        job_id=job.id,
        expires_at=job.expires_at,
    )
    return {"X-Imgopt-Job-Token": token}


def test_ocr_config(client: TestClient) -> None:
    body = client.get("/api/v1/ocr/config").json()
    assert body["limits"]["maxUploadBytes"] == 25 * 1024 * 1024
    assert body["limits"]["maxPages"] == 20
    assert body["limits"]["dpi"] == 300
    assert body["limits"]["acceptedContentTypes"] == [
        "application/pdf",
        "image/png",
        "image/jpeg",
    ]
    assert body["modelSize"] == "small"


def test_create_ocr_upload_and_read_job(client: TestClient) -> None:
    response = _upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending_upload"
    assert body["upload"]["url"].endswith(f"/api/v1/dev/ocr/uploads/{body['jobId']}")
    assert body["expiresAt"].endswith("Z")

    job = client.get(
        f"/api/v1/ocr/jobs/{body['jobId']}",
        headers={"X-Imgopt-Job-Token": body["accessToken"]},
    )
    assert job.status_code == 200
    assert job.json()["source"]["filename"] == "escaneo.pdf"
    assert job.json()["source"]["contentType"] == "application/pdf"
    assert job.json()["progress"] == 0
    assert job.json()["stage"] is None
    assert job.json()["artifacts"] == []


def test_ocr_upload_sanitizes_filename(client: TestClient) -> None:
    response = _upload(client, filename="../../etc/passwd.pdf")
    assert response.status_code == 201
    body = response.json()
    job = client.get(
        f"/api/v1/ocr/jobs/{body['jobId']}",
        headers={"X-Imgopt-Job-Token": body["accessToken"]},
    ).json()
    assert job["source"]["filename"] == "passwd.pdf"


def test_ocr_unsupported_content_type_returns_415(client: TestClient) -> None:
    response = _upload(client, contentType="image/gif")
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_content_type"


def test_ocr_too_large_returns_413(client: TestClient) -> None:
    response = _upload(client, bytes=26 * 1024 * 1024)
    assert response.status_code == 413
    assert response.json()["code"] == "upload_too_large"


def test_ocr_missing_turnstile_is_problem_json(client: TestClient) -> None:
    response = client.post("/api/v1/ocr/uploads", json=_payload())
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "captcha_failed"


def test_failed_ocr_captcha_attempts_count_against_the_rate_limit(
    settings: Settings,
) -> None:
    limited = settings.model_copy(update={"rate_limit_per_hour": 2})
    with TestClient(create_app(limited)) as client:
        statuses = [
            client.post(
                "/api/v1/ocr/uploads",
                json=_payload(),
                headers={"x-amz-content-sha256": "a" * 64},
            ).status_code
            for _ in range(3)
        ]
    assert statuses == [400, 400, 429]


def test_ocr_download_before_success_is_409(client: TestClient) -> None:
    created = _upload(client).json()
    response = client.get(
        f"/api/v1/ocr/jobs/{created['jobId']}/download/markdown",
        headers={"X-Imgopt-Job-Token": created["accessToken"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "job_not_ready"


def test_ocr_text_before_success_is_409(client: TestClient) -> None:
    created = _upload(client).json()
    response = client.get(
        f"/api/v1/ocr/jobs/{created['jobId']}/text",
        headers={"X-Imgopt-Job-Token": created["accessToken"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "job_not_ready"


def test_ocr_succeeded_text(client: TestClient) -> None:
    job = succeeded_ocr_job(now=datetime.now(UTC))
    client.app.state.container.ocr_jobs.add(job)
    storage = client.app.state.container.local_storage
    assert storage is not None
    path = storage.root / "outputs" / "ocr" / str(job.id) / "document.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("# Hola\n\nTexto extraído.".encode())

    response = client.get(
        f"/api/v1/ocr/jobs/{job.id}/text",
        headers=_job_headers(client, job),
    )
    assert response.status_code == 200
    assert response.json() == {"text": "# Hola\n\nTexto extraído."}


def test_ocr_text_missing_artifact_is_410(client: TestClient) -> None:
    job = succeeded_ocr_job(now=datetime.now(UTC))
    client.app.state.container.ocr_jobs.add(job)

    response = client.get(
        f"/api/v1/ocr/jobs/{job.id}/text",
        headers=_job_headers(client, job),
    )
    assert response.status_code == 410
    assert response.json()["code"] == "artifact_unavailable"


def test_ocr_succeeded_download_and_unknown_artifact(client: TestClient) -> None:
    job = succeeded_ocr_job(now=datetime.now(UTC))
    client.app.state.container.ocr_jobs.add(job)
    headers = _job_headers(client, job)

    markdown = client.get(f"/api/v1/ocr/jobs/{job.id}/download/markdown", headers=headers)
    assert markdown.status_code == 200
    assert markdown.json()["filename"] == "escaneo.md"
    assert markdown.json()["url"].endswith(f"/api/v1/dev/files/outputs/ocr/{job.id}/document.md")

    document = client.get(f"/api/v1/ocr/jobs/{job.id}/download/json", headers=headers)
    assert document.status_code == 200
    assert document.json()["filename"] == "escaneo.json"

    unknown = client.get(f"/api/v1/ocr/jobs/{job.id}/download/pdf", headers=headers)
    assert unknown.status_code == 410
    assert unknown.json()["code"] == "artifact_unavailable"
