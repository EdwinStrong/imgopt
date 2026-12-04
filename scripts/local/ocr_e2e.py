#!/usr/bin/env python3
"""End-to-end OCR check against the local Floci stack.

Flow:
1. POST /api/v1/ocr/uploads for a presigned S3 ticket.
2. Upload the real PDF/PNG/JPEG to Floci with that ticket.
3. Poll /api/v1/ocr/jobs/{id} until the OCR Lambda succeeds or fails.
4. Download both artifacts through the signed download endpoint.

Example:
    python scripts/local/ocr_e2e.py \
        --file .local/ocr-corpus/prepared/boe20/page-300-010.png
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


def request_json(
    url: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    payload = None
    request_headers = dict(headers or {})
    if body is not None:
        payload = json.dumps(body).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url,
        data=payload,
        headers=request_headers,
        method=method,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read()
        return json.loads(data) if data else {}


def upload_presigned(ticket: dict[str, Any], path: Path, content_type: str) -> None:
    boundary = f"----imgopt{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in ticket.get("fields", {}).items():
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            f"{value}\r\n".encode()
        )
    chunks.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            f'filename="{path.name}"\r\nContent-Type: {content_type}\r\n\r\n'
        ).encode()
    )
    chunks.append(path.read_bytes())
    chunks.append(f"\r\n--{boundary}--\r\n".encode())

    request = urllib.request.Request(
        ticket["url"],
        data=b"".join(chunks),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        if response.status not in (200, 204):
            raise RuntimeError(f"presigned upload returned {response.status}")


def fetch(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.read()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8080")
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--content-type")
    parser.add_argument("--token", default="local-development-token")
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument("--out-dir", type=Path, default=Path(".local/ocr-e2e"))
    args = parser.parse_args()

    source = args.file
    if not source.is_file():
        raise SystemExit(f"missing input: {source}")
    content_type = args.content_type or mimetypes.guess_type(source.name)[0]
    if content_type not in {"application/pdf", "image/png", "image/jpeg"}:
        raise SystemExit(f"unsupported content type: {content_type}")

    api = args.api.rstrip("/")
    created = request_json(
        f"{api}/api/v1/ocr/uploads",
        method="POST",
        body={
            "filename": source.name,
            "contentType": content_type,
            "bytes": source.stat().st_size,
        },
        headers={
            "CF-Turnstile-Response": args.token,
            "x-amz-content-sha256": "a" * 64,
        },
    )
    job_id = created["jobId"]
    print(f"job {job_id}: {created['status']}, uploading {source.name}")

    upload_presigned(created["upload"], source, content_type)
    print("upload complete; waiting for the OCR Lambda")

    deadline = time.monotonic() + args.timeout
    job: dict[str, Any] = {}
    while time.monotonic() < deadline:
        job = request_json(f"{api}/api/v1/ocr/jobs/{job_id}")
        if job["status"] in {"succeeded", "failed", "expired"}:
            break
        print(
            f"  {job['status']} {job.get('progress')}%"
            f" {job.get('stage') or ''}".rstrip()
        )
        time.sleep(3)
    else:
        raise SystemExit("timed out waiting for the OCR job")

    if job["status"] != "succeeded":
        raise SystemExit(f"OCR job {job['status']}: {job.get('error')}")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, Path] = {}
    for artifact in ("json", "markdown"):
        ticket = request_json(f"{api}/api/v1/ocr/jobs/{job_id}/download/{artifact}")
        destination = args.out_dir / ticket["filename"]
        destination.write_bytes(fetch(ticket["url"]))
        artifacts[artifact] = destination

    document = json.loads(artifacts["json"].read_text(encoding="utf-8"))
    markdown = artifacts["markdown"].read_text(encoding="utf-8")
    if document.get("schema_version") != "1":
        raise SystemExit("unexpected OCR schema version")
    if not document.get("pages"):
        raise SystemExit("OCR document has no pages")
    if not markdown.strip():
        raise SystemExit("OCR markdown is empty")

    print(
        f"succeeded in {job['artifacts'][0]['pages']} page(s): "
        f"{artifacts['json']} ({artifacts['json'].stat().st_size} bytes), "
        f"{artifacts['markdown']} ({artifacts['markdown'].stat().st_size} bytes)"
    )
    print(f"confidence: {job['artifacts'][0].get('confidence')}")
    print(f"text sample: {document['pages'][0]['text'][:120]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
