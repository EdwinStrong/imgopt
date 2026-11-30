#!/usr/bin/env python3
"""Generate the CloudFront signed-URL key pair once.

The public key is committed under infra/modules/edge/keys/ and consumed by
Terraform. The private key is written to .secrets/ (gitignored) and must be
stored in SSM Parameter Store; it never enters Terraform state or the repo.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ROOT = Path(__file__).resolve().parents[3]
PRIVATE = ROOT / ".secrets" / "cloudfront_private_key.pem"
PUBLIC = ROOT / "infra" / "modules" / "edge" / "keys" / "cloudfront_public.pem"


def main() -> None:
    if PRIVATE.exists():
        print(f"Private key already exists: {PRIVATE}")
        print("Refusing to overwrite it. Delete it manually to rotate.")
        return

    PRIVATE.parent.mkdir(parents=True, exist_ok=True)
    PUBLIC.parent.mkdir(parents=True, exist_ok=True)

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )

    PRIVATE.write_bytes(private_pem)
    PUBLIC.write_bytes(public_pem)
    os.chmod(PRIVATE, stat.S_IRUSR | stat.S_IWUSR)

    print(f"Wrote {PRIVATE} (keep it secret)")
    print(f"Wrote {PUBLIC} (commit it)")
    print("Upload the private key with scripts/deploy/bootstrap/upload-secrets.ps1")


if __name__ == "__main__":
    main()
