# Rotate the CloudFront signing key

1. Generate a new pair in a safe place (the script refuses to overwrite):

   ```bash
   mv .secrets/cloudfront_private_key.pem .secrets/cloudfront_private_key.old.pem
   uv run --project apps/api python scripts/deploy/bootstrap/cloudfront-key.py
   ```

2. Store the new private key in SSM before applying Terraform:

   ```powershell
   . .\scripts\dev\load-env.ps1
   .\scripts\deploy\bootstrap\upload-secrets.ps1 -Environment prod
   ```

3. Apply the environment. Terraform creates a new `aws_cloudfront_public_key`
   and key group; the API reads the new key pair id from its environment.

4. Verify a download. Old signed URLs stop working when the old key leaves the
   key group; the API signs with the new id immediately.

5. Delete the old private key file and remove it from SSM only after the deploy
   succeeds. Never commit a private key; the public pem is the only key material
   in the repository.
