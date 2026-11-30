# imgopt

Image optimization on AWS, built as a portfolio-grade reference implementation:
Astro static frontend, a hexagonal FastAPI API, a Rust image worker, and
Terraform-managed serverless infrastructure behind Cloudflare.

> Status: v1 in development. The API and worker contracts are the source of
> truth; the README will be completed with the demo URL, benchmarks and cost
> measurements once the dev environment is deployed.

![AWS architecture](docs/architecture/imgopt-aws.png)

## Stack

| Layer | Choice |
|---|---|
| Frontend | Astro 7 (static) + one React 19 island + Tailwind CSS 4 |
| API | Python 3.14, FastAPI, AWS Lambda Web Adapter, arm64 |
| Worker | Pure Rust, `provided.al2023`, arm64, SQS-triggered |
| Storage | S3 (site, uploads, outputs), DynamoDB (job state + rate limit) |
| Edge | Cloudflare (proxy, rate limit, Turnstile) → CloudFront (OAC, signed URLs) |
| IaC | Terraform 1.10+, S3 native locking, GitHub OIDC |

## Repository layout

```text
apps/web/            Astro site and the React uploader island
apps/api/            FastAPI app, hexagonal layers and tests
services/worker/     Rust workspace for the image pipeline
packages/contracts/  OpenAPI, enums, JSON Schema and fixtures
infra/               Terraform bootstrap, modules and environments
docs/                ADRs, runbooks and architecture diagrams
scripts/             Diagram, build and deploy helpers
```

## Documentation

- [Architecture diagram and scope](docs/architecture/README.md)
- [Software architecture](docs/architecture/imgopt-software.md)
- [Decisions (ADRs)](docs/adr/README.md)
- [Implementation plan](https://github.com/edwinpacheco/imgopt) — kept in the
  repository history and summarized in the ADRs

## Local development

See the API, web and worker READMEs. The short version:

```bash
cp .env.example .env      # fill the Cloudflare values
source scripts/dev/load-env.sh
uv sync --project apps/api
pnpm install
pnpm dev
```

## License

MIT
