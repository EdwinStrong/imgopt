# Software architecture

The backend is hexagonal. The dependency direction is
`adapters → application → domain`, and the application layer knows nothing about
FastAPI, boto3 or AWS.

```mermaid
flowchart TB
  subgraph driving["Driving adapter"]
    http["FastAPI router<br/>image + OCR endpoints · problem+json"]
  end

  subgraph application["Application"]
    uc["CreateUpload · GetJob · RequestDownload<br/>CreateOcrUpload · GetOcrJob · RequestOcrDownload · GetOcrText"]
    ports["Ports<br/>JobRepository · OcrJobRepository · ObjectStorage<br/>OcrArtifactReader · UrlSigner · CaptchaVerifier · RateLimiter"]
  end

  subgraph domain["Domain"]
    job["Job · OcrJob · transitions"]
  end

  subgraph driven["Driven adapters"]
    aws["DynamoDB · S3 · CloudFront · SSM<br/>Turnstile · rate limiter"]
  end

  http -->|"calls"| uc
  uc -->|"uses"| job
  uc -->|"declares"| ports
  aws -->|"implements"| ports
```

The OCR Lambda is a separate Rust consumer, not an API adapter. It shares the
artifact contract in `packages/contracts`, reads `ocr/uploads/*`, writes
`outputs/ocr/*` and updates the OCR table. The API creates the job, polls it and
reads the Markdown through `OcrArtifactReader`; it never runs OCR in-process.

Two rules make the diagram true:

- `domain/` and `application/` cannot import `fastapi`, `starlette`, `uvicorn`,
  `boto3`, `botocore`, `httpx` or `aws_lambda_powertools`. `import-linter`
  enforces it in CI.
- `bootstrap.py` is the only place that chooses concrete adapters. Tests inject
  fakes through the same ports.

## Directory tree

```text
apps/api/
  main.py
  src/imgopt/
    bootstrap.py
    domain/
      job.py
      ocr.py
      errors.py
      job_repository.py
      ocr_repository.py
    application/
      ports.py
      create_upload/
      get_job/
      request_download/
      create_ocr_upload/
      get_ocr_job/
      request_ocr_download/
      get_ocr_text/
    adapters/
      inbound/http/
      outbound/aws/
        dynamodb_jobs.py
        dynamodb_ocr_jobs.py
        s3_uploads.py
        s3_artifacts.py
      outbound/local/
  tests/
```

The worker mirrors the same split in Rust; the OCR crates are separate from the
image pipeline:

```text
services/worker/
  crates/domain/
  crates/imaging/
  crates/ocr/
  crates/ocr-domain/
  crates/ocr-cli/
  crates/ocr-lambda/
  crates/adapters/
  crates/lambda/
  crates/cli/
```
