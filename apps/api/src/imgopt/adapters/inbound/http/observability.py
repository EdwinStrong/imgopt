from __future__ import annotations

import re
import time
from uuid import uuid4

from aws_lambda_powertools import Logger
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

logger = Logger(service="imgopt-api")

_REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class RequestLogMiddleware(BaseHTTPMiddleware):
    """One structured log line per request with no IP, filename or body."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID.match(incoming) else str(uuid4())
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            logger.exception(
                "request failed",
                extra={
                    "requestId": request_id,
                    "route": _route_label(request),
                    "status": 500,
                    "durationMs": round((time.perf_counter() - started) * 1000, 1),
                },
            )
            raise

        response.headers["x-request-id"] = request_id
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        logger.info(
            "request",
            extra={
                "requestId": request_id,
                "route": _route_label(request),
                "status": response.status_code,
                "durationMs": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return response


def _route_label(request: Request) -> str:
    route = request.scope.get("route")
    if route is None:
        # Unmatched paths can contain a job UUID, which is the download credential.
        return f"{request.method} <unmatched>"
    return f"{request.method} {route.path}"


def configure_logging(level: str) -> None:
    logger.setLevel(level.upper())
