#!/usr/bin/env python3
"""Provision the local imgopt stack in Floci.

The script is intentionally idempotent: running it twice must leave the same
buckets, table, queues, keys, Lambda and event source mapping. It never talks to
AWS: every client is pinned to the endpoint below.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

PROJECT = "imgopt"
ENVIRONMENT = "local"
REGION = "us-east-1"
ACCOUNT_ID = "000000000000"

UPLOADS_BUCKET = "imgopt-uploads-local"
OUTPUTS_BUCKET = "imgopt-outputs-local"
SITE_BUCKET = "imgopt-site-local"
JOBS_TABLE = "imgopt-jobs-local"
JOBS_QUEUE = "imgopt-jobs-local"
JOBS_DLQ = "imgopt-jobs-dlq-local"
WORKER_FUNCTION = "imgopt-worker-local"
WORKER_ROLE = "imgopt-worker-local"

OCR_JOBS_TABLE = "imgopt-ocr-jobs-local"
OCR_QUEUE = "imgopt-ocr-jobs-local"
OCR_DLQ = "imgopt-ocr-jobs-dlq-local"
OCR_FUNCTION = "imgopt-ocr-worker-local"
OCR_ROLE = "imgopt-ocr-worker-local"
KEY_PAIR_ID = "K-LOCAL"
KEY_PARAM = "/imgopt/local/cloudfront/private_key"
TURNSTILE_PARAM = "/imgopt/local/turnstile/secret"
TURNSTILE_SECRET = "1x0000000000000000000000000000000AA"
CORS_ORIGIN = "http://localhost:8080"

CLIENT_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "standard"},
    connect_timeout=3,
    read_timeout=60,
)


def log(message: str) -> None:
    print(message, flush=True)


def wait_for_floci(endpoint: str, timeout: int = 180) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{endpoint}/_floci/health", timeout=3) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if payload.get("status") == "UP":
                return payload
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            last_error = error
        time.sleep(1)
    raise RuntimeError(f"Floci did not become healthy at {endpoint}: {last_error}")


def clients(endpoint: str):
    common = {
        "region_name": REGION,
        "endpoint_url": endpoint,
        "config": CLIENT_CONFIG,
    }
    return {
        "s3": boto3.client("s3", **common),
        "dynamodb": boto3.client("dynamodb", **common),
        "sqs": boto3.client("sqs", **common),
        "ssm": boto3.client("ssm", **common),
        "lambda": boto3.client("lambda", **common),
        "iam": boto3.client("iam", **common),
    }


def ensure_bucket(s3, name: str) -> None:
    try:
        s3.head_bucket(Bucket=name)
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code not in {"404", "NoSuchBucket", "NotFound"}:
            raise
        s3.create_bucket(Bucket=name)
        log(f"  created bucket {name}")


def ensure_buckets(s3) -> None:
    for name in (UPLOADS_BUCKET, OUTPUTS_BUCKET, SITE_BUCKET):
        ensure_bucket(s3, name)

    s3.put_bucket_cors(
        Bucket=UPLOADS_BUCKET,
        CORSConfiguration={
            "CORSRules": [
                {
                    "AllowedOrigins": [CORS_ORIGIN],
                    "AllowedMethods": ["POST"],
                    "AllowedHeaders": ["*"],
                    "ExposeHeaders": ["ETag"],
                    "MaxAgeSeconds": 3000,
                }
            ]
        },
    )
    log("  uploads CORS configured")


def ensure_table(dynamodb, name: str) -> None:
    try:
        dynamodb.describe_table(TableName=name)
        return
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code != "ResourceNotFoundException":
            raise

    dynamodb.create_table(
        TableName=name,
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    dynamodb.get_waiter("table_exists").wait(
        TableName=name,
        WaiterConfig={"Delay": 1, "MaxAttempts": 60},
    )
    try:
        dynamodb.update_time_to_live(
            TableName=name,
            TimeToLiveSpecification={"Enabled": True, "AttributeName": "expiresAt"},
        )
    except ClientError as error:
        log(f"  warning: TTL could not be enabled for {name}: {error}")
    log(f"  created table {name}")


def ensure_queue(sqs, name: str, attributes: dict[str, str]) -> tuple[str, str]:
    response = sqs.create_queue(QueueName=name, Attributes=attributes)
    url = response["QueueUrl"]
    attributes_response = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])
    arn = attributes_response["Attributes"]["QueueArn"]
    return url, arn


def ensure_queues(
    sqs,
    uploads_arn: str,
    *,
    queue_name: str = JOBS_QUEUE,
    dlq_name: str = JOBS_DLQ,
    visibility_timeout: int = 720,
) -> tuple[str, str, str]:
    dlq_url, dlq_arn = ensure_queue(
        sqs,
        dlq_name,
        {"MessageRetentionPeriod": "345600", "VisibilityTimeout": "30"},
    )
    queue_url, queue_arn = ensure_queue(
        sqs,
        queue_name,
        {
            "MessageRetentionPeriod": "345600",
            "VisibilityTimeout": str(visibility_timeout),
            "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": 3}),
        },
    )
    sqs.set_queue_attributes(
        QueueUrl=queue_url,
        Attributes={
            "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": 3})
        },
    )

    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Sid": "S3UploadEvents",
                "Effect": "Allow",
                "Principal": {"Service": "s3.amazonaws.com"},
                "Action": "sqs:SendMessage",
                "Resource": queue_arn,
                "Condition": {"ArnEquals": {"aws:SourceArn": uploads_arn}},
            }
        ],
    }
    try:
        sqs.set_queue_attributes(QueueUrl=queue_url, Attributes={"Policy": json.dumps(policy)})
    except ClientError as error:
        log(f"  warning: queue policy not accepted: {error}")

    log(f"  queues ready: {queue_name} / {dlq_name}")
    return queue_url, queue_arn, dlq_url


def ensure_notifications(s3, jobs_queue_arn: str, ocr_queue_arn: str) -> None:
    s3.put_bucket_notification_configuration(
        Bucket=UPLOADS_BUCKET,
        NotificationConfiguration={
            "QueueConfigurations": [
                {
                    "Id": "imgopt-jobs-local",
                    "QueueArn": jobs_queue_arn,
                    "Events": ["s3:ObjectCreated:*"],
                    "Filter": {"Key": {"FilterRules": [{"Name": "prefix", "Value": "uploads/"}]}},
                },
                {
                    "Id": "imgopt-ocr-jobs-local",
                    "QueueArn": ocr_queue_arn,
                    "Events": ["s3:ObjectCreated:*"],
                    "Filter": {
                        "Key": {
                            "FilterRules": [{"Name": "prefix", "Value": "ocr/uploads/"}]
                        }
                    },
                },
            ]
        },
    )
    log("  S3 -> SQS notifications configured for images and OCR")


def ensure_keys(keys_dir: Path) -> tuple[Path, Path, str]:
    keys_dir.mkdir(parents=True, exist_ok=True)
    private_path = keys_dir / "private.pem"
    public_path = keys_dir / "public.pem"

    private_bytes: bytes | None = None
    if private_path.is_file():
        private_bytes = private_path.read_bytes()
    elif public_path.is_file():
        private_bytes = None
    else:
        private_bytes = None

    if private_bytes is not None and public_path.is_file():
        try:
            key = serialization.load_pem_private_key(private_bytes, password=None)
            derived = key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            if derived == public_path.read_bytes():
                return private_path, public_path, private_bytes.decode("utf-8")
        except (ValueError, TypeError):
            pass

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_bytes = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_bytes = key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    private_path.write_bytes(private_bytes)
    public_path.write_bytes(public_bytes)
    try:
        private_path.chmod(0o600)
        public_path.chmod(0o644)
    except OSError:
        pass
    log(f"  generated local CloudFront key pair in {keys_dir}")
    return private_path, public_path, private_bytes.decode("utf-8")


def put_secure_parameter(ssm, name: str, value: str) -> None:
    try:
        ssm.put_parameter(Name=name, Value=value, Type="SecureString", Overwrite=True)
    except ClientError as error:
        log(f"  warning: SecureString rejected for {name}; retrying as String: {error}")
        ssm.put_parameter(Name=name, Value=value, Type="String", Overwrite=True)


def upload_site(s3, site_dir: Path) -> int:
    if not site_dir.is_dir():
        log(f"  warning: site directory {site_dir} does not exist; skipping site upload")
        return 0

    uploaded = 0
    for path in site_dir.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(site_dir).as_posix()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        s3.put_object(
            Bucket=SITE_BUCKET,
            Key=relative,
            Body=path.read_bytes(),
            ContentType=content_type,
        )
        uploaded += 1
    log(f"  uploaded {uploaded} site objects to {SITE_BUCKET}")
    return uploaded


def ensure_lambda_role(iam, *, role_name: str, statements: list[dict[str, Any]]) -> str:
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"Service": "lambda.amazonaws.com"},
                "Action": "sts:AssumeRole",
            }
        ],
    }
    try:
        role = iam.create_role(
            RoleName=role_name,
            AssumeRolePolicyDocument=json.dumps(trust),
        )
        role_arn = role["Role"]["Arn"]
        log(f"  created IAM role {role_name}")
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        if code not in {"EntityAlreadyExists", "EntityAlreadyExistsException"}:
            raise
        role_arn = iam.get_role(RoleName=role_name)["Role"]["Arn"]

    policy = {"Version": "2012-10-17", "Statement": statements}
    try:
        iam.put_role_policy(
            RoleName=role_name,
            PolicyName=f"{role_name}-policy",
            PolicyDocument=json.dumps(policy),
        )
    except ClientError as error:
        log(f"  warning: inline policy for {role_name} not accepted: {error}")
    return role_arn


def ensure_worker_role(iam) -> str:
    return ensure_lambda_role(
        iam,
        role_name=WORKER_ROLE,
        statements=[
            {
                "Effect": "Allow",
                "Action": ["s3:GetObject"],
                "Resource": f"arn:aws:s3:::{UPLOADS_BUCKET}/uploads/*",
            },
            {
                "Effect": "Allow",
                "Action": ["s3:PutObject"],
                "Resource": f"arn:aws:s3:::{OUTPUTS_BUCKET}/outputs/*",
            },
            {
                "Effect": "Allow",
                "Action": ["dynamodb:GetItem", "dynamodb:UpdateItem"],
                "Resource": f"arn:aws:dynamodb:{REGION}:{ACCOUNT_ID}:table/{JOBS_TABLE}",
            },
            {
                "Effect": "Allow",
                "Action": ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"],
                "Resource": f"arn:aws:sqs:{REGION}:{ACCOUNT_ID}:{JOBS_QUEUE}",
            },
            {
                "Effect": "Allow",
                "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": (
                    f"arn:aws:logs:{REGION}:{ACCOUNT_ID}:log-group:/aws/lambda/{WORKER_FUNCTION}:*"
                ),
            },
        ],
    )


def ensure_ocr_role(iam) -> str:
    return ensure_lambda_role(
        iam,
        role_name=OCR_ROLE,
        statements=[
            {
                "Effect": "Allow",
                "Action": ["s3:GetObject"],
                "Resource": f"arn:aws:s3:::{UPLOADS_BUCKET}/ocr/uploads/*",
            },
            {
                "Effect": "Allow",
                "Action": ["s3:PutObject"],
                "Resource": f"arn:aws:s3:::{OUTPUTS_BUCKET}/outputs/ocr/*",
            },
            {
                "Effect": "Allow",
                "Action": ["dynamodb:GetItem", "dynamodb:UpdateItem"],
                "Resource": f"arn:aws:dynamodb:{REGION}:{ACCOUNT_ID}:table/{OCR_JOBS_TABLE}",
            },
            {
                "Effect": "Allow",
                "Action": ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"],
                "Resource": f"arn:aws:sqs:{REGION}:{ACCOUNT_ID}:{OCR_QUEUE}",
            },
            {
                "Effect": "Allow",
                "Action": ["logs:CreateLogStream", "logs:PutLogEvents"],
                "Resource": (
                    f"arn:aws:logs:{REGION}:{ACCOUNT_ID}:log-group:/aws/lambda/{OCR_FUNCTION}:*"
                ),
            },
        ],
    )


def worker_environment() -> dict[str, str]:
    return {
        "AWS_ENDPOINT_URL": os.environ.get("FLOCI_ENDPOINT", "http://floci:4566"),
        "AWS_REGION": REGION,
        "AWS_DEFAULT_REGION": REGION,
        "AWS_ACCESS_KEY_ID": os.environ.get("AWS_ACCESS_KEY_ID", "floci"),
        "AWS_SECRET_ACCESS_KEY": os.environ.get("AWS_SECRET_ACCESS_KEY", "floci"),
        "AWS_EC2_METADATA_DISABLED": "true",
        "JOBS_TABLE": JOBS_TABLE,
        "UPLOADS_BUCKET": UPLOADS_BUCKET,
        "OUTPUTS_BUCKET": OUTPUTS_BUCKET,
        "MAX_UPLOAD_BYTES": os.environ.get("IMGOPT_MAX_UPLOAD_BYTES", "26214400"),
        "MAX_PIXELS": os.environ.get("IMGOPT_MAX_PIXELS", "40000000"),
        "MAX_SIDE": os.environ.get("IMGOPT_MAX_SIDE", "12000"),
        "RUST_LOG": "info",
    }


def ocr_environment() -> dict[str, str]:
    environment = worker_environment()
    environment.update(
        {
            "OCR_JOBS_TABLE": OCR_JOBS_TABLE,
            "OCR_MODELS_DIR": "/var/task/models",
            "OCR_MODEL_SIZE": os.environ.get("IMGOPT_OCR_MODEL_SIZE", "small"),
            "OCR_WORKERS": os.environ.get("IMGOPT_OCR_WORKERS", "5"),
            "OCR_THREADS": os.environ.get("IMGOPT_OCR_THREADS", "1"),
            "OCR_OPT_LEVEL": os.environ.get("IMGOPT_OCR_OPT_LEVEL", "3"),
            "OCR_ALLOW_SPINNING": os.environ.get("IMGOPT_OCR_ALLOW_SPINNING", "false"),
            "OCR_DPI": "300",
            "OCR_DET_LIMIT": "960",
            "RUST_LOG": "info,ort=warn,oar_ocr=warn",
            "LD_LIBRARY_PATH": "/var/task",
            "PDFIUM_LIB_PATH": "/var/task",
        }
    )
    return environment


def deployment_code(s3, zip_path: Path, s3_key: str) -> dict[str, Any]:
    payload = zip_path.read_bytes()
    if len(payload) <= 50 * 1024 * 1024:
        return {"ZipFile": payload}

    s3.put_object(Bucket=UPLOADS_BUCKET, Key=s3_key, Body=payload)
    log(f"  {zip_path.name} is larger than 50 MiB; using S3 code")
    return {"S3Bucket": UPLOADS_BUCKET, "S3Key": s3_key}


def ensure_function(
    lam,
    s3,
    *,
    role_arn: str,
    artifact: Path | None,
    function_name: str,
    description: str,
    timeout: int,
    memory_mb: int,
    environment: dict[str, str],
    s3_key: str,
) -> str | None:
    if artifact is None or not artifact.is_file():
        log(f"  warning: artifact {artifact} not found; skipping Lambda {function_name}")
        return None

    code = deployment_code(s3, artifact, s3_key)
    env = {"Variables": environment}

    try:
        lam.get_function(FunctionName=function_name)
        exists = True
    except ClientError as error:
        code_name = str(error.response.get("Error", {}).get("Code", ""))
        if code_name != "ResourceNotFoundException":
            raise
        exists = False

    if not exists:
        lam.create_function(
            FunctionName=function_name,
            Description=description,
            Runtime="provided.al2023",
            Handler="bootstrap",
            Role=role_arn,
            Code=code,
            Architectures=["x86_64"],
            MemorySize=memory_mb,
            Timeout=timeout,
            Environment=env,
        )
        log(f"  created Lambda {function_name}")
    else:
        lam.update_function_code(FunctionName=function_name, **code)
        lam.update_function_configuration(
            FunctionName=function_name,
            Runtime="provided.al2023",
            Handler="bootstrap",
            Role=role_arn,
            MemorySize=memory_mb,
            Timeout=timeout,
            Environment=env,
        )
        log(f"  updated Lambda {function_name}")

    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        configuration = lam.get_function(FunctionName=function_name)["Configuration"]
        if configuration.get("State", "Active") == "Active" and configuration.get(
            "LastUpdateStatus", "Successful"
        ) in {"Successful", None}:
            return configuration["FunctionArn"]
        time.sleep(1)
    raise RuntimeError(f"Lambda {function_name} did not become Active")


def ensure_worker(lam, iam, s3, worker_zip: Path | None) -> str | None:
    role_arn = ensure_worker_role(iam)
    return ensure_function(
        lam,
        s3,
        role_arn=role_arn,
        artifact=worker_zip,
        function_name=WORKER_FUNCTION,
        description="imgopt Rust image pipeline (local)",
        timeout=120,
        memory_mb=3008,
        environment=worker_environment(),
        s3_key="lambda/worker.zip",
    )


def ensure_ocr_worker(lam, iam, s3, ocr_zip: Path | None) -> str | None:
    role_arn = ensure_ocr_role(iam)
    return ensure_function(
        lam,
        s3,
        role_arn=role_arn,
        artifact=ocr_zip,
        function_name=OCR_FUNCTION,
        description="imgopt local OCR pipeline (PP-OCRv6)",
        timeout=900,
        memory_mb=int(os.environ.get("IMGOPT_OCR_MEMORY_MB", "8846")),
        environment=ocr_environment(),
        s3_key="lambda/ocr.zip",
    )


def ensure_event_source_mapping(lam, queue_arn: str, function_name: str) -> None:
    mappings_response = lam.list_event_source_mappings(EventSourceArn=queue_arn)
    mappings = mappings_response.get("EventSourceMappings", [])
    our = [
        mapping for mapping in mappings if mapping.get("FunctionArn", "").endswith(function_name)
    ]
    if not our:
        lam.create_event_source_mapping(
            EventSourceArn=queue_arn,
            FunctionName=function_name,
            BatchSize=1,
            FunctionResponseTypes=["ReportBatchItemFailures"],
            Enabled=True,
        )
        log(f"  created SQS event source mapping for {function_name}")
        return

    for mapping in our:
        if mapping.get("State") != "Enabled":
            lam.update_event_source_mapping(UUID=mapping["UUID"], Enabled=True)
    log("  SQS event source mapping already present")


def write_state(state_dir: Path, state: dict[str, Any]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    path = state_dir / "state.json"
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    log(f"  state written to {path}")


def check_state(endpoint: str, clients_map) -> int:
    ok = True
    for name in (UPLOADS_BUCKET, OUTPUTS_BUCKET, SITE_BUCKET):
        try:
            clients_map["s3"].head_bucket(Bucket=name)
            log(f"  bucket {name}: ok")
        except ClientError:
            log(f"  bucket {name}: MISSING")
            ok = False
    for name in (JOBS_TABLE, OCR_JOBS_TABLE):
        try:
            table = clients_map["dynamodb"].describe_table(TableName=name)["Table"]
            log(f"  table {name}: {table['TableStatus']}")
        except ClientError:
            log(f"  table {name}: MISSING")
            ok = False
    for name in (JOBS_QUEUE, OCR_QUEUE):
        try:
            queues = clients_map["sqs"].list_queues(QueueNamePrefix=name)["QueueUrls"]
            log(f"  queue {name}: {'ok' if queues else 'MISSING'}")
            ok = ok and bool(queues)
        except ClientError:
            log(f"  queue {name}: MISSING")
            ok = False
    for name in (WORKER_FUNCTION, OCR_FUNCTION):
        try:
            function = clients_map["lambda"].get_function(FunctionName=name)
            configuration = function["Configuration"]
            log(f"  lambda {name}: {configuration.get('State', 'unknown')}")
        except ClientError:
            log(f"  lambda {name}: MISSING")
            ok = False
    log(f"  endpoint {endpoint}: healthy")
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Provision imgopt in Floci")
    parser.add_argument("--endpoint", default=os.environ.get("FLOCI_ENDPOINT", "http://floci:4566"))
    parser.add_argument("--worker-zip", default=os.environ.get("WORKER_ZIP", "/worker.zip"))
    parser.add_argument("--ocr-zip", default=os.environ.get("OCR_ZIP", "/ocr.zip"))
    parser.add_argument("--site-dir", default=os.environ.get("SITE_DIR", "/site"))
    parser.add_argument("--keys-dir", default=os.environ.get("KEYS_DIR", "/keys"))
    parser.add_argument("--state-dir", default=os.environ.get("STATE_DIR", "/state"))
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--skip-worker", action="store_true")
    parser.add_argument("--skip-ocr", action="store_true")
    parser.add_argument("--skip-site", action="store_true")
    parser.add_argument(
        "--keys-only",
        action="store_true",
        help="Generate the local CloudFront key pair and exit without touching Floci.",
    )
    args = parser.parse_args()

    os.environ.setdefault("AWS_ACCESS_KEY_ID", "floci")
    os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "floci")
    os.environ.setdefault("AWS_DEFAULT_REGION", REGION)
    os.environ.setdefault("AWS_EC2_METADATA_DISABLED", "true")

    if args.keys_only:
        _, public_path, _ = ensure_keys(Path(args.keys_dir))
        log("Local CloudFront key pair ready")
        log(f"  public key {public_path}")
        return 0

    clients_map = clients(args.endpoint)
    health = wait_for_floci(args.endpoint)
    log(f"Floci {health.get('version', 'unknown')} is healthy at {args.endpoint}")

    if args.check:
        return check_state(args.endpoint, clients_map)

    log("Buckets")
    ensure_buckets(clients_map["s3"])

    log("DynamoDB")
    ensure_table(clients_map["dynamodb"], JOBS_TABLE)
    ensure_table(clients_map["dynamodb"], OCR_JOBS_TABLE)

    log("SQS")
    queue_url, queue_arn, dlq_url = ensure_queues(
        clients_map["sqs"],
        f"arn:aws:s3:::{UPLOADS_BUCKET}",
    )
    ocr_queue_url, ocr_queue_arn, ocr_dlq_url = ensure_queues(
        clients_map["sqs"],
        f"arn:aws:s3:::{UPLOADS_BUCKET}",
        queue_name=OCR_QUEUE,
        dlq_name=OCR_DLQ,
        visibility_timeout=960,
    )

    log("S3 notification")
    ensure_notifications(clients_map["s3"], queue_arn, ocr_queue_arn)

    log("CloudFront keys and parameters")
    _, public_key_path, private_pem = ensure_keys(Path(args.keys_dir))
    put_secure_parameter(clients_map["ssm"], KEY_PARAM, private_pem)
    put_secure_parameter(clients_map["ssm"], TURNSTILE_PARAM, TURNSTILE_SECRET)
    log(f"  SSM parameters ready; public key {public_key_path}")

    if args.skip_site:
        log("Site upload skipped")
    else:
        log("Site")
        upload_site(clients_map["s3"], Path(args.site_dir))

    worker_arn = None
    if args.skip_worker:
        log("Worker skipped")
    else:
        log("Worker Lambda")
        worker_zip = Path(args.worker_zip)
        worker_arn = ensure_worker(
            clients_map["lambda"],
            clients_map["iam"],
            clients_map["s3"],
            worker_zip if worker_zip.is_file() else None,
        )
        if worker_arn:
            ensure_event_source_mapping(clients_map["lambda"], queue_arn, WORKER_FUNCTION)

    ocr_arn = None
    if args.skip_ocr:
        log("OCR worker skipped")
    else:
        log("OCR Lambda")
        ocr_zip = Path(args.ocr_zip)
        ocr_arn = ensure_ocr_worker(
            clients_map["lambda"],
            clients_map["iam"],
            clients_map["s3"],
            ocr_zip if ocr_zip.is_file() else None,
        )
        if ocr_arn:
            ensure_event_source_mapping(clients_map["lambda"], ocr_queue_arn, OCR_FUNCTION)

    state = {
        "project": PROJECT,
        "environment": ENVIRONMENT,
        "endpoint": args.endpoint,
        "region": REGION,
        "accountId": ACCOUNT_ID,
        "uploadsBucket": UPLOADS_BUCKET,
        "outputsBucket": OUTPUTS_BUCKET,
        "siteBucket": SITE_BUCKET,
        "jobsTable": JOBS_TABLE,
        "queueUrl": queue_url,
        "dlqUrl": dlq_url,
        "queueArn": queue_arn,
        "workerFunction": WORKER_FUNCTION if worker_arn else None,
        "workerArn": worker_arn,
        "ocrJobsTable": OCR_JOBS_TABLE,
        "ocrQueueUrl": ocr_queue_url,
        "ocrDlqUrl": ocr_dlq_url,
        "ocrQueueArn": ocr_queue_arn,
        "ocrWorkerFunction": OCR_FUNCTION if ocr_arn else None,
        "ocrWorkerArn": ocr_arn,
        "keyPairId": KEY_PAIR_ID,
        "cloudfrontBaseUrl": "http://localhost:8080",
        "publicKeyPath": str(public_key_path),
    }
    write_state(Path(args.state_dir), state)

    log("")
    log("Local stack ready:")
    log("  site      http://localhost:8080")
    log(f"  floci     {args.endpoint}")
    log(f"  worker    {WORKER_FUNCTION if worker_arn else 'not registered'}")
    log(f"  ocr       {OCR_FUNCTION if ocr_arn else 'not registered'}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BotoCoreError, ClientError, RuntimeError) as error:
        print(f"provision failed: {error}", file=sys.stderr)
        raise SystemExit(1) from error
