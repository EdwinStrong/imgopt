# Testing strategy

- Status: Accepted
- Date: 2026-12-01

## Principles

1. Test behavior at the lowest layer that can prove it. A codec detail belongs
   in a Rust unit test, not in Playwright.
2. Cross-service behavior is proven once, end to end, in `tests/e2e`. Do not
   duplicate it in every service.
3. No test requires real cloud credentials. AWS is emulated with Floci or moto;
   CloudFront signatures use local keys.
4. Every failure message must identify the value that broke the contract. Tests
   print measurements instead of only asserting a threshold.
5. Tests near the code: Rust tests stay in the workspace, pytest tests stay in
   `apps/api`, Vitest tests stay in `apps/web`. Only the full-stack journey lives
   at the repository root.

## Taxonomy

| Type | Scope | Location | Tool | Typical command |
| --- | --- | --- | --- | --- |
| Unit | One class, function or codec path, no I/O | beside the code | Rust `#[test]`, pytest, Vitest | `cargo test -p imgopt-imaging --lib` |
| Component | One service wired with in-memory adapters | service `tests/` | pytest markers, Rust integration tests | `uv run pytest -m component` |
| Integration | A real boundary: filesystem, moto, emulated AWS | service `tests/` | pytest `integration`, Rust integration tests | `uv run pytest -m integration` |
| Contract | Shared enums, JSON fixtures, OpenAPI | `apps/api/tests/contract` | pytest `contract`, `jsonschema` | `uv run pytest -m contract` |
| E2E | Browser/API → edge → S3 → SQS → Lambda → DynamoDB → signed URL | `tests/e2e` | Playwright | `pnpm test:e2e` |
| Quality | Perceptual score and size envelope | `crates/imaging/tests/quality.rs` | SSIMULACRA2 | see below |
| Performance | Pipeline throughput and per-stage timings | `crates/imaging/benches` | Criterion | `cargo bench -p imgopt-imaging --bench pipeline` |
| Static | Lint, types, formatting, schema drift, security | repository | ruff, ty, import-linter, clippy, astro check, terraform, Semgrep | see `CI` |

## Layout

```text
apps/api/tests/
  domain/          unit
  application/     component
  adapters/        component + integration (moto)
  contract/        contract
apps/web/tests/    Vitest for pure client logic
docker/local/edge/ node:test for the real router.js and files.js
services/worker/crates/*/src   Rust unit tests in each module
services/worker/crates/imaging/tests/quality.rs  quality envelope
services/worker/crates/imaging/benches/pipeline.rs  Criterion
tests/e2e/         Playwright config, specs and fixtures
packages/contracts JSON schemas, enums and OpenAPI
```

## API: pytest markers

Markers are selected with `-m`; `--strict-markers` is enabled, so an unknown
marker fails the run.

```bash
cd apps/api
uv run pytest -m unit          # 17 tests, no I/O
uv run pytest -m component     # 73 tests, real app + in-memory adapters
uv run pytest -m integration   # 7 tests, moto-backed AWS adapters
uv run pytest -m contract      # 5 tests, schemas/OpenAPI/fixtures
uv run pytest                  # 113 tests, all markers
```

Marker semantics:

- `unit`: pure domain or signing logic.
- `component`: FastAPI app, handlers and local adapters in one process.
- `integration`: boto3 against moto, or the local filesystem storage adapter.
- `contract`: the published JSON schemas, enum order, OpenAPI snapshot and
  fixture timestamps.

HTTP tests must derive job timestamps from `datetime.now(UTC)`, because the app
builds a real `SystemClock`. Domain tests may use the frozen `FIXED_NOW` helper.
This distinction was exposed by a fixture that expired the day after it was
written.

## Web: Vitest and static checks

```bash
pnpm --filter @imgopt/web test    # 13 tests
pnpm --filter @imgopt/web check   # astro check + TypeScript
pnpm --filter @imgopt/web build
```

Vitest covers pure logic (`format.ts`, `state.ts`). React component tests are a
known gap; the E2E suite covers the rendered island and the upload journey. Add
component tests only for behavior that a unit test cannot express and E2E would
make slower, not as a second copy of the E2E flow.

## Edge: node:test

```bash
pnpm test:edge
```

The tests import the same `router.js` and `files.js` used by CloudFront Functions.
They cover language redirects, directory rewrites, `/files` prefix removal,
expired signatures, wrong key pairs and wildcard resource matching.

## Worker: Rust

```bash
cd services/worker
cargo test --workspace
cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --all --check
```

The workspace now includes the OCR crates, which need PDFium and ONNX
Runtime at build time. CI installs them with
`bash scripts/ocr/setup-native-libs.sh "$RUNNER_TEMP/ocr-native" >> "$GITHUB_ENV"`
and pre-creates the `ort-sys` target directories. Locally, use the Docker image
in [`ocr.md`](ocr.md) instead of installing the native libraries on the host.

Current coverage:

- `imgopt-domain`: 4 tests for job transitions and value objects.
- `imgopt-imaging`: 13 unit tests for variants, limits, orientation, ICC,
  alpha, MIME mismatch, animated/corrupt inputs and the size invariant.
- `imgopt-lambda`: 7 tests with in-memory `JobStore`/`ObjectStore` for success,
  duplicate delivery, lost claim, missing object, retry exhaustion and permanent
  failures.
- `imgopt-imaging --test quality`: the SSIMULACRA2/size envelope described in
  [`architecture/image-quality.md`](architecture/image-quality.md).
- `imgopt-ocr-domain`: 11 unit tests for limits, magic bytes, Markdown,
  non-finite confidence, job keys/status and the JSON field contract.
- `imgopt-ocr`: 13 unit/component tests for routing, page order, limits, EXIF
  orientation, confidence and error mapping.
- `imgopt-ocr-lambda`: 8 handler tests with in-memory stores for success, both
  artifacts, duplicate delivery, permanent errors, retry exhaustion and
  unrelated keys.
- `imgopt-ocr --test liteparse`: 5 ignored integration tests over the local BOE
  and Quixote corpus, including a real PP-OCRv6 tiny run. They require
  `IMGOPT_OCR_CORPUS` / `IMGOPT_OCR_MODELS`.
- `imgopt-ocr --test performance`: ignored 20-page release envelope.

The OCR crates need PDFium and ONNX Runtime, so their Rust builds and tests run
in `docker/local/ocr-build/Dockerfile`. The exact commands, corpus mounts and
AL2023 artifact build are in [`ocr.md`](ocr.md).

On Windows, the GNU toolchain and WinLibs (GCC/NASM) must be on `PATH`:

```powershell
$env:PATH = "$env:USERPROFILE\.cargo\bin;$env:LOCALAPPDATA\Microsoft\WinGet\Packages\BrechtSanders.WinLibs.POSIX.UCRT_Microsoft.Winget.Source_8wekyb3d8bbwe\mingw64\bin;$env:PATH"
cargo +stable-x86_64-pc-windows-gnu test --workspace
```

## E2E: Playwright

The E2E suite is the only place where the real local topology is exercised:

```text
browser/API → Node edge → Floci S3 → SQS (image) → Rust image Lambda → DynamoDB
browser/API → Node edge → Floci S3 → SQS (OCR) → Rust OCR Lambda → DynamoDB
            → signed download through the edge
```

Prerequisites:

1. Docker Desktop is running.
2. `build/worker.zip` and `build/ocr.zip` are current. Rebuild them after any
   worker change with `scripts/local/build-worker.ps1` and
   `scripts/local/build-ocr.ps1`.
3. The stack is up and provisioned:
   `docker compose up -d`, then
   `docker compose --profile tools run --rm --build provision`.
4. Playwright browsers are installed: `pnpm exec playwright install chromium`.

Run:

```bash
pnpm test:e2e
# or one spec
pnpm exec playwright test -c tests/e2e/playwright.config.ts tests/e2e/specs/signed-url.spec.ts
```

Specs:

- `upload.spec.ts`: opens `/es/optimize/`, selects a real PNG in the browser,
  waits for the React island to hydrate (the `/api/v1/config` response is the
  signal), uploads, waits for three variants and downloads one through the
  signed URL.
- `signed-url.spec.ts`: creates a presigned POST through the API, uploads the
  bytes, polls the job to `succeeded`, asserts `optimized ≤ source`, downloads
  through a signed URL and confirms a tampered signature returns `403`.
- `ocr.spec.ts`: uploads the fixture PDF to `/es/ocr`, waits for the OCR Lambda,
  asserts the extracted-text panel and downloads both Markdown and JSON, then
  confirms the optimizer input survives the navigation back to `/es/optimize/`.

The upload spec waits for `/api/v1/config` before `setInputFiles`. Without that
wait, the test races React hydration and the submit button stays disabled.

Artifacts: traces, screenshots and video are retained on failure. HTML reports
are only produced under `CI`.

E2E prerequisites are intentionally not mocked. A change to the local stack that
breaks the real S3/SQS/Lambda path must fail here, not only in unit tests.

## CI stages

Blocking pull-request jobs:

| Job | What it proves |
| --- | --- |
| `api` | ruff, ty, import-linter, all pytest markers, OpenAPI drift |
| `web` | generated API types are current, `astro check`, Vitest, build |
| `edge` | CloudFront Function unit tests |
| `worker` | fmt, clippy, all Rust tests including the quality envelope |
| `infra` | Terraform fmt/validate and Trivy config scan |
| `contracts` | JSON schemas/OpenAPI match the code (inside `api`) |

E2E runs in a separate `E2E` workflow, triggered manually and on a daily
schedule. It is not a blocking PR job until the Docker build time and runner
reliability are measured; the command is identical to the local one. The
workflow builds the image and OCR workers, starts the stack, provisions Floci
and runs `pnpm test:e2e`.

## Adding a test

1. Choose the lowest layer in the taxonomy.
2. Name the behavior, not the implementation.
3. Assert the contract and print the measurement that justifies a threshold.
4. Avoid sleeps. Poll a real state or wait for a network event.
5. Never require real AWS, Cloudflare or Turnstile credentials.
6. Update this document when a new suite or marker is introduced.

## Known gaps

- No React component tests yet; the island is covered by E2E.
- One synthetic quality fixture, not a real-photo corpus.
- The E2E workflow is manual/nightly until it has a stable CI history.
- Load and 12 MP Lambda timing are not in CI; they need a dedicated environment.
