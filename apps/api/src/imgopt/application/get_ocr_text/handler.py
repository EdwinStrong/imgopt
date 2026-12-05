from __future__ import annotations

from imgopt.application.get_ocr_text.query import GetOcrTextQuery, OcrText
from imgopt.application.ports import ArtifactReader, Clock
from imgopt.domain.errors import ArtifactUnavailable, JobNotFound
from imgopt.domain.ocr import OcrArtifactId
from imgopt.domain.ocr_repository import OcrJobRepository


class GetOcrTextHandler:
    def __init__(
        self,
        *,
        jobs: OcrJobRepository,
        artifacts: ArtifactReader,
        clock: Clock,
        max_bytes: int = 1024 * 1024,
    ) -> None:
        self._jobs = jobs
        self._artifacts = artifacts
        self._clock = clock
        self._max_bytes = max_bytes

    def handle(self, query: GetOcrTextQuery) -> OcrText:
        job = self._jobs.get(query.job_id)
        if job is None:
            raise JobNotFound("This job has expired or does not exist.")

        artifact = job.download_artifact(OcrArtifactId.MARKDOWN, now=self._clock.now())
        data = self._artifacts.read_bytes(key=artifact.s3_key, max_bytes=self._max_bytes)
        try:
            return OcrText(text=data.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise ArtifactUnavailable("The extracted text is not readable.") from exc
