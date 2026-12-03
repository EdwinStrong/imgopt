# imgopt

An iLovePDF-style image optimizer built as a portfolio-grade reference
implementation: static Astro frontend, hexagonal FastAPI API, a pure-Rust image
worker, and Terraform-managed serverless infrastructure behind Cloudflare.

Upload one image, watch the job progress, and download optimized JPEG, AVIF and a
480 px thumbnail. No account, no watermark, and the files disappear within 24
hours.

**Status:** v1 code complete in this repository. The AWS dev environment and
> the Phase 0 edge spikes still need to be run with real credentials; see
> [`docs/phase-0-spikes.md`](docs/phase-0-spikes.md).

![imgopt interface](docs/architecture/imgopt-home.png)

![AWS architecture](docs/architecture/imgopt-aws.png)

## How it works

1. Cloudflare fronts the site with a rate-limit rule and Turnstile.
2. CloudFront serves the Astro site from S3 and routes `/api/*` to a FastAPI
   Lambda through a Function URL + OAC.
3. The browser asks the API for a presigned POST, then uploads directly to S3.
4. S3 emits `ObjectCreated` to SQS; a Rust Lambda claims the job, re-encodes the
   image, writes the variants to a private S3 bucket and updates DynamoDB.
5. The browser polls the job and requests a 10-minute CloudFront signed URL for
   the variant it wants.

The full decisions are in the [ADRs](docs/adr/README.md).

## Stack

| Layer | Choice |
|---|---|
| Frontend | Astro 7 static + one React 19 island + Tailwind CSS 4 |
| API | Python 3.14, FastAPI, AWS Lambda Web Adapter, arm64 |
| Worker | Pure Rust (`image`, `ravif`, `rav1d`, `oxipng`), `provided.al2023`, arm64 |
| Storage | S3 (site, uploads, outputs), DynamoDB on-demand + TTL |
| Edge | Cloudflare (rate limit, Turnstile) → CloudFront OAC + signed URLs |
| IaC | Terraform 1.10+, S3 native locking, GitHub OIDC |
| Quality | ruff, ty, import-linter, pytest, cargo clippy, vitest, OpenAPI diff |

## Repository layout

```text
apps/web/            Astro site and the React uploader island
apps/api/            FastAPI app, hexagonal layers and tests
services/worker/     Rust workspace: domain, imaging, adapters, lambda, cli
packages/contracts/  OpenAPI, enums, JSON Schema and fixtures
infra/               Terraform bootstrap, modules and dev/prod environments
docs/                ADRs, runbooks, spikes and architecture diagrams
scripts/             Build, deploy, diagram and bootstrap helpers
```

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

Open `http://localhost:4321/es/`. The `local` API profile uses in-memory jobs and
disk storage; an upload reaches `processing` because the in-process profile does
not run the Rust worker. Use the Docker stack below for the complete flow, or a
dev deployment. You can also exercise the imaging pipeline directly:

```bash
cd services/worker
cargo run --release -p imgopt-cli -- process --input photo.jpg --out /tmp/imgopt
```

The local browser flow uses Cloudflare's official always-pass Turnstile test
keys from `.env.example`.

## Full local stack with Docker

The two-terminal setup above stops at `processing` because it does not run the
Rust worker. `compose.yaml` runs the whole flow without AWS: Floci emulates S3,
SQS, DynamoDB, SSM and Lambda, a Node edge executes the real CloudFront
functions and validates signed URLs, and the Rust worker runs as a real
`provided.al2023` Lambda.

```powershell
Copy-Item .env.local.example .env.local
.\scripts\local\up.ps1
```

Open `http://localhost:8080`. The first run builds the web app, the worker and
the API image, so it takes longer. See
[`docs/architecture/local-stack.md`](docs/architecture/local-stack.md) for the
topology diagram and resource map, and [`docs/local-cloud.md`](docs/local-cloud.md)
for commands, tests, troubleshooting and fidelity limits.

## API

Base path `/api/v1`, same-origin in production. The job UUID is the only
credential. Errors are RFC 9457 `application/problem+json`.

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/uploads` | Validate, verify Turnstile, rate limit, create job + presigned POST |
| `GET` | `/jobs/{id}` | Job status, progress, variants |
| `GET` | `/jobs/{id}/download/{variant}` | Short-lived CloudFront signed URL |
| `GET` | `/config` | Public limits and variant list |
| `GET` | `/healthz` | Readiness check |

The committed contract is [`packages/contracts/openapi.json`](packages/contracts/openapi.json);
the web types are generated from it. Business errors use `410`, `409`, `429`,
`413`, `415` and `503` instead of `404`/`403` so CloudFront's custom 404 page
cannot mask an API response.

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

The target is **0–2 USD/month** up to 10,000 jobs. Guardrails:

- 5 USD AWS Budget with 50/80/100% alerts.
- Reserved concurrency 5 on API and worker.
- S3 lifecycle: uploads 1 day, outputs 2 days; logs 7 days.
- No API Gateway, WAF, NAT Gateway, VPC, ECR, RDS or provisioned concurrency.
- CloudFront `PriceClass_100`.
- Cloudflare Free handles the edge rate limit and Turnstile.

At 50,000 jobs the estimate is roughly 6–12 USD/month; the budget is the hard
stop, not a promise of infinite free traffic.

## Security

Private buckets, OAC, a closed presigned POST policy, magic-byte validation,
Turnstile fail-closed, hashed rate-limit keys, 10-minute signed URLs, CSP with
hashes, HSTS, `nosniff`, no third-party fonts, and no PII in logs. See
[`SECURITY.md`](SECURITY.md).

## Documentation

- [Architecture diagram and scope](docs/architecture/README.md)
- [Software architecture](docs/architecture/imgopt-software.md)
- [Image quality envelope](docs/architecture/image-quality.md)
- [Testing strategy](docs/testing.md)
- [ADRs](docs/adr/README.md)
- [Runbooks](docs/runbooks/README.md)
- [Phase 0 spikes](docs/phase-0-spikes.md)
- [Infrastructure guide](infra/README.md)

## License

MIT. The brand and the architecture diagram are not part of the code license.
