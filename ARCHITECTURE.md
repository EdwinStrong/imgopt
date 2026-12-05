# Architecture map

Last reviewed: 2026-12-05.

This page is the entry point for anyone who changes imgopt. It names the
modules, the runtimes, the rules the code relies on, and where each deep topic
lives. It does not repeat detail that changes often. When this page and the code
disagree, trust the code, then the tests, then the config. Then fix this page.

## 1. What imgopt is

imgopt is a serverless system with two products. They share one edge, one API,
and private S3 buckets.

- **Image optimizer.** A JPEG or PNG becomes an optimized JPEG, an AVIF, and a
  480 px thumbnail.
- **OCR.** A PDF, PNG, or JPEG becomes Markdown and a JSON document. PDF pages
  with a text layer skip the OCR model.

No account is needed. Creating a job returns a job id and a job token. The token
is the only credential for reading that job. Uploaded and derived files are
deleted by S3 lifecycle rules (section 9).

## 2. Context and runtime

![AWS architecture](docs/architecture/imgopt-aws.png)

The drawing and its scope are in [docs/architecture/README.md](docs/architecture/README.md).

- **Browser.** Astro static pages with two React islands, one for the optimizer
  and one for OCR. The browser uploads straight to S3 with a presigned POST.
- **Cloudflare.** Proxy, the edge rate-limit rule, and Turnstile. It adds the
  origin header to `/api/*`.
- **CloudFront.** Three origins: the site bucket (`/*`), the API Lambda Function
  URL (`/api/*`), and the outputs bucket (`/files/*`). Origin access control
  (OAC) protects each origin.
- **FastAPI on Lambda.** Runs behind the AWS Lambda Web Adapter
  ([ADR 0002](docs/adr/0002-lambda-web-adapter.md)). It creates jobs, signs
  download URLs, and serves job state and OCR text.
- **S3.** Three private buckets: uploads, outputs, and site. Originals land in
  uploads. Derived files land in outputs.
- **SQS.** One queue per pipeline, each with a dead-letter queue (DLQ). The OCR
  queue exists only where OCR is deployed.
- **Rust Lambdas.** The image worker and the OCR worker. Both are SQS consumers.
  Neither serves HTTP.
- **DynamoDB.** One job table per pipeline. Both use TTL on `expiresAt`; the OCR
  table exists only where OCR is deployed.
- **SSM Parameter Store.** Holds the CloudFront private key, the Turnstile
  secret, the origin secret, and the job-token secret.

Local development runs the same flow in Docker Compose. Floci emulates the AWS
services, a Node edge stands in for CloudFront, and both workers run as real
`provided.al2023` Lambdas. See
[docs/architecture/local-stack.md](docs/architecture/local-stack.md).

## 3. Languages and runtimes

| Area | Language and runtime | Pinned in |
|---|---|---|
| Web (`apps/web`) | TypeScript 5.9, Astro 7, React 19, Tailwind CSS 4; Node 24 in CI; pnpm 11.20.0 | `apps/web/package.json`, root `package.json`, `.github/workflows/ci.yml` |
| API (`apps/api`) | Python 3.14 on Lambda arm64; `requires-python >=3.12`; CI runs Python 3.12 | `infra/modules/api/variables.tf`, `apps/api/pyproject.toml`, `.github/workflows/ci.yml` |
| Image worker (`services/worker`) | Rust 2024 edition, MSRV 1.85; Lambda `provided.al2023`, arm64 | `services/worker/Cargo.toml`, `infra/modules/worker` |
| OCR worker (`services/worker/crates/ocr*`) | Rust; Lambda `provided.al2023`, x86_64; release binary built in Amazon Linux 2023 | `infra/modules/ocr`, `docker/ocr/Dockerfile` |
| Infrastructure | Terraform `>= 1.10.0` with S3 native locking; CloudFront Functions `cloudfront-js-2.0` | `infra/*/providers.tf`, `infra/modules/edge/main.tf` |
| Local stack | Node 22 (Alpine) for the edge; Python 3.14 (slim) for the API and provisioning; Rust 1.98 and 1.100 build images | `docker/local/*/Dockerfile`, `docker/local/worker-build/Dockerfile`, `docker/local/ocr-build/Dockerfile` |

The pins disagree in three places: CI tests Python 3.12 while Lambda runs 3.14,
CI uses Node 24 while the local edge image uses Node 22, and the README asks for
Node 24 locally. Check the pin file for the job you touch.

## 4. Code map

| Path | What it owns | Change it when |
|---|---|---|
| `apps/web/src` | Astro pages (`pages/en`, `pages/es`), React islands (`components/OptimizerApp.tsx`, `OcrApp.tsx`), client logic in `lib/` | The UI or browser flow changes. Regenerate API types after a contract change with `pnpm --filter @imgopt/web types:api`. |
| `apps/api/src/imgopt/domain` | Job and OCR job entities, state transitions, value objects, errors, the job-token codec | A status or business rule changes. No framework imports. |
| `apps/api/src/imgopt/application` | Use cases (`create_upload`, `get_job`, `request_download`, the OCR equivalents, `get_ocr_text`) and `ports.py` | A flow changes, or a new outside dependency is needed. Add a port here. |
| `apps/api/src/imgopt/adapters/inbound/http` | FastAPI router, schemas, mapper, problem responses, origin and request-log middleware | A route or a response shape changes. |
| `apps/api/src/imgopt/adapters/outbound` | `aws/` (DynamoDB, S3, CloudFront signer, SSM, Turnstile, rate limiter) and `local/` (filesystem and in-memory adapters, fake captcha) | A driven system changes. |
| `apps/api/src/imgopt/bootstrap.py` | Composition root. Chooses the adapters for each profile and wires the handlers | A new adapter or use case needs wiring. |
| `apps/api/main.py` | Local entry point for uvicorn. Lambda starts the app factory through `run.sh`. | Rarely. |
| `apps/api/tests` | Pytest suites selected by marker: `unit`, `component`, `integration`, `contract` | Any API behavior changes. |
| `services/worker/crates/{domain,imaging,adapters,lambda,cli}` | Image job model, codecs, variants, S3 and DynamoDB adapters, the SQS Lambda handler, the local CLI | The image pipeline changes. |
| `services/worker/crates/{ocr-domain,ocr,ocr-cli,ocr-lambda}` | OCR schema and limits, PDF routing and recognition, the OCR CLI, the OCR Lambda handler | The OCR pipeline changes. |
| `packages/contracts` | `openapi.json`, `job.schema.json`, `enums.json`, and fixtures | Statuses, stages, variants, limits, or response shapes change. Change this first. |
| `infra` | `bootstrap/` (state bucket, OIDC roles, budget), `modules/` (api, worker, ocr, jobs, edge, dns, site, keys, observability), `envs/dev`, `envs/prod`, `local/` (Floci parity) | Infrastructure changes. See [infra/README.md](infra/README.md). |
| `scripts` | Builds (`build/`), deploy (`deploy/`), env loading (`dev/`), local stack (`local/`), OCR tooling (`ocr/`), diagrams (`diagrams/`) | Build, deploy, or local workflows change. |
| `docker` | Local images (`local/`) and the Amazon Linux 2023 OCR image (`ocr/`) | Local images or the native OCR libraries change. |
| `tests/e2e` | Playwright specs for the whole local path: upload, signed URL, OCR | A cross-service flow changes. |

## 5. Invariants and boundaries

- **Dependency direction.** `adapters` depends on `application`, and `application`
  depends on `domain`. `domain` and `application` import none of `fastapi`,
  `starlette`, `uvicorn`, `boto3`, `botocore`, `httpx`, or `aws_lambda_powertools`.
  The `layers` and `framework-free-core` contracts in
  [apps/api/.importlinter](apps/api/.importlinter) enforce this. CI runs `lint-imports`.
- **Composition root.** `apps/api/src/imgopt/bootstrap.py` is the only place that
  chooses concrete adapters. Tests replace them with fakes through the same ports
  in `application/ports.py`.
- **Contracts first.** `packages/contracts` defines the statuses, stages,
  variants, and limits. The API regenerates OpenAPI from code, and CI fails on
  drift. The web types come from the committed OpenAPI file.
- **The OCR worker is a consumer.** The API creates OCR jobs and reads the
  results. It never runs OCR in process. The worker reads `ocr/uploads/*` and
  writes `outputs/ocr/*`.
- **Private storage.** No bucket serves web content directly. Downloads go
  through a signed `/files/*` URL. The API reads OCR Markdown with its own IAM
  role.
- **Job token scope.** The job token is an HMAC-SHA256 over
  `v1.<job_id>.<expiry>`. It is bound to one job and expires with that job, 24
  hours by default. It grants reads of that one job and nothing else. It does not
  identify a user.
- **Upload ticket scope.** The presigned POST fixes the object key, the
  Content-Type, and the exact byte count. It expires after 600 seconds. It limits
  what a client can send. It does not prove the file is valid. The worker
  decodes the bytes and rejects what it cannot process.
- **Validate at trust boundaries.** Job creation checks the request, Turnstile
  and the origin header. Every job read checks the job token. The workers detect
  the format from the bytes, not from the file name or the Content-Type header.
- **Client address.** The API trusts only `CF-Connecting-IP` for the client
  address. A missing or malformed value returns `400 invalid_client_ip`.

## 6. Flows

The sequence diagrams in [docs/architecture/local-stack.md](docs/architecture/local-stack.md)
show the production path with the local stand-ins. Read them for the exact
order of calls.

### Optimizer

1. The browser calls `POST /api/v1/uploads`. Cloudflare applies the rate limit.
   The API verifies Turnstile server side and checks the origin header.
2. The API creates a `pending_upload` job and returns the job id, the job token,
   and a presigned POST.
3. The browser sends the file to the uploads bucket with that POST. This upload
   skips Cloudflare and CloudFront.
4. The S3 `ObjectCreated` event reaches SQS. The image worker claims the job,
   reads the original, writes the optimized JPEG, AVIF, and thumbnail to outputs,
   and marks the job `succeeded`.
5. The browser polls `GET /api/v1/jobs/{id}` with `X-Imgopt-Job-Token`. Once the
   job succeeds, it requests a download URL and loads the file from `/files/*`.

A corrupt image fails once with `unsupported_image`. A missing object is retried.
After three receives, the message moves to the DLQ and the job fails.

### OCR

1. `POST /api/v1/ocr/uploads` checks the type (PDF, PNG, JPEG) and the size. It
   creates an OCR job and returns a presigned POST for `ocr/uploads/{id}/original`.
2. The upload event goes to the OCR queue. The OCR worker claims the job and runs
   the pipeline in [docs/ocr.md](docs/ocr.md).
3. The worker writes `outputs/ocr/{id}/document.json` and
   `outputs/ocr/{id}/document.md`, then marks the job `succeeded`.
4. The copy panel reads `GET /api/v1/ocr/jobs/{id}/text`. Both downloads use the
   same signed `/files/*` path as the image variants.

### Download

The API signs a CloudFront URL with the private key from SSM. The URL expires
after 600 seconds. CloudFront serves the object from the outputs bucket through
OAC. Signed responses are not cached.

## 7. OCR

- **Engine.** PP-OCRv6 small is the default. Tiny is an optional, faster preset.
  Recognition runs through ONNX Runtime. Model files ship inside the OCR Lambda
  ZIP. The runtime never downloads a model.
- **PDF handling.** PDFium, through the `liteparse` crate, reads the text layer.
  Pages with usable text skip the model. Other pages render at 300 DPI and go to
  recognition.
- **Limits.** 25 MiB input, 20 pages, 300 DPI maximum, and 80 million pixels per
  image or rendered page. The constants are in
  `services/worker/crates/ocr-domain/src/lib.rs`.
- **Outputs.** `document.json` (schema version `1`, with per-page route, text,
  and Markdown) and `document.md` (one heading per page).
- **Runtime shape.** The Lambda runs on x86_64 with a 900 s timeout. The code
  default is five page workers, one ONNX thread each. Dev runs two workers at
  3,008 MB because of the account memory cap. See
  [infra/envs/dev/main.tf](infra/envs/dev/main.tf).
- **Status.** OCR is deployed to dev. Production has no OCR infrastructure today.
  The AWS performance gate, the production rollout, and the model licensing
  review are open. The open items are in [docs/ocr.md](docs/ocr.md).

## 8. Security and trust boundaries

| Control | How it works | Where |
|---|---|---|
| Turnstile | Server-side siteverify with hostname and action checks, a 3 s timeout, and a fail-closed result on errors | `apps/api/src/imgopt/adapters/outbound/aws/turnstile.py` |
| Origin check | Cloudflare adds `X-Imgopt-Origin-Auth` to `/api/*`. The CloudFront function and the API both check it. | `infra/modules/edge/origin_auth.js`, `apps/api/src/imgopt/adapters/inbound/http/origin_auth.py` |
| Job token | HMAC-SHA256, bound to the job id and its expiry. A bad token returns `403 job_token_invalid`. | `apps/api/src/imgopt/domain/job_token.py` |
| Signed downloads | CloudFront signed URLs (RSA-SHA1), 600 s, key in SSM | `apps/api/src/imgopt/adapters/outbound/aws/cloudfront_signer.py` |
| Closed uploads | Presigned POST pinned to the key, Content-Type, and exact size, valid for 600 s | `apps/api/src/imgopt/adapters/outbound/aws/s3_uploads.py` |
| Rate limits | Cloudflare: `/api/*` per IP, 30 requests per 10 s in the dev and prod defaults. App: 20 job creations per hour per client, and 1,200 reads per hour per job. Keys are SHA-256 hashes. | `infra/modules/dns/main.tf`, `apps/api/src/imgopt/config.py`, `apps/api/src/imgopt/adapters/outbound/aws/rate_limiter.py` |
| Error shape | RFC 9457 `application/problem+json`. Business errors avoid `404` so CloudFront's custom 404 page cannot hide them. | [SECURITY.md](SECURITY.md) |
| Logs | One line per request: request id, route template, status, and duration. No IP address, file name, body, or token. | `apps/api/src/imgopt/adapters/inbound/http/observability.py` |
| Storage | Private buckets, OAC, and lifecycle rules | `infra/modules/jobs/main.tf` |
| Secrets | SSM SecureString. The CloudFront private key never enters Terraform state. | [infra/README.md](infra/README.md) |
| Deploy access | GitHub OIDC. No long-lived AWS keys in GitHub. | `infra/bootstrap` |

The origin check covers `/api/*` only. Downloads and presigned uploads do not use
it. The accepted residual risks are in the [infra/README.md](infra/README.md)
table. The full policy is in [SECURITY.md](SECURITY.md).

## 9. Lifecycle and limits

| Item | Value | Source |
|---|---|---|
| Upload size | 25 MiB (26,214,400 bytes) | `apps/api/src/imgopt/config.py`, `ocr-domain` `MAX_BYTES`, `infra/envs/*/variables.tf` |
| Image input | 40 million pixels; longest side 12,000 px | `apps/api/src/imgopt/config.py`, `services/worker/crates/lambda/src/main.rs` |
| Image variants | Optimized JPEG, AVIF, 480 px thumbnail | `services/worker/crates/imaging/src/lib.rs` |
| OCR pages | 20 | `ocr-domain` `MAX_PAGES`, `config.py` `ocr_max_pages` |
| OCR DPI | 300 maximum and default | `ocr-domain` `MAX_DPI`, `DEFAULT_DPI` |
| OCR pixels | 80 million per image or rendered page | `ocr-domain` `MAX_IMAGE_PIXELS` |
| Job record | 24 h; DynamoDB TTL on `expiresAt`. The job token expires with the job. | `config.py` `job_ttl_hours`, `infra/modules/jobs/main.tf` |
| Upload ticket and download URL | 600 s each | `config.py` |
| S3 objects | Uploads and `ocr/uploads/` expire after 1 day. Outputs, including `outputs/ocr/`, expire after 2 days. | `infra/modules/jobs/main.tf` |
| Log retention | 7 days | `retention_in_days` in `infra/modules/{api,worker,ocr}/main.tf` |
| Lambda | API: 512 MB, arm64, 10 s. Image worker: 3,008 MB, arm64, 120 s. OCR: x86_64, 900 s. | `infra/modules/{api,worker,ocr}/main.tf` |
| Concurrency | No reserved concurrency by default (`-1`) | `infra/modules/*/variables.tf` |

The README gives 72 hours as the maximum file lifetime. That figure comes from
the S3 lifecycle schedule. AWS does not guarantee when lifecycle expiry runs, so
treat 72 hours as an upper bound, not a deletion deadline. After 24 hours the job
token expires, so the API stops serving a job even though its files may still
exist until the lifecycle deletes them.

## 10. Decisions and deeper reading

Each ADR records one decision. Statuses are all `Accepted`.

| # | Decision |
|---|---|
| [0001](docs/adr/0001-cloudfront-function-url-oac.md) | CloudFront OAC in front of a Lambda Function URL |
| [0002](docs/adr/0002-lambda-web-adapter.md) | Lambda Web Adapter instead of Mangum |
| [0003](docs/adr/0003-pure-rust-imaging.md) | Pure-Rust image pipeline, no libvips |
| [0004](docs/adr/0004-astro-static-one-island.md) | Static Astro with a single React island (the OCR island was added later) |
| [0005](docs/adr/0005-presigned-post.md) | Direct S3 upload with a presigned POST |
| [0006](docs/adr/0006-terraform-s3-native-locking.md) | Terraform state in S3 with native locking |
| [0007](docs/adr/0007-cloudflare-rate-limit-turnstile.md) | Cloudflare rate limit and Turnstile |
| [0008](docs/adr/0008-polling-instead-of-websockets.md) | Polling instead of WebSockets |
| [0009](docs/adr/0009-framework-free-application-layer.md) | Framework-free application layer |
| [0010](docs/adr/0010-single-cloudfront-distribution-tradeoffs.md) | One CloudFront distribution and its trade-offs |
| [0011](docs/adr/0011-local-aws-emulator-and-edge-test-double.md) | Floci and a Node edge test double for local development |
| [0012](docs/adr/0012-layered-testing-and-playwright-e2e.md) | Layered test taxonomy and Playwright E2E |

Deeper reading:

- [docs/architecture/README.md](docs/architecture/README.md): AWS diagram and scope
- [docs/architecture/imgopt-software.md](docs/architecture/imgopt-software.md):
  software view of the hexagonal layers
- [docs/architecture/local-stack.md](docs/architecture/local-stack.md): local
  Docker topology and sequences
- [docs/architecture/image-quality.md](docs/architecture/image-quality.md):
  encoder settings and quality envelope
- [docs/ocr.md](docs/ocr.md): OCR pipeline, limits, and open items
- [docs/testing.md](docs/testing.md): test taxonomy and CI stages
- [docs/runbooks/README.md](docs/runbooks/README.md): operational runbooks
- [SECURITY.md](SECURITY.md): security policy and design rules
- [infra/README.md](infra/README.md): apply order, secrets, and residual risks
- [CONTRIBUTING.md](CONTRIBUTING.md): checks before a pull request

## 11. Maintaining this file

Update this file in the same change when any of these change:

- a module boundary in `apps/api` or `services/worker`
- a runtime, language version, or Lambda architecture
- the shape of `packages/contracts`
- an invariant or trust control in section 5 or 8
- a limit in section 9

Prefer links to copied values. The values in sections 3 and 9 drift first, so
check them against the pin files and the constants before you edit anything else.
Update the "Last reviewed" date each time you review the page.
