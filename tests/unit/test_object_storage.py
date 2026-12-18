"""G32 unit tests for the MinIO object storage adapter."""

from __future__ import annotations

from typing import Any, cast

import pytest
from minio import Minio
from minio.error import S3Error

from shiheng.infrastructure.object_storage import MinioObjectStorage
from shiheng.shared.errors import StorageUnavailableError


def _s3_error(code: str) -> S3Error:
    return S3Error(object(), code, "test error", "resource", "req", "host", "bkt", "key")  # type: ignore[arg-type]


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload
        self.closed = False
        self.released = False

    def read(self) -> bytes:
        return self._payload

    def close(self) -> None:
        self.closed = True

    def release_conn(self) -> None:
        self.released = True


class _FakeMinio:
    def __init__(self) -> None:
        self.exists = False
        self.bucket_exists_errors: list[Exception] = []
        self.make_bucket_errors: list[Exception] = []
        self.bucket_exists_calls = 0
        self.make_bucket_calls: list[str] = []
        self.objects: dict[tuple[str, str], bytes] = {}
        self.put_calls: list[dict[str, Any]] = []
        self.get_errors: dict[str, Exception] = {}
        self.put_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.responses: list[_FakeResponse] = []

    def bucket_exists(self, bucket: str) -> bool:
        self.bucket_exists_calls += 1
        if self.bucket_exists_errors:
            raise self.bucket_exists_errors.pop(0)
        return self.exists

    def make_bucket(self, bucket: str) -> None:
        self.make_bucket_calls.append(bucket)
        if self.make_bucket_errors:
            raise self.make_bucket_errors.pop(0)
        self.exists = True

    def put_object(
        self,
        bucket: str,
        key: str,
        data: Any,
        *,
        length: int,
        content_type: str = "application/octet-stream",
    ) -> None:
        payload = data.read()
        self.put_calls.append(
            {
                "bucket": bucket,
                "key": key,
                "payload": payload,
                "length": length,
                "content_type": content_type,
            }
        )
        if self.put_error is not None:
            raise self.put_error
        self.objects[(bucket, key)] = payload

    def get_object(self, bucket: str, key: str) -> _FakeResponse:
        if key in self.get_errors:
            raise self.get_errors[key]
        if (bucket, key) not in self.objects:
            raise _s3_error("NoSuchKey")
        response = _FakeResponse(self.objects[(bucket, key)])
        self.responses.append(response)
        return response

    def remove_object(self, bucket: str, key: str) -> None:
        if self.delete_error is not None:
            raise self.delete_error
        self.objects.pop((bucket, key), None)


def _storage(client: _FakeMinio) -> MinioObjectStorage:
    return MinioObjectStorage(
        endpoint="minio:9000",
        access_key="key",
        secret_key="secret",
        bucket="shiheng-test",
        client=cast(Minio, client),
    )


def test_ensure_bucket_creates_once_and_tolerates_existing_race() -> None:
    client = _FakeMinio()
    storage = _storage(client)
    assert storage.bucket == "shiheng-test"

    storage.ensure_bucket()
    assert client.make_bucket_calls == ["shiheng-test"]

    storage.ensure_bucket()
    assert client.make_bucket_calls == ["shiheng-test"]

    raced = _FakeMinio()
    raced.make_bucket_errors = [_s3_error("BucketAlreadyOwnedByYou")]
    _storage(raced).ensure_bucket()
    assert raced.make_bucket_calls == ["shiheng-test"]


def test_ensure_bucket_retries_transient_failure_then_raises_storage_unavailable() -> None:
    client = _FakeMinio()
    client.bucket_exists_errors = [OSError("not ready"), OSError("still down")]

    with pytest.raises(StorageUnavailableError, match="bucket is unavailable"):
        _storage(client).ensure_bucket(attempts=2)

    assert client.bucket_exists_calls == 2


def test_put_writes_exact_bytes_and_maps_failures() -> None:
    client = _FakeMinio()
    storage = _storage(client)
    storage.put("inventory-photos/a.png", b"png-bytes", content_type="image/png")

    assert client.put_calls == [
        {
            "bucket": "shiheng-test",
            "key": "inventory-photos/a.png",
            "payload": b"png-bytes",
            "length": 9,
            "content_type": "image/png",
        }
    ]

    client.put_error = OSError("connection reset")
    with pytest.raises(StorageUnavailableError, match="write failed"):
        storage.put("inventory-photos/b.png", b"x", content_type="image/png")


def test_get_reads_and_closes_response_and_maps_missing_or_failed_reads() -> None:
    client = _FakeMinio()
    storage = _storage(client)
    client.objects[("shiheng-test", "inventory-photos/a.png")] = b"png-bytes"

    assert storage.get("inventory-photos/a.png") == b"png-bytes"
    assert len(client.responses) == 1
    assert client.responses[0].closed is True
    assert client.responses[0].released is True

    assert storage.get("inventory-photos/missing.png") is None

    client.get_errors["inventory-photos/denied.png"] = _s3_error("AccessDenied")
    with pytest.raises(StorageUnavailableError, match="read failed"):
        storage.get("inventory-photos/denied.png")


def test_delete_is_idempotent_for_missing_objects_and_maps_failures() -> None:
    client = _FakeMinio()
    storage = _storage(client)
    client.objects[("shiheng-test", "inventory-photos/a.png")] = b"bytes"

    storage.delete("inventory-photos/a.png")
    assert client.objects == {}
    storage.delete("inventory-photos/missing.png")

    client.delete_error = _s3_error("AccessDenied")
    with pytest.raises(StorageUnavailableError, match="delete failed"):
        storage.delete("inventory-photos/denied.png")