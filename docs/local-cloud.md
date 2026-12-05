# Local Docker stack

Run the complete imgopt flow on a laptop with no AWS account and no cloud spend.
The stack emulates AWS with Floci and runs a CloudFront test double that executes
the real edge functions.

For the topology diagram, request sequence and resource inventory, see
[`architecture/local-stack.md`](architecture/local-stack.md). This page is the
practical runbook.

## What runs

```text
Browser
  http://localhost:8080
        |
        v
  edge (Node 22)  ── /api/* ──> api (FastAPI, :8000)
        |                         |
        | /files/*                | boto3
        v                         v
  Floci S3  <──────────────>  Floci :4566
  outputs                     S3 uploads/outputs/site
                              DynamoDB image + OCR jobs
                              SQS image + OCR jobs + DLQs
                              SSM parameters
                              Lambda image + OCR workers
                                   ^
  browser ── presigned POST ───────┘
  S3 uploads ── ObjectCreated ──> SQS (image) ──> image Lambda
  S3 ocr/uploads ── ObjectCreated ──> SQS (OCR) ──> OCR Lambda
```

- **Floci 2.6.0** emulates S3, SQS, DynamoDB, SSM, IAM and Lambda.
- **edge** serves the Astro build, proxies the API, validates CloudFront signed
  URLs and runs `infra/modules/edge/router.js` and `files.js` in a VM.
- **api** is the real FastAPI application with `IMGOPT_APP_PROFILE=aws`, pointed
  at Floci. It uses the real DynamoDB repository, S3 presigner and SSM signer.
- **provision** creates the buckets, table, queues, keys, parameters, site
  upload, Lambda and event source mapping. It is idempotent.
- **worker** is the real Rust Lambda, built for Linux `x86_64` with musl.

## Prerequisites

- Docker Desktop with a running Linux engine. The Lambda feature needs the
  Docker socket; Docker Desktop exposes it at `/var/run/docker.sock`.
- Node 24 and pnpm 11 for the Astro build.
- No Rust toolchain and no Python toolchain on the host: the worker, API and
  provisioning all build in Docker.
- Windows PowerShell 7 is recommended on Windows.

Check Docker before starting:

```powershell
docker info
```

## First run

```powershell
cd C:\Users\edwin\code\imgopt
Copy-Item .env.local.example .env.local
.\scripts\local\up.ps1
```

`up.ps1` builds the web, builds `build/worker.zip` and `build/ocr.zip` in
Docker, starts Floci, the API and the edge, then runs the provisioning
one-shot. The first run takes longer because Floci and the Rust builds download
and compile dependencies. The OCR build also needs `.local/ocr-models`; the
script downloads the pinned PP-OCRv6 set once if it is missing.

Open <http://localhost:8080>. The root redirects to `/es/` or `/en/` based on
`Accept-Language`. The home is the tool hub; `/es/optimize/` and `/es/ocr/` are
the focused tool pages.

On macOS or Linux:

```bash
cp .env.local.example .env.local
./scripts/local/up.sh
```

## Day-to-day commands

```powershell
# Logs
docker compose logs -f edge api floci

# Health, version and resource check
.\scripts\local\check.ps1

# Stop containers, keep Floci data
.\scripts\local\down.ps1

# Stop and delete Floci state (asks for confirmation)
.\scripts\local\down.ps1 -Volumes

# Rebuild everything and regenerate local keys
.\scripts\local\reset.ps1

# Rebuild only the worker
.\scripts\local\build-worker.ps1

# Rebuild only the OCR Lambda
.\scripts\local\build-ocr.ps1

# Start without rebuilding the workers or web
.\scripts\local\up.ps1 -SkipWorker -SkipOcr -SkipWeb
```

On bash, the equivalents are `scripts/local/down.sh`, `build-worker.sh` and
`up.sh`.

## Endpoints

| URL | Purpose |
|---|---|
| `http://localhost:8080` | Edge, site, API proxy and signed downloads |
| `http://localhost:8080/api/v1/*` | FastAPI through the edge (image and OCR routes) |
| `http://localhost:8080/files/outputs/...` | Signed CloudFront-style download |
| `http://localhost:8080/healthz` | Edge → API readiness |
| `http://localhost:4566` | Floci AWS API |
| `http://localhost:4566/_floci/health` | Floci health and version |

The API container is not published to the host. Only the edge (`8080`) and Floci
(`4566`) bind to loopback.

## Local credentials and keys

- AWS access key: `floci`; secret: `floci`. These are the seeded deployer
  credentials inside Floci. Never put real credentials in `.env.local`.
- The CloudFront key pair is generated in `.local/keys/` and written to SSM at
  `/imgopt/local/cloudfront/private_key`. The public key is mounted read-only in
  the edge.
- The production key in `.secrets/cloudfront_private_key.pem` is never used.
- `.env.local`, `.local/` and `build/` are gitignored.

## Turning Turnstile off

The local API uses `IMGOPT_CAPTCHA=fake`, so any non-empty token passes. The
browser normally still loads the Turnstile widget, which needs internet access.
`.env.local.example` sets `PUBLIC_TURNSTILE_DISABLED=true`, so the island sends
a fixed local token and skips the widget. Use the real test keys and remove that
flag if you want to exercise the widget itself.

## Tests and manual checks

Unit and component tests do not need Docker:

```powershell
# API
cd apps/api
uv run pytest -q
uv run pytest -m unit
uv run ruff check src tests ../../scripts/local/provision.py

# Web
pnpm --filter "@imgopt/web" test
pnpm --filter "@imgopt/web" check

# Edge
pnpm test:edge
```

The full taxonomy, marker meanings and CI stages are in
[`testing.md`](testing.md).

End-to-end checks against the running stack:

- Automated: `pnpm test:e2e` runs the browser upload and signed-URL journeys,
  including the OCR page. Rebuild `build/worker.zip` / `build/ocr.zip` and
  re-run provisioning after any worker change; the prerequisites are listed in
  [`testing.md`](testing.md).
- OCR without a browser:
  `python scripts/local/ocr_e2e.py --file <pdf-or-image>` uploads through the
  API, waits for the OCR Lambda and downloads both artifacts.
- Manual:

1. Upload a JPEG or PNG from the browser; the job moves from `pending_upload`
   to `processing` and then `succeeded`.
2. Download each variant. The JPEG should be smaller than the original and all
   three downloads should return bytes.
3. Request a download URL, change one character of `Signature`, and confirm 403
   with `x-imgopt-error`.
4. Wait for the signed URL to expire (or generate one with a past date) and
   confirm 403 `policy_rejected`.
5. Send the same SQS event twice and confirm the worker's conditional claim or
   the finished-job check does not produce two sets of outputs.
6. Upload a corrupt image and confirm the job fails permanently with
   `unsupported_image`; permanent errors are not retried.
7. For the DLQ, use a transient failure: delete the uploaded object before the
   worker reads it (or send an SQS event for a missing key). After three receives
   the message lands in `imgopt-jobs-dlq-local` and the job is marked failed.
8. OCR: open `/es/ocr/`, upload a PDF or image, wait for `succeeded`, copy the
   extracted text, and download both Markdown and JSON.
9. Request
   `/api/v1/ocr/jobs/00000000-0000-4000-8000-000000000000/text` and confirm
   `410`; the route must not leak another job's text.

## Troubleshooting

**`failed to connect to the docker API`**
Start Docker Desktop and wait for `docker info` to report a Linux server.

**Floci is healthy but Lambda invocations time out**
Check that the Docker socket is mounted and that
`FLOCI_SERVICES_LAMBDA_DOCKER_NETWORK=imgopt-local` matches the Compose network.
The first invocation pulls the Lambda runtime image and can take a minute.

**The browser upload fails with CORS**
The uploads bucket CORS and Floci's global origin allow-list must both include
`http://localhost:8080`. `provision.py` sets both; re-run it after changing the
edge port.

**The site loads but `/api` returns 502**
Check `docker compose logs api`. The edge proxies to `http://api:8000`; the API
healthcheck must be green.

**Downloads return 403 `invalid_signature`**
The edge and the API must use the same key pair. Re-run provisioning to regenerate
`.local/keys` and restart the edge. The API caches the SSM parameter, so restart
the API container after rotating the key.

**Port 8080 or 4566 is already in use**
Change the host side of the mapping in `compose.yaml` and the matching
`PUBLIC_API_BASE_URL` / `PUBLIC_S3_ORIGIN` in `.env.local`. The API's
`IMGOPT_CLOUDFRONT_BASE_URL` and `IMGOPT_S3_PUBLIC_ENDPOINT` must match.

## Terraform parity (M2)

`infra/local` applies the same `jobs`, `keys` and `worker` modules against Floci.
It is optional for the browser flow, but it verifies that the Terraform
resources can be created, updated and destroyed locally. OCR is provisioned by
`provision.py`; `infra/local` does not include the OCR module yet. The topology
is in [`architecture/local-stack.md`](architecture/local-stack.md).

Terraform 1.10+ must be on `PATH`. On Windows install it with
`winget install --id Hashicorp.Terraform -e`; on macOS use
`brew install terraform`. The worker and `.local/keys/public.pem` must exist;
`up.ps1` creates both.

For parity against the running stack, use a separate environment name so the
`imgopt-*-tf` resources do not collide with `imgopt-*-local`:

```powershell
terraform -chdir=infra/local init
terraform -chdir=infra/local apply -auto-approve -var environment=tf
terraform -chdir=infra/local plan -detailed-exitcode -var environment=tf
terraform -chdir=infra/local destroy -auto-approve -var environment=tf
```

The local module sets `force_destroy = true` on the uploads and outputs buckets,
so `destroy` also removes their objects. Production environments keep the
module default `force_destroy = false`.

The provider is pinned to AWS `~> 5.100`: provider 6.23+ reads S3 bucket tags
through S3 Control, and the SDK's account-ID host prefix cannot reach Floci.
The local stack has no Cloudflare provider, ACM, Route 53 or remote state.

Use either `scripts/local/provision.py` or `infra/local` for a given Floci
state. They manage the same resource names; `up.ps1` uses provisioning. To let
Terraform own the default `local` resources, start clean, build the worker,
generate keys with
`docker compose --profile tools run --rm --build provision --keys-only`, apply
Terraform, then run `provision.py --skip-worker` to add the site bucket and SSM
parameters. Do not run a full `provision.py` before the first Terraform apply on
the same state.

## Verification record (2026-11-30)

The stack was exercised on Windows 11 with Docker Desktop 29.6.1 and Floci 2.6.0:

- Provisioned flow: a 289,252 B PNG became a 180,679 B optimized PNG, a 59,811 B
  AVIF and a 22,708 B thumbnail; all three downloads matched their reported sizes.
- A valid signed URL returned 200; a tampered or expired URL returned 403 with
  `x-imgopt-error`.
- Duplicate delivery of the same S3 event was skipped after the job succeeded.
- A missing object retried to the DLQ after three receives and marked the job
  failed with `s3_get_failed`. A corrupt image failed permanently with
  `unsupported_image`.
- Terraform `infra/local` created 24 resources, a second plan reported no changes,
  and a real PNG upload succeeded against those Terraform-created resources.
- A 4000×3000 JPEG took 12.0 s of worker time (11.8 s decoding/validating), with
  the phases and output sizes recorded in
  [`phase-0-spikes.md`](phase-0-spikes.md).

### OCR verification (2026-12-05)

- The OCR page uploaded the fixture PDF through the real local
  edge/API/S3/SQS/Lambda path and downloaded Markdown and JSON.
- `GET /api/v1/ocr/jobs/{id}/text` returned the full 5,297-character Markdown;
  a missing job returned `410`.
- Playwright passed 3/3: OCR, image upload and signed URLs.
- The dev deploy applied the OCR Terraform and passed the smoke test. No real OCR
  job has run against AWS yet.

## What is not simulated

- CloudFront Functions run in a full Node VM, not the restricted CloudFront
  runtime.
- CloudFront caching, OAC, TLS, ACM, Route 53 and the Cloudflare edge.
- Cloudflare's rate-limit rule and a real Turnstile secret.
- Real Lambda cold starts and arm64 performance.
- OCR model/PDFium behavior and cold starts on AWS.
- CloudWatch alarms and budget alerts.
- IAM policy enforcement beyond Floci's optional checks.

Run the phase 0 spikes in [`phase-0-spikes.md`](phase-0-spikes.md) against real
AWS before the first production release.
