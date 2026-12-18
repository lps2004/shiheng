"""MinIO/S3-compatible object storage adapter for persisted raw assets."""

from __future__ import annotations

import io
import time

from minio import Minio
from minio.error import S3Error

from shiheng.application.ports import ObjectStorage
from shiheng.shared.errors import StorageUnavailableError

_BUCKET_ALREADY_EXISTS = frozenset({"BucketAlreadyExists", "BucketAlreadyOwnedByYou"})
_MISSING_OBJECT_CODES = frozenset({"NoSuchKey", "NoSuchObject", "NoSuchBucket"})


class MinioObjectStorage(ObjectStorage):
    """Store immutable object bytes in a single MinIO bucket."""

    def __init__(
        self,
        *,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        secure: bool = False,
        client: Minio | None = None,
    ) -> None:
        if not endpoint.strip():
            raise ValueError("minio endpoint must not be empty")
        if not bucket.strip():
            raise ValueError("minio bucket must not be empty")
        self._bucket = bucket
        self._client = client or Minio(
            endpoint,
            access_key=access_key,
            secret_key=secret_key,
            secure=secure,
        )

    @property
    def bucket(self) -> str:
        return self._bucket

    def ensure_bucket(self, *, attempts: int = 1, delay_s: float = 0.0) -> None:
        """Create the configured bucket if absent, retrying startup races."""
        if attempts < 1:
            raise ValueError("attempts must be at least 1")
        if delay_s < 0:
            raise ValueError("delay_s must not be negative")
        for attempt in range(attempts):
            try:
                if not self._client.bucket_exists(self._bucket):
                    self._client.make_bucket(self._bucket)
                return
            except S3Error as exc:
                if exc.code in _BUCKET_ALREADY_EXISTS:
                    return
                if attempt + 1 >= attempts:
                    raise StorageUnavailableError(
                        "object storage bucket is unavailable"
                    ) from exc
            except Exception as exc:
                if attempt + 1 >= attempts:
                    raise StorageUnavailableError(
                        "object storage bucket is unavailable"
                    ) from exc
            if delay_s > 0:
                time.sleep(delay_s)

    def put(self, key: str, data: bytes, *, content_type: str) -> None:
        try:
            self._client.put_object(
                self._bucket,
                key,
                io.BytesIO(data),
                length=len(data),
                content_type=content_type,
            )
        except Exception as exc:
            raise StorageUnavailableError("object storage write failed") from exc

    def get(self, key: str) -> bytes | None:
        try:
            response = self._client.get_object(self._bucket, key)
        except S3Error as exc:
            if exc.code in _MISSING_OBJECT_CODES:
                return None
            raise StorageUnavailableError("object storage read failed") from exc
        except Exception as exc:
            raise StorageUnavailableError("object storage read failed") from exc
        try:
            data: bytes = response.read()
            return data
        except Exception as exc:
            raise StorageUnavailableError("object storage read failed") from exc
        finally:
            response.close()
            response.release_conn()

    def delete(self, key: str) -> None:
        try:
            self._client.remove_object(self._bucket, key)
        except S3Error as exc:
            if exc.code in _MISSING_OBJECT_CODES:
                return
            raise StorageUnavailableError("object storage delete failed") from exc
        except Exception as exc:
            raise StorageUnavailableError("object storage delete failed") from exc