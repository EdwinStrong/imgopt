from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from threading import Lock
from urllib.parse import quote

from botocore.signers import CloudFrontSigner
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


class CloudFrontSignedUrls:
    """Signs short-lived CloudFront URLs for private S3 outputs.

    The RSA key is loaded lazily from SSM on the first download so cold starts
    without downloads do not pay for the parameter fetch.
    """

    def __init__(
        self,
        *,
        domain: str,
        key_pair_id: str,
        private_key_provider: Callable[[], str],
    ) -> None:
        self._domain = domain.removeprefix("https://").removeprefix("http://").rstrip("/")
        self._key_pair_id = key_pair_id
        self._private_key_provider = private_key_provider
        self._signer: CloudFrontSigner | None = None
        self._lock = Lock()

    def _get_signer(self) -> CloudFrontSigner:
        with self._lock:
            if self._signer is not None:
                return self._signer

            pem = self._private_key_provider().encode("utf-8")
            private_key = serialization.load_pem_private_key(pem, password=None)
            if not isinstance(private_key, rsa.RSAPrivateKey):
                raise ValueError("The CloudFront key must be an RSA private key.")

            def rsa_signer(message: bytes) -> bytes:
                return private_key.sign(message, padding.PKCS1v15(), hashes.SHA1())

            self._signer = CloudFrontSigner(self._key_pair_id, rsa_signer)
            return self._signer

    def sign(self, *, key: str, filename: str, expires_at: datetime) -> str:
        resource = f"https://{self._domain}/files/{quote(key, safe='/')}"
        policy = {
            "Statement": [
                {
                    "Resource": resource,
                    "Condition": {"DateLessThan": {"AWS:EpochTime": int(expires_at.timestamp())}},
                }
            ]
        }
        signed = self._get_signer().generate_presigned_url(
            resource,
            policy=json.dumps(policy, separators=(",", ":")),
        )
        disposition = f'attachment; filename="{filename}"'
        return f"{signed}&response-content-disposition={quote(disposition, safe='')}"
