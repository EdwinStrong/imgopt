from __future__ import annotations

from datetime import timedelta

import boto3

from imgopt.application.ports import Clock, UploadContentType, UploadTicket
from imgopt.domain.values import JobId


class S3Uploads:
    def __init__(
        self,
        *,
        bucket: str,
        region: str,
        clock: Clock,
        endpoint_url: str | None = None,
        public_endpoint_url: str | None = None,
        max_bytes: int = 25 * 1024 * 1024,
    ) -> None:
        self._bucket = bucket
        self._clock = clock
        self._max_bytes = max_bytes
        # Presigning is done client-side, so the browser-facing endpoint has to
        # be part of the signed request. The API itself never calls S3 here.
        self._presign_client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=public_endpoint_url or endpoint_url,
        )

    def create_upload_ticket(
        self,
        *,
        job_id: JobId,
        content_type: UploadContentType,
        size: int,
        expires_in: int,
        key: str | None = None,
    ) -> UploadTicket:
        del size
        key = key or f"uploads/{job_id}/original"
        presigned = self._presign_client.generate_presigned_post(
            Bucket=self._bucket,
            Key=key,
            Fields={
                "Content-Type": content_type.value,
                "success_action_status": "204",
            },
            Conditions=[
                {"Content-Type": content_type.value},
                {"success_action_status": "204"},
                ["eq", "$key", key],
                ["content-length-range", 1, self._max_bytes],
            ],
            ExpiresIn=expires_in,
        )
        return UploadTicket(
            url=presigned["url"],
            fields=dict(presigned["fields"]),
            expires_at=self._clock.now() + timedelta(seconds=expires_in),
        )
