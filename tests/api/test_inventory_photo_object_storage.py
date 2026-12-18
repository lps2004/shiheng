"""G32 API proof: raw photo persistence and scoped retrieval via object storage."""

from __future__ import annotations

import base64
import hashlib
import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from shiheng.ai.fake import FakeVisionClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.application.ports import ObjectStorage
from shiheng.infrastructure.orm import AIRunRow
from shiheng.shared.errors import AIUnavailableError, StorageUnavailableError

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")
VISION_JSON = json.dumps(
    {"items": [{"food_id": "egg", "grams": 100, "confidence": 0.9}]}
)


class _MemoryObjectStorage(ObjectStorage):
    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.put_calls: list[str] = []
        self.delete_calls: list[str] = []
        self.fail_put = False
        self.fail_delete = False

    def put(self, key: str, data: bytes, *, content_type: str) -> None:
        self.put_calls.append(key)
        if self.fail_put:
            raise StorageUnavailableError("object storage write failed")
        self.objects[key] = (data, content_type)

    def get(self, key: str) -> bytes | None:
        item = self.objects.get(key)
        return None if item is None else item[0]

    def delete(self, key: str) -> None:
        self.delete_calls.append(key)
        if self.fail_delete:
            raise StorageUnavailableError("object storage delete failed")
        self.objects.pop(key, None)


class _FailingVisionClient:
    provider = "fake"
    model = "down-vision"

    def __init__(self) -> None:
        self.calls = 0

    def analyze(self, **kwargs: object) -> object:
        self.calls += 1
        raise AIUnavailableError("vision endpoint unreachable")


def _settings(temp_dir: Path, **overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": f"sqlite:///{temp_dir / 'api.db'}",
        "auto_create_tables": True,
        "default_time_limit_s": 3.0,
        "solver_workers": 1,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


def _upload_payload() -> dict[str, str]:
    return {
        "filename": "fridge.png",
        "mime_type": "image/png",
        "image_base64": PNG_B64,
    }


@contextmanager
def _app_client(
    temp_dir: Path,
    *,
    vision: object,
    storage: _MemoryObjectStorage | None = None,
    settings: Settings | None = None,
) -> Iterator[TestClient]:
    app = create_app(
        settings or _settings(temp_dir),
        vision=vision,  # type: ignore[arg-type]
        object_storage=storage,
    )
    with TestClient(app) as client:
        yield client


def _inventory(client: TestClient, household_id: str = "h1") -> list[dict[str, object]]:
    response = client.get(f"/api/v1/households/{household_id}")
    assert response.status_code == 200, response.text
    inventory = response.json()["inventory"]
    assert isinstance(inventory, list)
    return inventory  # type: ignore[return-value]


def _ai_run_count(client: TestClient) -> int:
    state = client.app.state.api_state  # type: ignore[attr-defined]
    with state.database.session() as session:
        return int(session.scalar(select(func.count()).select_from(AIRunRow)) or 0)


def _draft_ids(client: TestClient, household_id: str = "h1") -> list[str]:
    response = client.get(f"/api/v1/households/{household_id}/inventory-photos")
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()]


def test_analyze_stores_original_bytes_and_scoped_image_endpoint_serves_them() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    storage = _MemoryObjectStorage()
    try:
        with _app_client(
            directory,
            vision=FakeVisionClient([VISION_JSON]),
            storage=storage,
        ) as client:
            baseline = _inventory(client)
            analyzed = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert analyzed.status_code == 201, analyzed.text
            draft = analyzed.json()
            draft_id = draft["id"]
            object_key = f"inventory-photos/{draft_id}.png"
            assert draft["image_object_key"] == object_key
            assert draft["image_sha256"] == hashlib.sha256(PNG_BYTES).hexdigest()
            assert storage.objects == {object_key: (PNG_BYTES, "image/png")}
            assert storage.put_calls == [object_key]
            assert _inventory(client) == baseline

            detail = client.get(f"/api/v1/households/h1/inventory-photos/{draft_id}")
            assert detail.status_code == 200
            assert detail.json()["image_object_key"] == object_key

            image = client.get(
                f"/api/v1/households/h1/inventory-photos/{draft_id}/image"
            )
            assert image.status_code == 200, image.text
            assert image.content == PNG_BYTES
            assert image.headers["content-type"] == "image/png"
            assert image.headers["cache-control"] == "private, no-store"
            assert image.headers["x-content-type-options"] == "nosniff"

            cross_household = client.get(
                f"/api/v1/households/h2/inventory-photos/{draft_id}/image"
            )
            assert cross_household.status_code == 404
            assert cross_household.json()["error"]["code"] == "NOT_FOUND"
            assert storage.objects == {object_key: (PNG_BYTES, "image/png")}
            assert _ai_run_count(client) == 1
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_disabled_storage_keeps_legacy_draft_without_image_endpoint() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    try:
        with _app_client(directory, vision=FakeVisionClient([VISION_JSON])) as client:
            analyzed = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert analyzed.status_code == 201, analyzed.text
            draft = analyzed.json()
            assert draft["image_object_key"] is None
            assert draft["image_sha256"]

            image = client.get(
                f"/api/v1/households/h1/inventory-photos/{draft['id']}/image"
            )
            assert image.status_code == 404
            assert image.json()["error"]["code"] == "NOT_FOUND"
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_storage_put_failure_rejects_before_vision_call_and_leaves_no_state() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    storage = _MemoryObjectStorage()
    storage.fail_put = True
    fake = FakeVisionClient([VISION_JSON])
    try:
        with _app_client(directory, vision=fake, storage=storage) as client:
            baseline = _inventory(client)
            response = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert response.status_code == 503, response.text
            assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
            assert fake.calls == []
            assert _draft_ids(client) == []
            assert _ai_run_count(client) == 0
            assert _inventory(client) == baseline
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_vision_failure_cleans_up_stored_image_and_leaves_no_state() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    storage = _MemoryObjectStorage()
    vision = _FailingVisionClient()
    try:
        with _app_client(directory, vision=vision, storage=storage) as client:
            baseline = _inventory(client)
            response = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert response.status_code == 503, response.text
            assert response.json()["error"]["code"] == "AI_UNAVAILABLE"
            assert vision.calls == 1
            assert storage.objects == {}
            assert len(storage.delete_calls) == 1
            assert _draft_ids(client) == []
            assert _ai_run_count(client) == 0
            assert _inventory(client) == baseline
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_restart_reads_persisted_object_key_and_rejects_tampered_or_missing_data() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    storage = _MemoryObjectStorage()
    settings = _settings(directory)
    try:
        with _app_client(
            directory,
            vision=FakeVisionClient([VISION_JSON]),
            storage=storage,
            settings=settings,
        ) as first_client:
            response = first_client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert response.status_code == 201, response.text
            draft_id = response.json()["id"]
            object_key = response.json()["image_object_key"]

        with _app_client(
            directory,
            vision=FakeVisionClient([]),
            storage=storage,
            settings=settings,
        ) as second_client:
            persisted = second_client.get(
                f"/api/v1/households/h1/inventory-photos/{draft_id}"
            )
            assert persisted.status_code == 200
            assert persisted.json()["image_object_key"] == object_key
            image = second_client.get(
                f"/api/v1/households/h1/inventory-photos/{draft_id}/image"
            )
            assert image.status_code == 200
            assert image.content == PNG_BYTES

            original = storage.objects[object_key]
            storage.objects[object_key] = (b"tampered-bytes", "image/png")
            tampered = second_client.get(
                f"/api/v1/households/h1/inventory-photos/{draft_id}/image"
            )
            assert tampered.status_code == 503
            assert tampered.json()["error"]["code"] == "STORAGE_UNAVAILABLE"

            del storage.objects[object_key]
            missing = second_client.get(
                f"/api/v1/households/h1/inventory-photos/{draft_id}/image"
            )
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "NOT_FOUND"
            storage.objects[object_key] = original

        with _app_client(
            directory,
            vision=FakeVisionClient([]),
            storage=None,
            settings=settings,
        ) as unconfigured_client:
            unavailable = unconfigured_client.get(
                f"/api/v1/households/h1/inventory-photos/{draft_id}/image"
            )
            assert unavailable.status_code == 503
            assert unavailable.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_discard_removes_stored_original_and_image_becomes_unavailable() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    storage = _MemoryObjectStorage()
    try:
        with _app_client(
            directory,
            vision=FakeVisionClient([VISION_JSON]),
            storage=storage,
        ) as client:
            analyzed = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert analyzed.status_code == 201, analyzed.text
            draft = analyzed.json()
            object_key = draft["image_object_key"]
            assert object_key in storage.objects

            discarded = client.post(
                f"/api/v1/households/h1/inventory-photos/{draft['id']}/discard"
            )
            assert discarded.status_code == 200, discarded.text
            assert discarded.json()["status"] == "discarded"
            assert object_key not in storage.objects
            assert storage.delete_calls == [object_key]

            image = client.get(
                f"/api/v1/households/h1/inventory-photos/{draft['id']}/image"
            )
            assert image.status_code == 404
            assert image.json()["error"]["code"] == "NOT_FOUND"
    finally:
        shutil.rmtree(directory, ignore_errors=True)


def test_unknown_backend_is_rejected_at_startup() -> None:
    directory = Path(tempfile.mkdtemp(prefix="shiheng-g32-api-", dir=Path("tests")))
    try:
        settings = _settings(directory, object_storage_backend="s3-unknown")
        try:
            with _app_client(
                directory,
                vision=FakeVisionClient([]),
                settings=settings,
            ):
                raise AssertionError("create_app should reject unsupported backend")
        except ValueError as exc:
            assert "unsupported object storage backend" in str(exc)
    finally:
        shutil.rmtree(directory, ignore_errors=True)