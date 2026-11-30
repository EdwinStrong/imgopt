# Software architecture

The backend is hexagonal. The dependency direction is
`adapters → application → domain`, and the application layer knows nothing about
FastAPI, boto3 or AWS.

```mermaid
flowchart TB
  subgraph driving["Driving adapter"]
    http["FastAPI router<br/>Pydantic schemas · problem+json"]
  end

  subgraph application["Application"]
    uc["CreateUpload · GetJob · RequestDownload"]
    ports["Ports<br/>JobRepository · ObjectStorage · UrlSigner<br/>CaptchaVerifier · RateLimiter"]
  end

  subgraph domain["Domain"]
    job["Job · JobStatus · transitions"]
  end

  subgraph driven["Driven adapters"]
    aws["DynamoDB · S3 · CloudFront · SSM<br/>Turnstile · rate limiter"]
  end

  http -->|"calls"| uc
  uc -->|"uses"| job
  uc -->|"declares"| ports
  aws -->|"implements"| ports
```

Two rules make the diagram true:

- `domain/` and `application/` cannot import `fastapi`, `boto3` or `botocore`.
  `import-linter` enforces it in CI.
- `bootstrap.py` is the only place that chooses concrete adapters. Tests inject
  fakes through the same ports.

## Directory tree

```text
apps/api/
  main.py
  bootstrap.py
  src/imgopt/
    domain/
      job.py
      errors.py
      job_repository.py
    application/
      ports.py
      create_upload/
      get_job/
      request_download/
    adapters/
      inbound/http/
      outbound/aws/
      outbound/local/
  tests/
```

The worker mirrors the same split in Rust:

```text
services/worker/
  crates/domain/
  crates/imaging/
  crates/adapters/
  crates/lambda/
  crates/cli/
```
