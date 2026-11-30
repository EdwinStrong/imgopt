from __future__ import annotations

from datetime import timedelta

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from imgopt.adapters.outbound.aws.cloudfront_signer import CloudFrontSignedUrls
from tests.helpers import FIXED_NOW


def test_signed_url_has_policy_and_disposition() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    signer = CloudFrontSignedUrls(
        domain="cdn.test",
        key_pair_id="K123",
        private_key_provider=lambda: pem,
    )

    url = signer.sign(
        key="outputs/job-id/avif",
        filename="foto-avif.avif",
        expires_at=FIXED_NOW + timedelta(minutes=10),
    )

    assert url.startswith("https://cdn.test/files/outputs/job-id/avif?Policy=")
    assert "&Signature=" in url
    assert "&Key-Pair-Id=K123" in url
    assert "response-content-disposition=attachment%3B%20filename%3D%22foto-avif.avif%22" in url
