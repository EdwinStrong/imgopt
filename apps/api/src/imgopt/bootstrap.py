from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from secrets import token_bytes

from imgopt.adapters.outbound.aws.cloudfront_signer import CloudFrontSignedUrls
from imgopt.adapters.outbound.aws.dynamodb_jobs import DynamoJobRepository
from imgopt.adapters.outbound.aws.dynamodb_ocr_jobs import DynamoOcrJobRepository
from imgopt.adapters.outbound.aws.rate_limiter import DynamoRateLimiter
from imgopt.adapters.outbound.aws.s3_artifacts import S3Artifacts
from imgopt.adapters.outbound.aws.s3_uploads import S3Uploads
from imgopt.adapters.outbound.aws.ssm import SsmParameterStore
from imgopt.adapters.outbound.aws.turnstile import TurnstileVerifier
from imgopt.adapters.outbound.local.fake_captcha import FakeCaptchaVerifier
from imgopt.adapters.outbound.local.fake_rate_limiter import InMemoryRateLimiter
from imgopt.adapters.outbound.local.in_memory_jobs import InMemoryJobRepository
from imgopt.adapters.outbound.local.in_memory_ocr_jobs import InMemoryOcrJobRepository
from imgopt.adapters.outbound.local.local_storage import LocalObjectStorage, LocalUrlSigner
from imgopt.adapters.outbound.system import SystemClock, UuidGenerator
from imgopt.application.create_ocr_upload.handler import (
    CreateOcrUploadConfig,
    CreateOcrUploadHandler,
)
from imgopt.application.create_upload.handler import CreateUploadConfig, CreateUploadHandler
from imgopt.application.get_job.handler import GetJobHandler
from imgopt.application.get_ocr_job.handler import GetOcrJobHandler
from imgopt.application.get_ocr_text.handler import GetOcrTextHandler
from imgopt.application.ports import (
    ArtifactReader,
    CaptchaVerifier,
    Clock,
    ObjectStorage,
    RateLimiter,
    UrlSigner,
)
from imgopt.application.request_download.handler import RequestDownloadHandler
from imgopt.application.request_ocr_download.handler import RequestOcrDownloadHandler
from imgopt.config import Settings
from imgopt.domain.job_repository import JobRepository
from imgopt.domain.job_token import JobTokenCodec
from imgopt.domain.ocr import OcrLimits
from imgopt.domain.ocr_repository import OcrJobRepository
from imgopt.domain.values import ImageLimits


@dataclass(frozen=True)
class Container:
    settings: Settings
    clock: Clock
    jobs: JobRepository
    ocr_jobs: OcrJobRepository
    storage: ObjectStorage
    signer: UrlSigner
    captcha: CaptchaVerifier
    create_upload: CreateUploadHandler
    get_job: GetJobHandler
    request_download: RequestDownloadHandler
    create_ocr_upload: CreateOcrUploadHandler
    get_ocr_job: GetOcrJobHandler
    request_ocr_download: RequestOcrDownloadHandler
    get_ocr_text: GetOcrTextHandler
    artifacts: ArtifactReader
    job_tokens: JobTokenCodec
    rate_limiter: RateLimiter
    local_storage: LocalObjectStorage | None = None
    origin_secret: str | None = None


def build_container(settings: Settings) -> Container:
    """Composition root. This is the only place that chooses concrete adapters."""

    clock = SystemClock()
    ids = UuidGenerator()
    limits = ImageLimits(
        max_bytes=settings.max_upload_bytes,
        max_pixels=settings.max_pixels,
        max_side=settings.max_side,
    )
    config = CreateUploadConfig(
        limits=limits,
        job_ttl=timedelta(hours=settings.job_ttl_hours),
        upload_ttl=timedelta(seconds=settings.upload_url_ttl_seconds),
        rate_limit_per_hour=settings.rate_limit_per_hour,
    )
    ocr_limits = OcrLimits(
        max_bytes=settings.max_upload_bytes,
        max_pages=settings.ocr_max_pages,
        dpi=settings.ocr_dpi,
    )
    ocr_config = CreateOcrUploadConfig(
        limits=ocr_limits,
        job_ttl=timedelta(hours=settings.job_ttl_hours),
        upload_ttl=timedelta(seconds=settings.upload_url_ttl_seconds),
        rate_limit_per_hour=settings.rate_limit_per_hour,
    )

    local_storage: LocalObjectStorage | None = None
    artifacts: ArtifactReader
    origin_secret: str | None = None

    if (
        settings.app_profile == "aws"
        and settings.aws_endpoint_url is None
        and not settings.origin_secret_param
    ):
        raise ValueError("IMGOPT_ORIGIN_SECRET_PARAM is required in the aws profile.")

    if settings.app_profile == "local":
        jobs = InMemoryJobRepository()
        ocr_jobs = InMemoryOcrJobRepository()
        local_storage = LocalObjectStorage(
            root=settings.local_storage_dir,
            base_url=settings.local_base_url,
            clock=clock,
        )
        storage = local_storage
        artifacts = local_storage
        signer = LocalUrlSigner(base_url=settings.local_base_url)
        captcha = FakeCaptchaVerifier()
        rate_limiter = InMemoryRateLimiter()
    else:
        if not settings.cloudfront_key_pair_id:
            raise ValueError("IMGOPT_CLOUDFRONT_KEY_PAIR_ID is required in the aws profile.")

        secrets = SsmParameterStore(
            region=settings.aws_region,
            endpoint_url=settings.aws_endpoint_url,
        )
        if settings.origin_secret_param:
            origin_secret = secrets.get(settings.origin_secret_param)
            if not origin_secret:
                raise ValueError("The origin secret parameter must not be empty.")
        jobs = DynamoJobRepository(
            table_name=settings.jobs_table,
            region=settings.aws_region,
            endpoint_url=settings.aws_endpoint_url,
        )
        ocr_jobs = DynamoOcrJobRepository(
            table_name=settings.ocr_jobs_table,
            region=settings.aws_region,
            endpoint_url=settings.aws_endpoint_url,
        )
        storage = S3Uploads(
            bucket=settings.uploads_bucket,
            region=settings.aws_region,
            clock=clock,
            endpoint_url=settings.aws_endpoint_url,
            public_endpoint_url=settings.s3_public_endpoint,
            max_bytes=settings.max_upload_bytes,
        )
        artifacts = S3Artifacts(
            bucket=settings.outputs_bucket,
            region=settings.aws_region,
            endpoint_url=settings.aws_endpoint_url,
        )
        signer = CloudFrontSignedUrls(
            base_url=settings.cloudfront_base_url or f"https://{settings.cloudfront_domain}",
            key_pair_id=settings.cloudfront_key_pair_id,
            private_key_provider=lambda: secrets.get(settings.cloudfront_key_param),
        )
        if settings.captcha_mode == "fake":
            captcha = FakeCaptchaVerifier()
        else:
            if not settings.turnstile_hostname or not settings.turnstile_action:
                raise ValueError(
                    "IMGOPT_TURNSTILE_HOSTNAME and IMGOPT_TURNSTILE_ACTION are "
                    "required when captcha is enabled."
                )
            captcha = TurnstileVerifier(
                secret_provider=lambda: secrets.get(settings.turnstile_secret_param),
                expected_hostname=settings.turnstile_hostname,
                expected_action=settings.turnstile_action,
            )
        rate_limiter = DynamoRateLimiter(
            table_name=settings.jobs_table,
            region=settings.aws_region,
            endpoint_url=settings.aws_endpoint_url,
        )

    if settings.app_profile == "local" or settings.aws_endpoint_url is not None:
        job_token_key = token_bytes(32)
    else:
        if not settings.job_token_secret_param:
            raise ValueError("IMGOPT_JOB_TOKEN_SECRET_PARAM is required in the aws profile.")
        job_token_secret = secrets.get(settings.job_token_secret_param)
        if not job_token_secret:
            raise ValueError("The job token secret parameter must not be empty.")
        job_token_key = job_token_secret.encode()
    job_tokens = JobTokenCodec(secret=job_token_key)

    create_upload = CreateUploadHandler(
        jobs=jobs,
        storage=storage,
        captcha=captcha,
        rate_limiter=rate_limiter,
        clock=clock,
        ids=ids,
        config=config,
    )
    get_job = GetJobHandler(jobs=jobs, clock=clock)
    request_download = RequestDownloadHandler(
        jobs=jobs,
        signer=signer,
        clock=clock,
        url_ttl=timedelta(seconds=settings.download_url_ttl_seconds),
    )
    create_ocr_upload = CreateOcrUploadHandler(
        jobs=ocr_jobs,
        storage=storage,
        captcha=captcha,
        rate_limiter=rate_limiter,
        clock=clock,
        ids=ids,
        config=ocr_config,
    )
    get_ocr_job = GetOcrJobHandler(jobs=ocr_jobs, clock=clock)
    request_ocr_download = RequestOcrDownloadHandler(
        jobs=ocr_jobs,
        signer=signer,
        clock=clock,
        url_ttl=timedelta(seconds=settings.download_url_ttl_seconds),
    )
    get_ocr_text = GetOcrTextHandler(
        jobs=ocr_jobs,
        artifacts=artifacts,
        clock=clock,
    )

    return Container(
        settings=settings,
        clock=clock,
        jobs=jobs,
        ocr_jobs=ocr_jobs,
        storage=storage,
        signer=signer,
        captcha=captcha,
        create_upload=create_upload,
        get_job=get_job,
        request_download=request_download,
        create_ocr_upload=create_ocr_upload,
        get_ocr_job=get_ocr_job,
        request_ocr_download=request_ocr_download,
        get_ocr_text=get_ocr_text,
        artifacts=artifacts,
        job_tokens=job_tokens,
        rate_limiter=rate_limiter,
        local_storage=local_storage,
        origin_secret=origin_secret,
    )
