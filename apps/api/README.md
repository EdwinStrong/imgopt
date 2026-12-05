# imgopt API

FastAPI application packaged for AWS Lambda Web Adapter. The core is hexagonal:
`domain` and `application` never import FastAPI, boto3 or httpx.

## Layout

```text
main.py                 local uvicorn entry point
run.sh                  Lambda Web Adapter entry point
src/imgopt/
  domain/               Job, values, errors, repository port
  application/          ports + create_upload / get_job / request_download
  adapters/inbound/http FastAPI router, schemas, mappers, problem+json
  adapters/outbound/aws DynamoDB, S3, CloudFront, SSM, Turnstile
  adapters/outbound/local in-memory fakes for tests and local dev
  bootstrap.py          composition root
tests/                  domain, application, adapters, contract
```

## Commands

```bash
uv sync
uv run pytest
uv run ruff check .
uv run lint-imports
uv run pytest --cov=imgopt.domain --cov=imgopt.application
```

Generate the committed OpenAPI contract:

```bash
uv run python scripts/export_openapi.py
```

## Profiles

- `IMGOPT_APP_PROFILE=local` uses in-memory jobs and disk storage. Uploads go to
  `POST /api/v1/dev/uploads/{jobId}` and outputs are served from
  `GET /api/v1/dev/files/{key}`. This profile exists for UI work; the image
  pipeline still runs in the Rust worker.
- `IMGOPT_APP_PROFILE=aws` uses DynamoDB, S3, SSM and CloudFront signed URLs.
  It requires `IMGOPT_ORIGIN_SECRET_PARAM`, `IMGOPT_TURNSTILE_HOSTNAME` when the
  captcha is enabled, and a valid `CF-Connecting-IP` on uploads. The origin
  secret middleware rejects `/api/*` requests that did not pass through
  CloudFront.

Secrets are read from SSM at runtime. They are never placed in environment
variables, logs or the container image.

## API

Base path `/api/v1`: `POST /uploads`, `GET /jobs/{id}`,
`GET /jobs/{id}/download/{variant}`, `GET /config`, `GET /healthz`.
Errors are RFC 9457 `application/problem+json`. Job reads require
`X-Imgopt-Job-Token`; missing or invalid tokens return `403` with
`job_token_invalid`. Business errors avoid `404` so CloudFront's custom error
page cannot mask them.

OpenAPI and Swagger are disabled by default and in deployed environments. Set
`IMGOPT_OPENAPI_DOCS=true` locally to expose `/api/v1/openapi.json` and
`/api/v1/docs`; the committed contract in `packages/contracts/openapi.json` is
still generated with docs enabled.
