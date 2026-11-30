# Turnstile down

The API fails closed: if `siteverify` times out, returns 5xx or an unreadable
body, the request gets `503 captcha_unavailable`.

1. Check Cloudflare status and the widget configuration:

   ```bash
   terraform -chdir=infra/envs/prod output turnstile_site_key
   ```

2. Check that the SSM parameter exists and is readable by the API role:

   ```bash
   aws ssm get-parameter --name /imgopt/prod/turnstile/secret --with-decryption --query Parameter.Name
   ```

3. Check the API logs for `captcha_unavailable`; the logs contain no token.

4. If Cloudflare is healthy but the secret rotated, update the widget in
   Cloudflare or re-apply the `dns` module, then verify with a fresh browser
   session. Tokens are single-use and expire after 5 minutes.

5. Do not add a bypass in production. If the outage is prolonged, deploy the
   documented fallback (Cloudflare-only rate limit) as an explicit ADR change,
   not an environment variable hidden in the Lambda console.
