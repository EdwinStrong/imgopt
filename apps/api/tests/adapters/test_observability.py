from __future__ import annotations

from types import SimpleNamespace

from starlette.requests import Request

from imgopt.adapters.inbound.http.observability import _route_label


def _request(path: str) -> Request:
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": [],
            "query_string": b"",
        }
    )


def test_unmatched_route_does_not_log_the_path() -> None:
    assert _route_label(_request("/api/v1/ocr/jobs/secret-token")) == "GET <unmatched>"


def test_matched_route_logs_the_template() -> None:
    request = _request("/api/v1/ocr/jobs/secret-token")
    request.scope["route"] = SimpleNamespace(path="/api/v1/ocr/jobs/{job_id}")

    assert _route_label(request) == "GET /api/v1/ocr/jobs/{job_id}"
