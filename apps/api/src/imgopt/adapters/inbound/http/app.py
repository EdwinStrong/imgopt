from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from imgopt.adapters.inbound.http.errors import install_error_handlers
from imgopt.adapters.inbound.http.observability import (
    RequestLogMiddleware,
    configure_logging,
)
from imgopt.adapters.inbound.http.origin_auth import OriginAuthMiddleware
from imgopt.adapters.inbound.http.router import router
from imgopt.bootstrap import build_container
from imgopt.config import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)
    container = build_container(settings)

    app = FastAPI(
        title="imgopt API",
        version="0.1.0",
        description=(
            "Image optimization jobs. Job reads require the token returned at creation; "
            "responses use RFC 9457 problem+json."
        ),
        # CloudFront forwards the origin Host header, so Starlette's automatic
        # slash redirect would leak the Lambda Function URL in Location.
        redirect_slashes=False,
        openapi_url="/api/v1/openapi.json" if settings.openapi_docs else None,
        docs_url="/api/v1/docs" if settings.openapi_docs else None,
        redoc_url=None,
    )
    app.state.container = container
    app.state.settings = settings

    if settings.app_profile == "local":
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=[
                "Content-Type",
                "CF-Turnstile-Response",
                "X-Imgopt-Job-Token",
                "x-amz-content-sha256",
                "x-request-id",
            ],
            expose_headers=["x-request-id"],
            max_age=600,
        )
    if container.origin_secret:
        app.add_middleware(
            OriginAuthMiddleware,
            secret=container.origin_secret,
            settings=settings,
        )
    app.add_middleware(RequestLogMiddleware)

    install_error_handlers(app, settings)
    app.include_router(router)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app
