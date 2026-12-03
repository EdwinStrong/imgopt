from __future__ import annotations

from secrets import compare_digest

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from imgopt.adapters.inbound.http.errors import problem_response
from imgopt.config import Settings

_HEADER = "x-imgopt-origin-auth"


class OriginAuthMiddleware(BaseHTTPMiddleware):
    """Reject requests that did not pass through the CloudFront origin check."""

    def __init__(self, app, *, secret: str, settings: Settings) -> None:
        super().__init__(app)
        if not secret:
            raise ValueError("The origin secret must not be empty.")
        self._secret = secret.encode("utf-8")
        self._settings = settings

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.url.path.startswith("/api/"):
            provided = request.headers.get(_HEADER, "")
            if not compare_digest(provided.encode("utf-8"), self._secret):
                return problem_response(
                    settings=self._settings,
                    status=403,
                    code="origin_forbidden",
                    title="Forbidden",
                    detail="The request did not come through the expected edge.",
                )
        return await call_next(request)
