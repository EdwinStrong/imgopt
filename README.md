<div align="center">
<img src="apps/web/public/favicon.svg" width="44" height="44" alt="" />
<h1>imgopt</h1>
<p><strong>Text from your PDFs and scans. Lighter images for the web.</strong></p>
<p>Upload a PDF or scan and get Markdown and JSON. An image becomes an
optimized JPEG, an AVIF and a 480 px thumbnail. Both pipelines keep your files
private and are built for low-cost AWS infrastructure.</p>
<p><sub>No account · No watermark · OCR stays in-house</sub></p>
<br />
<p><a href="https://imgopt-dev.edwinpacheco.me/en/ocr/"><strong>Try OCR (dev preview)</strong></a> &nbsp;·&nbsp;
<a href="https://imgopt-dev.edwinpacheco.me/en/optimize/">Try the optimizer</a> &nbsp;·&nbsp;
<a href="#local-development">Run locally</a> &nbsp;·&nbsp;
<a href="ARCHITECTURE.md">Architecture</a></p>
<p><sub>
<img src="docs/stack/astro.svg" width="18" height="18" alt="" /> Astro &nbsp;·&nbsp;
<img src="docs/stack/fastapi.svg" width="18" height="18" alt="" /> FastAPI &nbsp;·&nbsp;
<img src="docs/stack/rust.svg" width="18" height="18" alt="" /> Rust &nbsp;·&nbsp;
<img src="docs/stack/aws.svg" width="18" height="18" alt="" /> AWS
</sub></p>
</div>

![Upload an image, compare the AVIF with the original, and download the variants](docs/architecture/imgopt-optimizer.gif)

*594 KB JPEG in. 290 KB AVIF out. 51% smaller at full size.*

## What you get

- **Markdown and JSON from PDFs and scans.** OCR returns Markdown to read and
  JSON to process, with the page count and a two-decimal confidence score. PDF
  pages with a text layer skip the model.
- **Three web-ready image sizes from one upload.** An optimized JPEG, an AVIF
  and a 480 px thumbnail, each with its own dimensions, weight and savings.
- **Proof before you download.** Drag the divider to compare the original with
  the AVIF. The full-size reduction shows above the image.
- **Private by default, no account needed.** Upload, wait, download. Files stay
  in private S3 buckets, download links are signed URLs, and OCR runs a bundled
  PP-OCRv6 small model inside the OCR Lambda.

## Built for the workload

The workload is short, bursty and CPU-heavy. The Rust workers, the 20-page OCR
cap and Lambda timeouts keep each job bounded.

Each choice follows from that fit:

- **No API Gateway.** One less layer to run: CloudFront fronts a private Lambda
  Function URL through origin access control (OAC).
- **Polling, not WebSockets.** Image jobs finish in seconds; the 20-page OCR
  benchmark takes about a minute. A 1–5 s backoff loop fits better than a
  socket held open per client, with no reconnection state to manage.
- **No idle infrastructure.** The workload is stateless and bursty, so nothing
  stays warm: no NAT gateway, RDS, ECR, Secrets Manager or provisioned
  concurrency.
- **Short retention.** A one-shot conversion: uploads expire after 1 day,
  outputs after 2 days and logs after 7 days.

That shape also keeps the bill low. The image optimizer targets 0–2 USD a month
for up to 10,000 jobs. At 200 twenty-page OCR jobs a month, OCR is budgeted at
34 to 39% of the 400,000 GB-s Lambda allowance; the ceiling is about 596 OCR
jobs. A 5 USD budget sends alerts at 50, 80 and 100%.

The OCR figures are local measurements checked against AWS's published limits.
See the [OCR cost envelope](docs/ocr.md#cost-envelope-and-free-tier-guardrails)
for the model.

## See it work

OCR runs in the dev preview for now.

![OCR result with English extracted text and 99.14% confidence](docs/architecture/imgopt-ocr.png)

*OCR returns Markdown and JSON. A one-page English scan scored 99.14%
confidence.*

![Optimizer result with a before/after comparison and the size reduction](docs/architecture/imgopt-optimizer-result.jpg)

*The optimized JPEG, AVIF and 480 px thumbnail come from one upload. The
thumbnail is 38 KB.*

## Where your file goes

Your file never passes through the API. It goes straight to a private bucket.

1. **Upload.** The API issues an upload ticket that expires in 10 minutes. The file
   goes straight to private storage.
2. **Process.** A queue hands each job to a Rust Lambda, so the API returns
   before the image work starts. For OCR, PP-OCRv6 small runs inside its own
   OCR worker, so no third-party OCR service sees the document.
3. **Download.** The page polls with a token scoped to that job. Each download
   uses a signed URL that expires after 10 minutes; the bucket stays private.

```mermaid
flowchart LR
  B[Browser] -->|presigned upload| U[(S3 uploads)]
  B -->|job status| A[FastAPI]
  U -->|event| Q[SQS]
  Q --> W[Rust workers]
  W --> O[(S3 outputs)]
  O -->|signed URL| B
```

<details>
<summary>Full AWS deployment diagram</summary>

![AWS architecture](docs/architecture/imgopt-aws.png)

</details>

## API

Base path `/api/v1`, same-origin in production. Creating a job returns a
job-scoped access token; every job read sends it in `X-Imgopt-Job-Token`.
Errors are RFC 9457 `application/problem+json`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/uploads` | Create an image job and a presigned POST |
| `GET` | `/jobs/{id}` | Job status, progress and variants |
| `GET` | `/jobs/{id}/download/{variant}` | Short-lived signed download URL |
| `POST` | `/ocr/uploads` | Create an OCR job and a presigned POST |
| `GET` | `/ocr/jobs/{id}` | OCR status, stage, progress and artifacts |
| `GET` | `/ocr/jobs/{id}/text` | Extracted Markdown for the copy panel |

The full contract is [`packages/contracts/openapi.json`](packages/contracts/openapi.json);
the web types are generated from it. A missing or invalid token returns `403`
with `job_token_invalid`. Business errors avoid `404` so CloudFront's custom 404
page cannot mask a response.

## Local development

Prerequisites: Node 24, pnpm 11, uv 0.13.9+ and Python 3.12+. AWS and Rust are
only needed for the deployed paths.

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
optimizer or `/en/ocr/` for OCR. The Spanish pages are under `/es/`.

The `local` profile uses in-memory jobs and disk storage, so an upload stops at
`processing`. Use the Docker stack for the full flow; OCR needs Docker or a dev
deployment. The browser flow uses Cloudflare's always-pass test keys from
`.env.example`.

## Full local stack with Docker

`compose.yaml` runs the full flow without AWS: Floci emulates S3, SQS, DynamoDB,
SSM and Lambda, a Node edge validates signed URLs, and the image and OCR workers
run as real `provided.al2023` Lambdas.

```powershell
Copy-Item .env.local.example .env.local
.\scripts\local\up.ps1
```

Open `http://localhost:8080/en/` for the English hub, `/en/optimize/` for the
optimizer or `/en/ocr/` for OCR. See
[`docs/local-cloud.md`](docs/local-cloud.md) for the runbook, tests and fidelity
limits.

## Deploy

Merging to `main` runs `Deploy dev`; production ships from a `v*` GitHub Release.
Full steps: [`infra/README.md`](infra/README.md).

## Security

Private buckets, OAC, closed presigned POST, HMAC job tokens, 10-minute signed
URLs, Turnstile fail-closed, CSP/HSTS and no PII in logs. OCR artifacts are
private too. See [`SECURITY.md`](SECURITY.md) and
[`ARCHITECTURE.md` section 8](ARCHITECTURE.md#8-security-and-trust-boundaries).

## Documentation

- [Architecture map](ARCHITECTURE.md)
- [Architecture diagram and scope](docs/architecture/README.md)
- [Software architecture](docs/architecture/imgopt-software.md)
- [OCR pipeline](docs/ocr.md)
- [Local Docker stack](docs/local-cloud.md)
- [Image quality envelope](docs/architecture/image-quality.md)
- [Testing strategy](docs/testing.md)
- [ADRs](docs/adr/README.md)
- [Runbooks](docs/runbooks/README.md)
- [Infrastructure guide](infra/README.md)

## License

MIT. The brand and the architecture diagram are not part of the code license.
PP-OCRv6, PDFium, ONNX Runtime and the other OCR dependencies keep their own
licenses; the third-party notice is tracked in [`docs/ocr.md`](docs/ocr.md).
