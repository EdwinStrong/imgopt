from __future__ import annotations

import hashlib
import time
from decimal import Decimal

import boto3

from imgopt.application.ports import RateLimitDecision


class DynamoRateLimiter:
    """Fixed-window counter stored next to jobs. No IP is written in clear."""

    def __init__(
        self,
        *,
        table_name: str,
        region: str,
        endpoint_url: str | None = None,
    ) -> None:
        self._table = boto3.resource(
            "dynamodb",
            region_name=region,
            endpoint_url=endpoint_url,
        ).Table(table_name)

    def hit(self, *, subject: str, limit: int, window_seconds: int) -> RateLimitDecision:
        now = int(time.time())
        window_start = now - (now % window_seconds)
        digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()
        response = self._table.update_item(
            Key={
                "PK": f"RATE#{digest}",
                "SK": f"WINDOW#{window_start}",
            },
            UpdateExpression="ADD #count :one SET #ttl = :ttl",
            ExpressionAttributeNames={
                "#count": "count",
                "#ttl": "expiresAt",
            },
            ExpressionAttributeValues={
                ":one": 1,
                ":ttl": window_start + (window_seconds * 2),
            },
            ReturnValues="UPDATED_NEW",
        )
        count = response["Attributes"]["count"]
        if isinstance(count, Decimal):
            count = int(count)
        return RateLimitDecision(
            allowed=count <= limit,
            remaining=max(limit - int(count), 0),
            retry_after=max(window_start + window_seconds - now, 1),
        )
