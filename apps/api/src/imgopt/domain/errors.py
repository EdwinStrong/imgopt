from __future__ import annotations


class DomainError(Exception):
    """Base class for errors that map to a public problem+json response."""

    code = "domain_error"
    status = 400
    title = "Bad request"

    def __init__(self, detail: str | None = None, *, retry_after: int | None = None) -> None:
        self.detail = detail or self.title
        self.retry_after = retry_after
        super().__init__(self.detail)


class InvalidUpload(DomainError):
    code = "invalid_upload"
    status = 400
    title = "Invalid upload"


class InvalidClientIp(DomainError):
    code = "invalid_client_ip"
    status = 400
    title = "Invalid client address"


class UploadTooLarge(DomainError):
    code = "upload_too_large"
    status = 413
    title = "Upload too large"


class UnsupportedContentType(DomainError):
    code = "unsupported_content_type"
    status = 415
    title = "Unsupported image type"


class CaptchaRejected(DomainError):
    code = "captcha_failed"
    status = 400
    title = "Verification failed"


class CaptchaUnavailable(DomainError):
    code = "captcha_unavailable"
    status = 503
    title = "Verification unavailable"


class RateLimited(DomainError):
    code = "rate_limited"
    status = 429
    title = "Too many requests"


class JobNotFound(DomainError):
    code = "job_not_found"
    status = 410
    title = "Job not found"


class JobNotReady(DomainError):
    code = "job_not_ready"
    status = 409
    title = "Job not ready"


class VariantUnavailable(DomainError):
    code = "variant_unavailable"
    status = 410
    title = "Variant not available"


class ArtifactUnavailable(DomainError):
    code = "artifact_unavailable"
    status = 410
    title = "Artifact not available"


class InvalidJobId(DomainError):
    code = "job_not_found"
    status = 410
    title = "Job not found"


class InvalidTransition(DomainError):
    code = "invalid_transition"
    status = 409
    title = "Invalid job transition"


class InvalidJobToken(DomainError):
    code = "job_token_invalid"
    status = 403
    title = "Job access denied"
