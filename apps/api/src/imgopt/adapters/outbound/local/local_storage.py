from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

from imgopt.application.ports import Clock, UploadContentType, UploadTicket
from imgopt.domain.errors import ArtifactUnavailable
from imgopt.domain.values import JobId


class LocalObjectStorage:
    """Disk-backed stand-in for S3. Only the `local` profile mounts it."""

    def __init__(self, *, root: Path, base_url: str, clock: Clock) -> None:
        self._root = root
        self._base_url = base_url.rstrip("/")
        self._clock = clock

    def create_upload_ticket(
        self,
        *,
        job_id: JobId,
        content_type: UploadContentType,
        size: int,
        expires_in: int,
        key: str | None = None,
    ) -> UploadTicket:
        del content_type, size
        route = "ocr/uploads" if key and key.startswith("ocr/") else "uploads"
        return UploadTicket(
            url=f"{self._base_url}/api/v1/dev/{route}/{job_id}",
            fields={},
            expires_at=self._clock.now() + timedelta(seconds=expires_in),
        )

    @property
    def root(self) -> Path:
        return self._root

    def write_upload(self, job_id: JobId, data: bytes) -> Path:
        target = self._root / "uploads" / str(job_id) / "original"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def write_ocr_upload(self, job_id: JobId, data: bytes) -> Path:
        target = self._root / "ocr" / "uploads" / str(job_id) / "original"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return target

    def resolve_output(self, key: str) -> Path:
        root = (self._root / "outputs").resolve()
        target = (self._root / key).resolve()
        if root not in target.parents:
            raise FileNotFoundError(key)
        return target

    def read_bytes(self, *, key: str, max_bytes: int) -> bytes:
        try:
            path = self.resolve_output(key)
            if path.stat().st_size > max_bytes:
                raise ArtifactUnavailable(
                    "The extracted text is too large to preview; download the Markdown file."
                )
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise ArtifactUnavailable("That artifact is not available.") from exc


class LocalUrlSigner:
    def __init__(self, *, base_url: str) -> None:
        self._base_url = base_url.rstrip("/")

    def sign(self, *, key: str, expires_at: datetime) -> str:
        del expires_at
        return f"{self._base_url}/api/v1/dev/files/{quote(key, safe='/')}"
