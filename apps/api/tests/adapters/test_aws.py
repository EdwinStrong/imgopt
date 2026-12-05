from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from imgopt.adapters.outbound.aws.dynamodb_jobs import (
    DynamoJobRepository,
    item_to_job,
    job_to_item,
)
from imgopt.adapters.outbound.aws.rate_limiter import DynamoRateLimiter
from imgopt.adapters.outbound.aws.s3_artifacts import S3Artifacts
from imgopt.adapters.outbound.aws.s3_uploads import S3Uploads
from imgopt.domain.errors import ArtifactUnavailable
from imgopt.domain.values import ContentType
from tests.helpers import FIXED_NOW, pending_job, succeeded_job

pytestmark = pytest.mark.integration


class Clock:
    def now(self) -> datetime:
        return FIXED_NOW


@pytest.fixture
def aws_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")


@pytest.fixture
def jobs_table(aws_credentials: None):
    with mock_aws():
        dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        table = dynamodb.create_table(
            TableName="imgopt-jobs-test",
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
        table.wait_until_exists()
        yield table


def test_job_round_trip(jobs_table) -> None:
    repository = DynamoJobRepository(table_name="imgopt-jobs-test", region="us-east-1")
    job = pending_job()
    repository.add(job)
    loaded = repository.get(job.id)
    assert loaded == job


def test_duplicate_job_is_rejected(jobs_table) -> None:
    repository = DynamoJobRepository(table_name="imgopt-jobs-test", region="us-east-1")
    job = pending_job()
    repository.add(job)
    with pytest.raises(ClientError) as error:
        repository.add(job)
    assert error.value.response["Error"]["Code"] == "ConditionalCheckFailedException"


def test_succeeded_job_round_trip(jobs_table) -> None:
    repository = DynamoJobRepository(table_name="imgopt-jobs-test", region="us-east-1")
    job = succeeded_job()
    repository.add(job)
    loaded = repository.get(job.id)
    assert loaded is not None
    assert loaded.status.value == "succeeded"
    assert loaded.variants[0].s3_key == f"outputs/{job.id}/avif"
    assert item_to_job(job_to_item(job)) == job


def test_rate_limiter_counts_and_hashes(jobs_table) -> None:
    limiter = DynamoRateLimiter(table_name="imgopt-jobs-test", region="us-east-1")
    first = limiter.hit(subject="203.0.113.10", limit=1, window_seconds=3600)
    second = limiter.hit(subject="203.0.113.10", limit=1, window_seconds=3600)
    assert first.allowed is True
    assert second.allowed is False
    assert second.retry_after > 0

    items = jobs_table.scan()["Items"]
    rate_items = [item for item in items if item["PK"].startswith("RATE#")]
    assert len(rate_items) == 1
    assert "203.0.113.10" not in rate_items[0]["PK"]
    assert rate_items[0]["count"] == 2


def test_presigned_post_policy(aws_credentials: None) -> None:
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="imgopt-uploads-test")
        uploads = S3Uploads(
            bucket="imgopt-uploads-test",
            region="us-east-1",
            clock=Clock(),
        )
        ticket = uploads.create_upload_ticket(
            job_id=pending_job().id,
            content_type=ContentType.JPEG,
            size=4_821_337,
            expires_in=600,
        )

    assert ticket.url.startswith("https://imgopt-uploads-test.s3")
    assert ticket.fields["Content-Type"] == "image/jpeg"
    assert ticket.fields["success_action_status"] == "204"
    assert ticket.expires_at == FIXED_NOW + timedelta(minutes=10)

    policy = json.loads(base64.b64decode(ticket.fields["policy"]))
    assert {"Content-Type": "image/jpeg"} in policy["conditions"]
    assert ["eq", "$key", ticket.fields["key"]] in policy["conditions"]
    ranges = [
        condition
        for condition in policy["conditions"]
        if isinstance(condition, list) and condition[0] == "content-length-range"
    ]
    assert ranges == [["content-length-range", 4_821_337, 4_821_337]]


def test_presigned_post_uses_public_endpoint(aws_credentials: None) -> None:
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="imgopt-uploads-test")
        uploads = S3Uploads(
            bucket="imgopt-uploads-test",
            region="us-east-1",
            clock=Clock(),
            endpoint_url="http://floci:4566",
            public_endpoint_url="http://localhost:4566",
        )
        ticket = uploads.create_upload_ticket(
            job_id=pending_job().id,
            content_type=ContentType.JPEG,
            size=4_821_337,
            expires_in=600,
        )

    assert ticket.url.startswith("http://localhost:4566/imgopt-uploads-test")
    assert ticket.fields["Content-Type"] == "image/jpeg"


def test_read_artifact_from_outputs_bucket(aws_credentials: None) -> None:
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="imgopt-outputs-test")
        key = "outputs/ocr/job-1/document.md"
        s3.put_object(Bucket="imgopt-outputs-test", Key=key, Body=b"# Hola")

        artifacts = S3Artifacts(bucket="imgopt-outputs-test", region="us-east-1")
        assert artifacts.read_bytes(key=key, max_bytes=1024) == b"# Hola"

        with pytest.raises(ArtifactUnavailable):
            artifacts.read_bytes(key=key, max_bytes=2)

        with pytest.raises(ArtifactUnavailable):
            artifacts.read_bytes(key="outputs/ocr/job-1/missing.md", max_bytes=1024)
