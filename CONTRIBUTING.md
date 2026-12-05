# Contributing

This is a portfolio project, but the same rules apply as in a production repo.

## Setup

```bash
cp .env.example .env
source scripts/dev/load-env.sh   # or . .\scripts\dev\load-env.ps1
uv sync --project apps/api
pnpm install
```

## Checks before a pull request

```bash
cd apps/api
uv run ruff check .
uv run ruff format --check .
uv run ty check src
uv run lint-imports
uv run pytest

cd ../../
pnpm --filter @imgopt/web types:api
pnpm --filter @imgopt/web check
pnpm --filter @imgopt/web test
pnpm --filter @imgopt/web build

cd services/worker
cargo fmt --all --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace

cd ../../infra
terraform fmt -check -recursive
```

## Rules

- Keep `domain/` and `application/` free of FastAPI, boto3 and httpx.
- Update `packages/contracts` when changing a status, stage, variant or limit,
  and regenerate OpenAPI.
- Update `ARCHITECTURE.md` when a module boundary, runtime, contract or
  invariant changes.
- Add an ADR for a decision that changes the architecture or a public
  trade-off.
- Never commit `.env`, `.secrets/`, a private key, a token or customer data.
- Keep changes small and explain the verification in the pull request.
