import pytest
from fastapi.testclient import TestClient

from imgopt.adapters.inbound.http.app import create_app
from imgopt.config import Settings

pytestmark = pytest.mark.component

UPLOAD = {
    "filename": "foto.jpg",
    "contentType": "image/jpeg",
    "bytes": 1024,
    "tool": "optimize",
}
OCR_UPLOAD = {"filename": "escaneo.pdf", "contentType": "application/pdf", "bytes": 1024}


def _create(client: TestClient) -> dict:
    response = client.post(
        "/api/v1/uploads",
        json=UPLOAD,
        headers={"CF-Turnstile-Response": "test-token", "x-amz-content-sha256": "a" * 64},
    )
    assert response.status_code == 201
    return response.json()


def test_create_response_carries_a_job_token(client: TestClient) -> None:
    created = _create(client)
    assert created["accessToken"]
    assert created["accessToken"] != created["jobId"]


def test_read_without_token_is_forbidden(client: TestClient) -> None:
    job_id = _create(client)["jobId"]
    response = client.get(f"/api/v1/jobs/{job_id}")
    assert response.status_code == 403
    assert response.json()["code"] == "job_token_invalid"


def test_malformed_token_is_forbidden(client: TestClient) -> None:
    job_id = _create(client)["jobId"]
    response = client.get(
        f"/api/v1/jobs/{job_id}",
        headers={"X-Imgopt-Job-Token": "garbage"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "job_token_invalid"


def test_download_without_token_is_forbidden(client: TestClient) -> None:
    job_id = _create(client)["jobId"]
    response = client.get(f"/api/v1/jobs/{job_id}/download/avif")
    assert response.status_code == 403
    assert response.json()["code"] == "job_token_invalid"


def test_read_with_token_succeeds(client: TestClient) -> None:
    created = _create(client)
    response = client.get(
        f"/api/v1/jobs/{created['jobId']}",
        headers={"X-Imgopt-Job-Token": created["accessToken"]},
    )
    assert response.status_code == 200


def test_token_cannot_read_another_job(client: TestClient) -> None:
    first, second = _create(client), _create(client)
    response = client.get(
        f"/api/v1/jobs/{first['jobId']}",
        headers={"X-Imgopt-Job-Token": second["accessToken"]},
    )
    assert response.status_code == 403


def test_reads_are_limited_per_job(settings: Settings) -> None:
    limited = settings.model_copy(update={"read_rate_limit_per_hour": 0})
    with TestClient(create_app(limited)) as client:
        created = _create(client)
        response = client.get(
            f"/api/v1/jobs/{created['jobId']}",
            headers={"X-Imgopt-Job-Token": created["accessToken"]},
        )
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"


def test_read_limit_subject_is_the_canonical_job_id(settings: Settings) -> None:
    limited = settings.model_copy(update={"read_rate_limit_per_hour": 1})
    with TestClient(create_app(limited)) as client:
        created = _create(client)
        headers = {"X-Imgopt-Job-Token": created["accessToken"]}
        first = client.get(f"/api/v1/jobs/{created['jobId']}", headers=headers)
        # The uppercase spelling shares the counter only if the subject is canonicalized.
        second = client.get(f"/api/v1/jobs/{created['jobId'].upper()}", headers=headers)
    assert first.status_code == 200
    assert second.status_code == 429
    assert second.json()["code"] == "rate_limited"


def test_expired_token_is_forbidden(client: TestClient) -> None:
    from datetime import timedelta

    from imgopt.domain.values import JobId

    created = _create(client)
    container = client.app.state.container
    token = container.job_tokens.issue(
        job_id=JobId.parse(created["jobId"]),
        expires_at=container.clock.now() - timedelta(seconds=1),
    )
    response = client.get(
        f"/api/v1/jobs/{created['jobId']}",
        headers={"X-Imgopt-Job-Token": token},
    )
    assert response.status_code == 403


def test_ocr_text_and_download_require_the_token(client: TestClient) -> None:
    response = client.post(
        "/api/v1/ocr/uploads",
        json=OCR_UPLOAD,
        headers={"CF-Turnstile-Response": "test-token", "x-amz-content-sha256": "a" * 64},
    )
    created = response.json()
    for path in (
        f"/api/v1/ocr/jobs/{created['jobId']}",
        f"/api/v1/ocr/jobs/{created['jobId']}/text",
        f"/api/v1/ocr/jobs/{created['jobId']}/download/markdown",
    ):
        assert client.get(path).status_code == 403
        assert (
            client.get(path, headers={"X-Imgopt-Job-Token": created["accessToken"]}).status_code
            != 403
        )
