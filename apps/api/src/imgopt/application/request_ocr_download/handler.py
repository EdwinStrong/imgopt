from __future__ import annotations

import re
from datetime import timedelta
from pathlib import PurePath

from imgopt.application.ports import Clock, UrlSigner
from imgopt.application.request_ocr_download.query import (
    OcrDownloadTicket,
    RequestOcrDownloadQuery,
)
from imgopt.domain.errors import ArtifactUnavailable, JobNotFound
from imgopt.domain.ocr import OcrArtifactId
from imgopt.domain.ocr_repository import OcrJobRepository

_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def ocr_download_filename(source_filename: str, artifact: OcrArtifactId) -> str:
    """Build an ASCII-safe attachment name with the artifact extension."""

    stem = _UNSAFE.sub("-", PurePath(source_filename).stem).strip(".-_") or "document"
    return f"{stem[:80]}.{artifact.extension}"


class RequestOcrDownloadHandler:
    def __init__(
        self,
        *,
        jobs: OcrJobRepository,
        signer: UrlSigner,
        clock: Clock,
        url_ttl: timedelta,
    ) -> None:
        self._jobs = jobs
        self._signer = signer
        self._clock = clock
        self._url_ttl = url_ttl

    def handle(self, query: RequestOcrDownloadQuery) -> OcrDownloadTicket:
        job = self._jobs.get(query.job_id)
        if job is None:
            raise JobNotFound("This job has expired or does not exist.")

        try:
            artifact_id = OcrArtifactId(query.artifact)
        except ValueError as exc:
            raise ArtifactUnavailable("That artifact is not available for this job.") from exc

        now = self._clock.now()
        artifact = job.download_artifact(artifact_id, now=now)
        expires_at = now + self._url_ttl
        return OcrDownloadTicket(
            url=self._signer.sign(key=artifact.s3_key, expires_at=expires_at),
            filename=ocr_download_filename(job.source.filename, artifact_id),
            expires_at=expires_at,
            artifact=artifact,
        )
