from __future__ import annotations

import re
from datetime import timedelta
from pathlib import PurePath

from imgopt.application.ports import Clock, UrlSigner
from imgopt.application.request_download.query import DownloadTicket, RequestDownloadQuery
from imgopt.domain.errors import JobNotFound, VariantUnavailable
from imgopt.domain.job import JobVariant
from imgopt.domain.job_repository import JobRepository
from imgopt.domain.values import VariantId

_EXTENSIONS = {
    "jpeg": "jpg",
    "jpg": "jpg",
    "png": "png",
    "webp": "webp",
    "avif": "avif",
}
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def download_filename(source_filename: str, variant: JobVariant) -> str:
    """Build an ASCII-safe attachment name with the variant's real extension."""

    stem = _UNSAFE.sub("-", PurePath(source_filename).stem).strip(".-_") or "image"
    extension = _EXTENSIONS.get(variant.format.lower(), variant.format.lower())
    return f"{stem[:80]}-{variant.id.value}.{extension}"


class RequestDownloadHandler:
    def __init__(
        self,
        *,
        jobs: JobRepository,
        signer: UrlSigner,
        clock: Clock,
        url_ttl: timedelta,
    ) -> None:
        self._jobs = jobs
        self._signer = signer
        self._clock = clock
        self._url_ttl = url_ttl

    def handle(self, query: RequestDownloadQuery) -> DownloadTicket:
        job = self._jobs.get(query.job_id)
        if job is None:
            raise JobNotFound("This job has expired or does not exist.")

        try:
            variant_id = VariantId(query.variant)
        except ValueError as exc:
            raise VariantUnavailable("That variant is not available for this job.") from exc

        now = self._clock.now()
        variant = job.download_variant(variant_id, now=now)
        expires_at = now + self._url_ttl
        filename = download_filename(job.source.filename, variant)
        url = self._signer.sign(
            key=variant.s3_key,
            filename=filename,
            expires_at=expires_at,
        )
        return DownloadTicket(
            url=url,
            filename=filename,
            expires_at=expires_at,
            variant=variant,
        )
