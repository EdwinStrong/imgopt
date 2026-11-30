from __future__ import annotations

from threading import Lock

import boto3


class SsmParameterStore:
    def __init__(self, *, region: str, endpoint_url: str | None = None) -> None:
        self._client = boto3.client(
            "ssm",
            region_name=region,
            endpoint_url=endpoint_url,
        )
        self._cache: dict[str, str] = {}
        self._lock = Lock()

    def get(self, name: str) -> str:
        with self._lock:
            cached = self._cache.get(name)
        if cached is not None:
            return cached

        response = self._client.get_parameter(Name=name, WithDecryption=True)
        value = response["Parameter"]["Value"]
        with self._lock:
            self._cache[name] = value
        return value
