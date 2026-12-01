from __future__ import annotations

from datetime import timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from imgopt.adapters.outbound.aws.cloudfront_signer import CloudFrontSignedUrls
from tests.helpers import FIXED_NOW

pytestmark = pytest.mark.unit


def test_signed_url_has_policy_and_disposition() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    signer = CloudFrontSignedUrls(
        base_url="https://cdn.test",
        key_pair_id="K123",
        private_key_provider=lambda: pem,
    )

    url = signer.sign(
        key="outputs/job-id/avif",
        expires_at=FIXED_NOW + timedelta(minutes=10),
    )

    assert url.startswith("https://cdn.test/files/outputs/job-id/avif?Policy=")
    assert "&Signature=" in url
    assert "&Key-Pair-Id=K123" in url
    assert "response-content-disposition" not in url


def test_signed_url_uses_local_http_base_url() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    signer = CloudFrontSignedUrls(
        base_url="http://localhost:8080/",
        key_pair_id="K-LOCAL",
        private_key_provider=lambda: pem,
    )

    url = signer.sign(
        key="outputs/job-id/avif",
        expires_at=FIXED_NOW + timedelta(minutes=10),
    )

    assert url.startswith("http://localhost:8080/files/outputs/job-id/avif?Policy=")
