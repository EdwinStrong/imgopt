from __future__ import annotations

import boto3
from botocore.exceptions import ClientError

from imgopt.domain.errors import ArtifactUnavailable

_MISSING_CODES = {"404", "NoSuchKey", "NotFound"}


class S3Artifacts:
    """Read artifact bodies from the private outputs bucket."""

    def __init__(
        self,
        *,
        bucket: str,
        region: str,
        endpoint_url: str | None = None,
    ) -> None:
        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            region_name=region,
            endpoint_url=endpoint_url,
        )

    def read_bytes(self, *, key: str, max_bytes: int) -> bytes:
        try:
            response = self._client.get_object(
                Bucket=self._bucket,
                Key=key,
                Range=f"bytes=0-{max_bytes}",
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            if code in _MISSING_CODES:
                raise ArtifactUnavailable("That artifact is not available.") from exc
            raise

        body = response["Body"].read()
        if len(body) > max_bytes:
            raise ArtifactUnavailable(
                "The extracted text is too large to preview; download the Markdown file."
            )
        return body
