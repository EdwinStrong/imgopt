from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings
from imgopt.domain.values import JobId
from tests.helpers import succeeded_job

pytestmark = pytest.mark.component

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"0" * 128


def _payload(**overrides: object) -> dict[str, object]:
    body: dict[str, object] = {
        "filename": "foto.jpg",
        "contentType": "image/jpeg",
        "bytes": 4_821_337,
        "tool": "optimize",
    }
    body.update(overrides)
    return body


def _upload(client: TestClient, **overrides: object):
    return client.post(
        "/api/v1/uploads",
        json=_payload(**overrides),
        headers={
            "CF-Turnstile-Response": "test-token",
            "x-amz-content-sha256": "a" * 64,
        },
    )


def _token(client: TestClient, job_id: JobId, expires_at: datetime) -> str:
    return client.app.state.container.job_tokens.issue(
        job_id=job_id,
        expires_at=expires_at,
    )


def test_healthz(client: TestClient) -> None:
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/api/v1/healthz").json() == {"status": "ok"}


def test_avif_input_is_temporarily_rejected(client: TestClient) -> None:
    response = _upload(client, filename="foto.avif", contentType="image/avif")
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_content_type"


def test_trailing_slash_upload_does_not_redirect_to_origin(client: TestClient) -> None:
    response = client.post(
        "/api/v1/uploads/",
        json=_payload(),
        headers={
            "CF-Turnstile-Response": "test-token",
            "x-amz-content-sha256": "a" * 64,
        },
        follow_redirects=False,
    )
    assert response.status_code == 404
    assert "location" not in response.headers


def test_config(client: TestClient) -> None:
    response = client.get("/api/v1/config")
    assert response.status_code == 200
    body = response.json()
    assert body["limits"]["maxUploadBytes"] == 25 * 1024 * 1024
    assert body["limits"]["acceptedContentTypes"] == [
        "image/jpeg",
        "image/png",
        "image/webp",
    ]
    assert [variant["id"] for variant in body["variants"]] == [
        "optimized",
        "avif",
        "thumb",
    ]
    assert body["maxFiles"] == 1


def test_create_upload_and_read_job(client: TestClient) -> None:
    response = _upload(client)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "pending_upload"
    assert body["upload"]["url"].endswith(f"/api/v1/dev/uploads/{body['jobId']}")
    assert body["expiresAt"].endswith("Z")

    job = client.get(
        f"/api/v1/jobs/{body['jobId']}",
        headers={"X-Imgopt-Job-Token": body["accessToken"]},
    )
    assert job.status_code == 200
    assert job.json()["source"]["filename"] == "foto.jpg"
    assert job.json()["progress"] == 0
    assert job.json()["stage"] is None


def test_upload_sanitizes_filename(client: TestClient) -> None:
    response = _upload(client, filename="../../etc/passwd.jpg")
    assert response.status_code == 201
    body = response.json()
    job = client.get(
        f"/api/v1/jobs/{body['jobId']}",
        headers={"X-Imgopt-Job-Token": body["accessToken"]},
    ).json()
    assert job["source"]["filename"] == "passwd.jpg"


def test_missing_turnstile_header_is_problem_json(client: TestClient) -> None:
    response = client.post("/api/v1/uploads", json=_payload())
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "captcha_failed"


def test_invalid_turnstile_token(client: TestClient) -> None:
    response = client.post(
        "/api/v1/uploads",
        json=_payload(),
        headers={"CF-Turnstile-Response": "invalid-token"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "captcha_failed"


def test_unsupported_content_type_returns_415(client: TestClient) -> None:
    response = _upload(client, contentType="image/gif")
    assert response.status_code == 415
    assert response.json()["code"] == "unsupported_content_type"


def test_too_large_returns_413(client: TestClient) -> None:
    response = _upload(client, bytes=26 * 1024 * 1024)
    assert response.status_code == 413
    assert response.json()["code"] == "upload_too_large"


def test_invalid_body_returns_422_problem(client: TestClient) -> None:
    response = _upload(client, bytes=0)
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "invalid_request"


def test_rate_limit_returns_429(settings: Settings) -> None:
    limited = settings.model_copy(update={"rate_limit_per_hour": 0})
    app = create_app(limited)
    with TestClient(app) as client:
        response = _upload(client)
    assert response.status_code == 429
    assert response.headers["Retry-After"]
    assert response.json()["code"] == "rate_limited"


def test_failed_captcha_attempts_count_against_the_rate_limit(settings: Settings) -> None:
    limited = settings.model_copy(update={"rate_limit_per_hour": 2})
    with TestClient(create_app(limited)) as client:
        statuses = [client.post("/api/v1/uploads", json=_payload()).status_code for _ in range(3)]
    assert statuses == [400, 400, 429]


def test_malformed_job_id_returns_410_without_a_token(client: TestClient) -> None:
    response = client.get("/api/v1/jobs/not-a-uuid")
    assert response.status_code == 410
    assert response.json()["code"] == "job_not_found"


def test_valid_job_id_without_a_token_is_forbidden(client: TestClient) -> None:
    response = client.get("/api/v1/jobs/7f1c0f7e-6a1e-4f0e-9f4e-2a1d6c3b8e11")
    assert response.status_code == 403
    assert response.json()["code"] == "job_token_invalid"


def test_unknown_job_with_a_token_returns_410(client: TestClient) -> None:
    job_id = JobId.parse("7f1c0f7e-6a1e-4f0e-9f4e-2a1d6c3b8e11")
    token = _token(client, job_id, client.app.state.container.clock.now() + timedelta(hours=1))
    response = client.get(
        f"/api/v1/jobs/{job_id}",
        headers={"X-Imgopt-Job-Token": token},
    )
    assert response.status_code == 410
    assert response.json()["code"] == "job_not_found"


def test_download_before_ready_returns_409(client: TestClient) -> None:
    created = _upload(client).json()
    response = client.get(
        f"/api/v1/jobs/{created['jobId']}/download/avif",
        headers={"X-Imgopt-Job-Token": created["accessToken"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "job_not_ready"


def test_download_succeeded_job(client: TestClient, app) -> None:
    # The HTTP app builds a SystemClock, so fixture timestamps must be
    # relative to the real clock instead of a hard-coded date.
    job = succeeded_job(now=datetime.now(UTC))
    app.state.container.jobs.add(job)
    token = _token(client, job.id, job.expires_at)
    response = client.get(
        f"/api/v1/jobs/{job.id}/download/avif",
        headers={"X-Imgopt-Job-Token": token},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["filename"] == "foto-avif.avif"
    assert "outputs/" in body["url"]
    assert body["url"].endswith("/avif")


def test_local_upload_flow(client: TestClient, app, settings: Settings) -> None:
    created = _upload(client).json()
    ticket_url = created["upload"]["url"]
    response = client.post(
        ticket_url,
        files={"file": ("foto.jpg", PNG_BYTES, "image/jpeg")},
    )
    assert response.status_code == 204

    job = client.get(
        f"/api/v1/jobs/{created['jobId']}",
        headers={"X-Imgopt-Job-Token": created["accessToken"]},
    )
    assert job.status_code == 200
    assert job.json()["status"] == "processing"
    stored = Path(settings.local_storage_dir) / "uploads" / created["jobId"] / "original"
    assert stored.read_bytes() == PNG_BYTES


def test_local_upload_rejects_type_mismatch(client: TestClient) -> None:
    created = _upload(client).json()
    response = client.post(
        created["upload"]["url"],
        files={"file": ("foto.jpg", PNG_BYTES, "image/png")},
    )
    assert response.status_code == 415


def test_local_file_route_serves_outputs(client: TestClient, app, settings: Settings) -> None:
    job = succeeded_job(now=datetime.now(UTC))
    app.state.container.jobs.add(job)
    output = Path(settings.local_storage_dir) / "outputs" / str(job.id) / "avif"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"avif-bytes")

    response = client.get(
        f"/api/v1/dev/files/outputs/{job.id}/avif",
        params={"filename": "foto-avif.avif"},
    )
    assert response.status_code == 200
    assert response.content == b"avif-bytes"
    assert response.headers["content-type"] == "image/avif"


def test_local_file_route_blocks_traversal(client: TestClient) -> None:
    response = client.get("/api/v1/dev/files/..%2F.env")
    assert response.status_code in {404, 410}
