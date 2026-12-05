# imgopt

**Lighter images for the web. Text from your documents.**

One image becomes an optimized JPEG, an AVIF and a 480 px thumbnail. A PDF, PNG
or JPEG becomes Markdown to read and JSON to process. Upload without an account.
Images are never watermarked, and your files are deleted automatically within
72 hours at most.

[Try the dev preview](https://imgopt-dev.edwinpacheco.me/en/optimize/) ·
[Run it locally](#local-development) ·
[Architecture](ARCHITECTURE.md)

![Upload an image, compare the AVIF with the original, and download the variants](docs/architecture/imgopt-optimizer.gif)

*Upload, process, compare and download. The example goes from a 594 KB JPEG to a
290 KB AVIF, 51% smaller at full size.*

## What you get

- **Three web-ready sizes from one upload.** An optimized JPEG, an AVIF and a
  480 px thumbnail, each with its own dimensions, weight and savings.
- **Proof before you download.** Drag the divider to compare the original with
  the AVIF; the full-size reduction is shown above the image.
- **Text you can use.** OCR returns Markdown to read and JSON to process, with
  the page count and the confidence of the recognition.
- **No account, no watermark.** Upload, wait, download. No sign-up, no email and
  no branding added to your images.
- **Private by default.** Uploads and outputs live in private S3 buckets.
  Downloads use signed URLs that expire after 10 minutes, and files are deleted
  automatically within 72 hours at most.
- **OCR stays on imgopt's infrastructure.** Recognition runs on imgopt's own AWS
  stack with an open model, so no external OCR provider receives the document.

## See it work

![Optimizer result with a before/after comparison and the size reduction](docs/architecture/imgopt-optimizer-result.jpg)

*The optimizer returns all three variants. This example goes from 594 KB to a
290 KB AVIF at full size, plus a 38 KB thumbnail.*

![OCR result with English extracted text and 99.14% confidence](docs/architecture/imgopt-ocr.png)

*OCR returns Markdown and JSON. This one-page English scan scored 99.14%
confidence.*

[Try OCR in the dev preview →](https://imgopt-dev.edwinpacheco.me/en/ocr/)

## Why imgopt

Most image tools ask for an account, add a watermark or send your documents to
a third-party OCR API. imgopt does none of that.

- The optimizer and both workers run on imgopt's own AWS infrastructure.
- OCR uses an open recognition model that imgopt runs itself, not an external
  OCR provider.
- Files are private and temporary: no account, no contact details and no history
  tied to your identity.
- The source is open on [GitHub](https://github.com/EdwinStrong/imgopt). The
  architecture decisions and the full runtime map are in
  [`ARCHITECTURE.md`](ARCHITECTURE.md).

## How it works

1. **Upload.** The browser asks the API for a presigned POST and uploads the file
   directly to a private S3 bucket.
2. **Process.** S3 emits an event to SQS. A Rust Lambda claims the job and writes
   the image variants or OCR artifacts to a private outputs bucket.
3. **Download.** The page polls the job, then downloads through short-lived
   signed URLs. OCR text is read through the API with the job's access token.

```mermaid
flowchart LR
  B[Browser] -->|presigned upload| U[(S3 uploads)]
  B -->|job status| A[FastAPI]
  U -->|event| Q[SQS]
  Q --> W[Rust workers]
  W --> O[(S3 outputs)]
  O -->|signed URL| B
```

Cloudflare and CloudFront sit in front of the site and API. The full AWS
deployment view is in [`docs/architecture/`](docs/architecture/README.md); the
code map and invariants are in [`ARCHITECTURE.md`](ARCHITECTURE.md).

<details>
<summary>Full AWS deployment diagram</summary>

![AWS architecture](docs/architecture/imgopt-aws.png)

</details>

**Status:** the optimizer and OCR are running in the dev preview. Production
follows tagged releases; OCR is not enabled there yet. See
[`docs/ocr.md`](docs/ocr.md).

## Stack

<p>
  <img src="docs/stack/astro.svg" width="16" height="16" alt="" /> Astro &nbsp;·&nbsp;
  <img src="docs/stack/react.svg" width="16" height="16" alt="" /> React &nbsp;·&nbsp;
  <img src="docs/stack/typescript.svg" width="16" height="16" alt="" /> TypeScript &nbsp;·&nbsp;
  <img src="docs/stack/tailwindcss.svg" width="16" height="16" alt="" /> Tailwind CSS &nbsp;·&nbsp;
  <img src="docs/stack/python.svg" width="16" height="16" alt="" /> Python &nbsp;·&nbsp;
  <img src="docs/stack/fastapi.svg" width="16" height="16" alt="" /> FastAPI &nbsp;·&nbsp;
  <img src="docs/stack/rust.svg" width="16" height="16" alt="" /> Rust &nbsp;·&nbsp;
  <img src="docs/stack/aws.svg" width="16" height="16" alt="" /> AWS &nbsp;·&nbsp;
  <img src="docs/stack/terraform.svg" width="16" height="16" alt="" /> Terraform &nbsp;·&nbsp;
  <img src="docs/stack/docker.svg" width="16" height="16" alt="" /> Docker
</p>

TypeScript and Astro for the site, Python and FastAPI for the API, Rust for the
image and OCR workers, Terraform for the infrastructure. The site is a static
Astro build with two React islands; the workers run as Lambdas on
`provided.al2023`.

Full runtime map: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Repository layout

```text
apps/web/            Astro site and the React optimizer/OCR islands
apps/api/            FastAPI app, hexagonal layers and tests
services/worker/     Rust workspace: image pipeline, OCR crates and Lambdas
packages/contracts/  OpenAPI, enums, JSON Schema and fixtures
infra/               Terraform bootstrap, modules and dev/prod environments
docs/                ADRs, runbooks, spikes, OCR notes and architecture diagrams
scripts/             Build, deploy, diagram and bootstrap helpers
```

## API

Base path `/api/v1`, same-origin in production. Creating a job returns a
job-scoped access token; every job read sends it in `X-Imgopt-Job-Token`.
Errors are RFC 9457 `application/problem+json`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/uploads` | Validate, verify Turnstile, rate limit, create job + presigned POST |
| `GET` | `/jobs/{id}` | Job status, progress, variants |
| `GET` | `/jobs/{id}/download/{variant}` | Short-lived CloudFront signed URL |
| `POST` | `/ocr/uploads` | Validate PDF/PNG/JPEG, create OCR job + presigned POST |
| `GET` | `/ocr/jobs/{id}` | OCR status, stage, progress, artifacts |
| `GET` | `/ocr/jobs/{id}/text` | Extracted Markdown for the copy panel |
| `GET` | `/ocr/jobs/{id}/download/{artifact}` | Short-lived Markdown or JSON URL |
| `GET` | `/config` | Public image limits and variant list |
| `GET` | `/ocr/config` | Public OCR limits and model preset |
| `GET` | `/healthz` | Readiness check |

The committed contract is [`packages/contracts/openapi.json`](packages/contracts/openapi.json);
the web types are generated from it. Job reads require
`X-Imgopt-Job-Token`; a missing or invalid token returns `403` with
`job_token_invalid`. Business errors use `410`, `409`, `429`, `413`, `415` and
`503` instead of `404` so CloudFront's custom 404 page cannot mask an API
response. OCR routes are always registered. The OCR queue, worker and table
exist only where `enable_ocr` is enabled, so production has no OCR backend
today.

## Local development

Prerequisites: Node 24, pnpm 11, uv and Python 3.12+. AWS and Rust are only
needed for the deployed paths.

```bash
cp .env.example .env
source scripts/dev/load-env.sh        # PowerShell: . .\scripts\dev\load-env.ps1
uv sync --project apps/api
pnpm install
```

Run the API and the site in two terminals:

```bash
# terminal 1
cd apps/api
uv run uvicorn imgopt.adapters.inbound.http.app:create_app --factory --reload --port 8000

# terminal 2
pnpm dev
```

Open `http://localhost:4321/en/` for the English hub, `/en/optimize/` for the
optimizer or `/en/ocr/` for OCR. The Spanish pages are under `/es/`. The `local`
API profile uses in-memory jobs and disk storage; an upload reaches `processing`
because the in-process profile does not run the Rust worker. Use the Docker stack
below for the complete flow, or a dev deployment. OCR needs the Docker stack or a
dev deployment too: the API validates and queues the job, but the OCR Lambda is
not part of the uvicorn process. You can also exercise the imaging pipeline
directly:

```bash
cd services/worker
cargo run --release -p imgopt-cli -- process --input photo.jpg --out /tmp/imgopt
```

The local browser flow uses Cloudflare's official always-pass Turnstile test keys
from `.env.example`.

## Full local stack with Docker

The two-terminal setup above stops at `processing` because it does not run the
Rust worker. `compose.yaml` runs the whole flow without AWS: Floci emulates S3,
SQS, DynamoDB, SSM and Lambda, a Node edge executes the real CloudFront functions
and validates signed URLs, and both the image and OCR workers run as real
`provided.al2023` Lambdas.

```powershell
Copy-Item .env.local.example .env.local
.\scripts\local\up.ps1
```

Open `http://localhost:8080/en/` for the English hub, `/en/optimize/` for the
optimizer or `/en/ocr/` for OCR. The Spanish pages are under `/es/`. The first
run builds the web app, both workers and the API image, so it takes longer. See
[`docs/architecture/local-stack.md`](docs/architecture/local-stack.md) for the
topology diagram and resource map, [`docs/local-cloud.md`](docs/local-cloud.md)
for commands, tests, troubleshooting and fidelity limits, and
[`docs/ocr.md`](docs/ocr.md) for the OCR pipeline and models.

## Deploy

1. Apply `infra/bootstrap` once and copy the role ARNs into GitHub variables.
2. Generate the CloudFront key pair and upload the private key to SSM.
3. Add the Cloudflare API token, account id and zone id as GitHub secrets.
4. Merge the pull request into `main`; the `Deploy dev` workflow runs
   automatically. To ship production, publish a GitHub Release with a `v*` tag
   from `main`. `workflow_dispatch` remains available for manual redeploys.

Detailed steps, including the Cloudflare token scopes and the artifact build, are
in [`infra/README.md`](infra/README.md).

## Cost

The image optimizer target is **0–2 USD/month** up to 10,000 jobs. Guardrails:

- 5 USD AWS Budget with 50/80/100% alerts.
- S3 lifecycle: uploads 1 day, outputs 2 days; logs 7 days. Expiry rounds to
  midnight UTC, so the legal maximum is 72 hours.
- No API Gateway, WAF, NAT Gateway, VPC, ECR, RDS or provisioned concurrency.
- CloudFront `PriceClass_100`.
- Cloudflare Free handles the edge rate limit and Turnstile.

At 50,000 jobs the estimate is roughly 6–12 USD/month; the budget is the hard
stop, not a promise of infinite free traffic. OCR is billed per GB-second and is
the dominant variable cost for scanned pages; see the OCR cost envelope in
[`docs/ocr.md`](docs/ocr.md).

## Security

Private buckets, OAC, a closed presigned POST policy, magic-byte validation,
Turnstile fail-closed, hashed rate-limit keys, 10-minute signed URLs, CSP with
hashes, HSTS, `nosniff`, no third-party fonts, and no PII in logs. OCR artifacts
are private too: the copy panel reads them through the API with the job access
token, and downloads use signed URLs. See [`SECURITY.md`](SECURITY.md).

## Documentation

- [Architecture map](ARCHITECTURE.md)
- [Architecture diagram and scope](docs/architecture/README.md)
- [Software architecture](docs/architecture/imgopt-software.md)
- [OCR pipeline](docs/ocr.md)
- [Local Docker stack](docs/local-cloud.md)
- [Local stack architecture](docs/architecture/local-stack.md)
- [Image quality envelope](docs/architecture/image-quality.md)
- [Testing strategy](docs/testing.md)
- [ADRs](docs/adr/README.md)
- [Runbooks](docs/runbooks/README.md)
- [Phase 0 spikes](docs/phase-0-spikes.md)
- [Infrastructure guide](infra/README.md)

## License

MIT. The brand and the architecture diagram are not part of the code license.
PP-OCRv6, PDFium, ONNX Runtime and the other OCR dependencies keep their own
licenses; the third-party notice is tracked in [`docs/ocr.md`](docs/ocr.md).
