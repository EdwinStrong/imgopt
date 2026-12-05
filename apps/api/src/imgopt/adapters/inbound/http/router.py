from __future__ import annotations

import mimetypes
from ipaddress import ip_address
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Header, Request, Response, UploadFile, status
from fastapi.responses import FileResponse

from imgopt.adapters.inbound.http.dependencies import ContainerDep
from imgopt.adapters.inbound.http.mapper import (
    to_config_response,
    to_create_ocr_upload_response,
    to_create_upload_response,
    to_download_response,
    to_job_schema,
    to_ocr_config_response,
    to_ocr_download_response,
    to_ocr_job_schema,
    to_ocr_text_response,
)
from imgopt.adapters.inbound.http.schemas import (
    ConfigResponse,
    CreateUploadResponse,
    DownloadResponse,
    JobSchema,
    OcrConfigResponse,
    OcrCreateUploadResponse,
    OcrJobSchema,
    OcrTextResponse,
    OcrUploadRequest,
    ProblemResponse,
    UploadRequest,
)
from imgopt.adapters.outbound.local.in_memory_jobs import InMemoryJobRepository
from imgopt.adapters.outbound.local.in_memory_ocr_jobs import InMemoryOcrJobRepository
from imgopt.application.create_ocr_upload.command import CreateOcrUploadCommand
from imgopt.application.create_upload.command import CreateUploadCommand
from imgopt.application.get_job.query import GetJobQuery
from imgopt.application.get_ocr_job.query import GetOcrJobQuery
from imgopt.application.get_ocr_text.query import GetOcrTextQuery
from imgopt.application.request_download.query import RequestDownloadQuery
from imgopt.application.request_ocr_download.query import RequestOcrDownloadQuery
from imgopt.config import Settings
from imgopt.domain.errors import (
    InvalidClientIp,
    JobNotFound,
    JobNotReady,
    RateLimited,
    UnsupportedContentType,
    UploadTooLarge,
)
from imgopt.domain.values import JobId

_PROBLEM = {"model": ProblemResponse, "content": {"application/problem+json": {}}}

router = APIRouter(prefix="/api/v1")

router.responses = {
    400: _PROBLEM,
    409: _PROBLEM,
    410: _PROBLEM,
    413: _PROBLEM,
    415: _PROBLEM,
    422: _PROBLEM,
    429: _PROBLEM,
    503: _PROBLEM,
}


def client_ip(request: Request, settings: Settings) -> str | None:
    """Return the client address for the active profile, failing closed."""

    if settings.app_profile == "local":
        return request.client.host if request.client else None

    raw = (request.headers.get("cf-connecting-ip") or "").strip()
    if not raw:
        raise InvalidClientIp("The client address is missing.")
    try:
        return str(ip_address(raw))
    except ValueError as exc:
        raise InvalidClientIp("The client address is invalid.") from exc


def job_access(
    job_id: str,
    container: ContainerDep,
    job_token: Annotated[
        str | None,
        Header(alias="X-Imgopt-Job-Token"),
    ] = None,
) -> None:
    """Require the token issued when the job was created."""

    parsed = JobId.parse(job_id)
    container.job_tokens.verify(
        token=job_token or "",
        job_id=parsed,
        now=container.clock.now(),
    )
    decision = container.rate_limiter.hit(
        subject=f"read:{parsed}",
        limit=container.settings.read_rate_limit_per_hour,
        window_seconds=3600,
    )
    if not decision.allowed:
        raise RateLimited("Read limit reached. Try again later.", retry_after=decision.retry_after)


JobAccess = Annotated[None, Depends(job_access)]


@router.post(
    "/uploads",
    response_model=CreateUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a job and a presigned upload ticket",
)
def create_upload(
    payload: UploadRequest,
    request: Request,
    container: ContainerDep,
    turnstile_response: Annotated[
        str | None,
        Header(alias="CF-Turnstile-Response"),
    ] = None,
    content_sha256: Annotated[
        str | None,
        Header(alias="x-amz-content-sha256"),
    ] = None,
) -> CreateUploadResponse:
    # CloudFront OAC requires the body hash; the app only documents it here.
    del content_sha256
    result = container.create_upload.handle(
        CreateUploadCommand(
            filename=payload.filename,
            content_type=payload.content_type,
            size=payload.bytes,
            tool=payload.tool,
            turnstile_token=turnstile_response or "",
            remote_ip=client_ip(request, container.settings),
        )
    )
    access_token = container.job_tokens.issue(
        job_id=result.job.id, expires_at=result.job.expires_at
    )
    return to_create_upload_response(result, access_token=access_token)


@router.get(
    "/jobs/{job_id}",
    response_model=JobSchema,
    summary="Read job status",
    responses={403: _PROBLEM, 410: _PROBLEM},
)
def get_job(job_id: str, container: ContainerDep, _: JobAccess) -> JobSchema:
    job = container.get_job.handle(GetJobQuery(job_id=JobId.parse(job_id)))
    return to_job_schema(job)


@router.get(
    "/jobs/{job_id}/download/{variant}",
    response_model=DownloadResponse,
    summary="Sign a short-lived download URL",
    responses={403: _PROBLEM, 409: _PROBLEM, 410: _PROBLEM},
)
def request_download(
    job_id: str,
    variant: str,
    container: ContainerDep,
    _: JobAccess,
) -> DownloadResponse:
    ticket = container.request_download.handle(
        RequestDownloadQuery(job_id=JobId.parse(job_id), variant=variant)
    )
    return to_download_response(ticket)


@router.post(
    "/ocr/uploads",
    response_model=OcrCreateUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an OCR job and a presigned upload ticket",
)
def create_ocr_upload(
    payload: OcrUploadRequest,
    request: Request,
    container: ContainerDep,
    turnstile_response: Annotated[
        str | None,
        Header(alias="CF-Turnstile-Response"),
    ] = None,
    content_sha256: Annotated[
        str | None,
        Header(alias="x-amz-content-sha256"),
    ] = None,
) -> OcrCreateUploadResponse:
    # CloudFront OAC requires the body hash; the app only documents it here.
    del content_sha256
    result = container.create_ocr_upload.handle(
        CreateOcrUploadCommand(
            filename=payload.filename,
            content_type=payload.content_type,
            size=payload.bytes,
            turnstile_token=turnstile_response or "",
            remote_ip=client_ip(request, container.settings),
        )
    )
    access_token = container.job_tokens.issue(
        job_id=result.job.id, expires_at=result.job.expires_at
    )
    return to_create_ocr_upload_response(result, access_token=access_token)


@router.get(
    "/ocr/jobs/{job_id}",
    response_model=OcrJobSchema,
    summary="Read OCR job status",
    responses={403: _PROBLEM, 410: _PROBLEM},
)
def get_ocr_job(job_id: str, container: ContainerDep, _: JobAccess) -> OcrJobSchema:
    job = container.get_ocr_job.handle(GetOcrJobQuery(job_id=JobId.parse(job_id)))
    return to_ocr_job_schema(job)


@router.get(
    "/ocr/jobs/{job_id}/download/{artifact}",
    response_model=DownloadResponse,
    summary="Sign a short-lived OCR artifact URL",
    responses={403: _PROBLEM, 409: _PROBLEM, 410: _PROBLEM},
)
def request_ocr_download(
    job_id: str,
    artifact: str,
    container: ContainerDep,
    _: JobAccess,
) -> DownloadResponse:
    ticket = container.request_ocr_download.handle(
        RequestOcrDownloadQuery(job_id=JobId.parse(job_id), artifact=artifact)
    )
    return to_ocr_download_response(ticket)


@router.get(
    "/ocr/jobs/{job_id}/text",
    response_model=OcrTextResponse,
    summary="Read the extracted OCR text",
    responses={403: _PROBLEM, 409: _PROBLEM, 410: _PROBLEM},
)
def get_ocr_text(job_id: str, container: ContainerDep, _: JobAccess) -> OcrTextResponse:
    text = container.get_ocr_text.handle(GetOcrTextQuery(job_id=JobId.parse(job_id)))
    return to_ocr_text_response(text)


@router.get(
    "/ocr/config",
    response_model=OcrConfigResponse,
    summary="Public OCR limits and model preset",
)
def ocr_config(container: ContainerDep) -> OcrConfigResponse:
    return to_ocr_config_response(container.settings)


@router.get("/config", response_model=ConfigResponse, summary="Public limits and variants")
def config(container: ContainerDep) -> ConfigResponse:
    return to_config_response(container.settings)


@router.get("/healthz", include_in_schema=False)
def healthz() -> dict[str, str]:
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Local profile only. These routes never exist when APP_PROFILE=aws because
# `container.local_storage` is None. They let `pnpm dev` exercise the API and
# the uploader without an AWS account; the real pipeline still needs the Rust
# worker (or a deployed dev environment).
# ---------------------------------------------------------------------------


@router.post(
    "/dev/uploads/{job_id}",
    include_in_schema=False,
    status_code=status.HTTP_204_NO_CONTENT,
)
async def local_upload(
    job_id: str,
    container: ContainerDep,
    file: Annotated[UploadFile, File()],
) -> Response:
    storage = container.local_storage
    if storage is None:
        raise JobNotFound("This route only exists in the local profile.")

    parsed = JobId.parse(job_id)
    job = container.jobs.get(parsed)
    if job is None or job.is_expired(container.clock.now()):
        raise JobNotFound("This job has expired or does not exist.")
    if job.status.value != "pending_upload":
        raise JobNotReady("This job no longer accepts an upload.")
    if file.content_type and file.content_type != job.source.content_type.value:
        raise UnsupportedContentType("The uploaded file does not match the declared type.")

    data = await file.read(container.settings.max_upload_bytes + 1)
    if len(data) > container.settings.max_upload_bytes:
        raise UploadTooLarge("The file exceeds the configured limit.")
    if not data:
        raise UploadTooLarge("The file is empty.")

    storage.write_upload(parsed, data)
    if isinstance(container.jobs, InMemoryJobRepository):
        processing = job.mark_processing(now=container.clock.now(), attempts=1)
        container.jobs.replace(processing)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/dev/ocr/uploads/{job_id}",
    include_in_schema=False,
    status_code=status.HTTP_204_NO_CONTENT,
)
async def local_ocr_upload(
    job_id: str,
    container: ContainerDep,
    file: Annotated[UploadFile, File()],
) -> Response:
    storage = container.local_storage
    if storage is None:
        raise JobNotFound("This route only exists in the local profile.")

    parsed = JobId.parse(job_id)
    job = container.ocr_jobs.get(parsed)
    if job is None or job.is_expired(container.clock.now()):
        raise JobNotFound("This job has expired or does not exist.")
    if job.status.value != "pending_upload":
        raise JobNotReady("This job no longer accepts an upload.")
    if file.content_type and file.content_type != job.source.content_type.value:
        raise UnsupportedContentType("The uploaded file does not match the declared type.")

    data = await file.read(container.settings.max_upload_bytes + 1)
    if len(data) > container.settings.max_upload_bytes:
        raise UploadTooLarge("The file exceeds the configured limit.")
    if not data:
        raise UploadTooLarge("The file is empty.")

    storage.write_ocr_upload(parsed, data)
    if isinstance(container.ocr_jobs, InMemoryOcrJobRepository):
        processing = job.mark_processing(now=container.clock.now(), attempts=1)
        container.ocr_jobs.replace(processing)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/dev/files/{key:path}", include_in_schema=False)
def local_file(
    key: str,
    container: ContainerDep,
    filename: str | None = None,
) -> FileResponse:
    storage = container.local_storage
    if storage is None:
        raise JobNotFound("This route only exists in the local profile.")
    try:
        path: Path = storage.resolve_output(key)
    except FileNotFoundError as exc:
        raise JobNotFound("That file does not exist.") from exc
    if not path.is_file():
        raise JobNotFound("That file does not exist.")
    media_type = mimetypes.guess_type(filename or path.name)[0] or "application/octet-stream"
    return FileResponse(path, media_type=media_type, filename=filename)
