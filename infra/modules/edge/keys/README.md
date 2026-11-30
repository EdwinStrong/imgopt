# CloudFront signing keys

`cloudfront_public.pem` is the public half of the key pair used by the API to
sign download URLs. It is safe to commit and Terraform reads it to create the
CloudFront public key and key group.

The private key lives in `.secrets/cloudfront_private_key.pem` (gitignored) and
must be stored in SSM at `/imgopt/<env>/cloudfront/private_key`. Generate or
rotate it with:

```bash
uv run --project apps/api python scripts/deploy/bootstrap/cloudfront-key.py
```

Never commit the private key or paste it into Terraform variables. Rotate it with
[the runbook](../../../docs/runbooks/rotate-cloudfront-key.md).
