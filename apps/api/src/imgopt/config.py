from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Secrets never live here; SSM parameters do."""

    model_config = SettingsConfigDict(
        env_prefix="IMGOPT_",
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_profile: Literal["local", "aws"] = "local"
    aws_region: str = "us-east-1"
    aws_endpoint_url: str | None = None

    jobs_table: str = "imgopt-jobs-dev"
    ocr_jobs_table: str = "imgopt-ocr-jobs-dev"
    uploads_bucket: str = "imgopt-uploads-dev"
    outputs_bucket: str = "imgopt-outputs-dev"

    cloudfront_domain: str = "img.edwinpacheco.me"
    cloudfront_base_url: str | None = None
    cloudfront_key_pair_id: str = ""
    cloudfront_key_param: str = "/imgopt/dev/cloudfront/private_key"
    turnstile_secret_param: str = "/imgopt/dev/turnstile/secret"
    turnstile_hostname: str | None = None
    turnstile_action: str = "imgopt-upload"
    origin_secret_param: str | None = None
    job_token_secret_param: str | None = None
    s3_public_endpoint: str | None = None
    captcha_mode: Literal["turnstile", "fake"] = Field(
        default="turnstile",
        validation_alias=AliasChoices("IMGOPT_CAPTCHA_MODE", "IMGOPT_CAPTCHA"),
    )

    public_base_url: str = "http://localhost:8000"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:4321"])
    local_storage_dir: Path = Path(".local/storage")
    local_base_url: str = "http://localhost:8000"

    max_upload_bytes: int = 25 * 1024 * 1024
    max_pixels: int = 40_000_000
    max_side: int = 12_000
    ocr_max_pages: int = 20
    ocr_dpi: int = 300
    ocr_model_size: str = "small"
    rate_limit_per_hour: int = 20
    read_rate_limit_per_hour: int = 1200
    job_ttl_hours: int = 24
    upload_url_ttl_seconds: int = 600
    download_url_ttl_seconds: int = 600

    log_level: str = "INFO"
    openapi_docs: bool = False
