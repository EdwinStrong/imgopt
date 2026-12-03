from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from imgopt.config import Settings
from imgopt.domain.errors import DomainError


def problem_response(
    *,
    settings: Settings,
    status: int,
    code: str,
    title: str,
    detail: str,
    retry_after: int | None = None,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {
        "type": f"{settings.public_base_url.rstrip('/')}/errors/{code}",
        "title": title,
        "status": status,
        "detail": detail,
        "code": code,
    }
    if retry_after is not None:
        body["retryAfter"] = retry_after
    if extra:
        body.update(extra)

    headers = {"Cache-Control": "no-store"}
    if retry_after is not None:
        headers["Retry-After"] = str(retry_after)
    return JSONResponse(
        body,
        status_code=status,
        media_type="application/problem+json",
        headers=headers,
    )


def install_error_handlers(app: FastAPI, settings: Settings) -> None:
    @app.exception_handler(DomainError)
    async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
        del request
        return problem_response(
            settings=settings,
            status=exc.status,
            code=exc.code,
            title=exc.title,
            detail=exc.detail,
            retry_after=exc.retry_after,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        del request
        errors = [
            {
                "location": ".".join(str(part) for part in error.get("loc", ())),
                "message": error.get("msg", "Invalid value."),
                "type": error.get("type", "value_error"),
            }
            for error in exc.errors()
        ]
        return problem_response(
            settings=settings,
            status=422,
            code="invalid_request",
            title="Invalid request",
            detail="The request body is invalid.",
            extra={"errors": errors},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        request: Request,
        exc: StarletteHTTPException,
    ) -> JSONResponse:
        del request
        return problem_response(
            settings=settings,
            status=exc.status_code,
            code="http_error",
            title="Request failed",
            detail=str(exc.detail),
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        del request, exc
        return problem_response(
            settings=settings,
            status=500,
            code="internal_error",
            title="Internal server error",
            detail="The request could not be completed.",
        )
