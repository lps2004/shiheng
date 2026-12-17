"""G25 API proof for FR-H-06 inventory photo endpoints."""

from __future__ import annotations

import base64
import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from shiheng.ai.embeddings import HashingEmbeddingClient
from shiheng.ai.fake import FakeVisionClient
from shiheng.api.config import Settings
from shiheng.api.main import create_app
from shiheng.infrastructure.orm import AIRunRow
from shiheng.shared.errors import AIUnavailableError

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
PNG_B64 = base64.b64encode(PNG_BYTES).decode("ascii")


def _upload_payload(
    data: bytes = PNG_BYTES, *, mime: str = "image/png"
) -> dict[str, str]:
    return {
        "filename": "fridge.png",
        "mime_type": mime,
        "image_base64": base64.b64encode(data).decode("ascii"),
    }


class _FailingVisionClient:
    provider = "fake"
    model = "down-vision"

    def analyze(self, **kwargs: object) -> object:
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


@contextmanager
def _app_client(
    *,
    vision: object | None = None,
    settings: Settings | None = None,
    temp_dir: Path | None = None,
) -> Iterator[TestClient]:
    owned = temp_dir is None
    directory = temp_dir or Path(
        tempfile.mkdtemp(prefix="shiheng-g25-api-", dir=Path("tests"))
    )
    resolved = settings or _settings(directory)
    try:
        app = create_app(
            resolved,
            vision=vision if vision is not None else FakeVisionClient([]),
        )
        with TestClient(app) as client:
            yield client
    finally:
        if owned:
            shutil.rmtree(directory, ignore_errors=True)


def _household(client: TestClient, household_id: str = "h1") -> dict[str, object]:
    response = client.get(f"/api/v1/households/{household_id}")
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def _inventory(client: TestClient, household_id: str = "h1") -> list[dict[str, object]]:
    household = _household(client, household_id)
    inventory = household["inventory"]
    assert isinstance(inventory, list)
    return inventory  # type: ignore[return-value]


def _ai_run_count(client: TestClient) -> int:
    state = client.app.state.api_state  # type: ignore[attr-defined]
    with state.database.session() as session:
        return int(session.scalar(select(func.count()).select_from(AIRunRow)) or 0)


def test_analyze_creates_draft_and_confirm_requires_ack_before_any_stock_change() -> None:
    fake = FakeVisionClient(
        [
            json.dumps(
                {
                    "items": [
                        {"food_id": "rice", "grams": 600, "confidence": 0.6},
                        {"food_id": "egg", "grams": 100, "confidence": 0.9},
                        {"food_id": "rice", "grams": 200, "confidence": 0.8},
                    ]
                }
            )
        ]
    )
    with _app_client(vision=fake) as client:
        baseline = _inventory(client)
        assert len(baseline) == 25
        assert _ai_run_count(client) == 0

        analyzed = client.post(
            "/api/v1/households/h1/inventory-photos/analyze",
            json=_upload_payload(),
        )
        assert analyzed.status_code == 201, analyzed.text
        draft = analyzed.json()
        assert draft["status"] == "awaiting_confirmation"
        assert draft["resolved_at"] is None
        assert draft["provider"] == "fake"
        assert draft["model"] == "fixture-vision-v1"
        assert draft["image_mime"] == "image/png"
        assert draft["image_bytes"] == len(PNG_BYTES)
        assert draft["items"] == [
            {
                "food_id": "egg",
                "name": "鸡蛋",
                "grams": 100.0,
                "confidence": 0.9,
                "requires_confirmation": False,
            },
            {
                "food_id": "rice",
                "name": "大米",
                "grams": 800.0,
                "confidence": 0.6,
                "requires_confirmation": True,
            },
        ]
        assert _ai_run_count(client) == 1
        assert len(fake.calls) == 1
        assert _inventory(client) == baseline

        listed = client.get("/api/v1/households/h1/inventory-photos")
        assert listed.status_code == 200
        assert [row["id"] for row in listed.json()] == [draft["id"]]
        detail = client.get(f"/api/v1/households/h1/inventory-photos/{draft['id']}")
        assert detail.status_code == 200
        assert detail.json() == draft

        missing_ack = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/confirm",
            json={
                "items": [
                    {"food_id": "egg", "grams": 100},
                    {"food_id": "rice", "grams": 800},
                ]
            },
        )
        assert missing_ack.status_code == 422, missing_ack.text
        assert missing_ack.json()["error"]["code"] == "VALIDATION_ERROR"
        assert missing_ack.json()["error"]["details"]["food_ids"] == ["rice"]
        assert (
            client.get(f"/api/v1/households/h1/inventory-photos/{draft['id']}").json()[
                "status"
            ]
            == "awaiting_confirmation"
        )
        assert _inventory(client) == baseline

        confirmed = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/confirm",
            json={
                "items": [
                    {"food_id": "egg", "grams": 100, "expires_in_days": 5},
                    {
                        "food_id": "rice",
                        "grams": 800,
                        "expires_in_days": 5,
                        "acknowledge_low_confidence": True,
                    },
                ]
            },
        )
        assert confirmed.status_code == 200, confirmed.text
        body = confirmed.json()
        assert body["draft"]["id"] == draft["id"]
        assert body["draft"]["status"] == "confirmed"
        assert body["draft"]["resolved_at"] is not None
        assert [(lot["food_id"], lot["grams"]) for lot in body["added_lots"]] == [
            ("egg", 100.0),
            ("rice", 800.0),
        ]
        assert all(lot["source"] == "photo" for lot in body["added_lots"])
        assert all(lot["draft_id"] == draft["id"] for lot in body["added_lots"])

        after = _inventory(client)
        assert len(after) == 27
        assert sum(
            float(lot["grams"]) for lot in after if lot["food_id"] == "rice"
        ) == 20800.0
        assert sum(
            float(lot["grams"]) for lot in after if lot["food_id"] == "egg"
        ) == 20100.0
        summary = client.get("/api/v1/households").json()
        assert [row["inventory_lots"] for row in summary if row["id"] == "h1"] == [27]

        second = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/confirm",
            json={
                "items": [
                    {
                        "food_id": "rice",
                        "grams": 100,
                        "acknowledge_low_confidence": True,
                    }
                ]
            },
        )
        assert second.status_code == 409, second.text
        assert second.json()["error"]["code"] == "CONFLICT"
        discarded_confirmed = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/discard"
        )
        assert discarded_confirmed.status_code == 409
        assert len(_inventory(client)) == 27
        assert _ai_run_count(client) == 1


def test_upload_guardrails_reject_before_vision_call_and_leave_no_draft() -> None:
    fake = FakeVisionClient(['{"items":[]}'])
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g25-api-", dir=Path("tests")))
    try:
        settings = _settings(temp_dir, vision_max_image_bytes=10)
        with _app_client(vision=fake, settings=settings, temp_dir=temp_dir) as client:
            bad_b64 = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json={
                    "filename": "bad.png",
                    "mime_type": "image/png",
                    "image_base64": "not-base64!!",
                },
            )
            assert bad_b64.status_code == 422, bad_b64.text
            assert bad_b64.json()["error"]["code"] == "VALIDATION_ERROR"

            mismatch = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(JPEG_BYTES, mime="image/png"),
            )
            assert mismatch.status_code == 422
            assert mismatch.json()["error"]["code"] == "VALIDATION_ERROR"

            too_big = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert too_big.status_code == 422
            assert "exceeds 10 bytes" in too_big.json()["error"]["message"]

            unsupported = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(mime="image/gif"),
            )
            assert unsupported.status_code == 422

            unknown_household = client.post(
                "/api/v1/households/h404/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert unknown_household.status_code == 404

            assert fake.calls == []
            assert client.get("/api/v1/households/h1/inventory-photos").json() == []
            assert _ai_run_count(client) == 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


@pytest.mark.parametrize(
    ("vision", "status_code", "code"),
    [
        (_FailingVisionClient(), 503, "AI_UNAVAILABLE"),
        (FakeVisionClient(["not json"]), 400, "AI_OUTPUT_INVALID"),
        (
            FakeVisionClient(
                [
                    json.dumps(
                        {
                            "items": [
                                {
                                    "food_id": "dragon_fruit",
                                    "grams": 100,
                                    "confidence": 0.9,
                                }
                            ]
                        }
                    )
                ]
            ),
            400,
            "AI_OUTPUT_INVALID",
        ),
    ],
)
def test_vision_failures_return_errors_without_draft_or_run(
    vision: object, status_code: int, code: str
) -> None:
    with _app_client(vision=vision) as client:
        response = client.post(
            "/api/v1/households/h1/inventory-photos/analyze",
            json=_upload_payload(),
        )
        assert response.status_code == status_code, response.text
        assert response.json()["error"]["code"] == code
        assert client.get("/api/v1/households/h1/inventory-photos").json() == []
        assert _ai_run_count(client) == 0
        assert len(_inventory(client)) == 25


def test_discard_and_cross_household_requests_have_no_side_effects() -> None:
    fake = FakeVisionClient(
        [
            json.dumps(
                {"items": [{"food_id": "rice", "grams": 400, "confidence": 0.9}]}
            )
        ]
    )
    with _app_client(vision=fake) as client:
        draft = client.post(
            "/api/v1/households/h1/inventory-photos/analyze",
            json=_upload_payload(),
        ).json()
        h2_baseline = _inventory(client, "h2")
        path = f"/api/v1/households/h2/inventory-photos/{draft['id']}"

        assert client.get(path).status_code == 404
        assert (
            client.post(
                f"{path}/confirm",
                json={"items": [{"food_id": "rice", "grams": 100}]},
            ).status_code
            == 404
        )
        assert client.post(f"{path}/discard").status_code == 404
        assert (
            client.get(f"/api/v1/households/h1/inventory-photos/{draft['id']}").json()[
                "status"
            ]
            == "awaiting_confirmation"
        )
        assert _inventory(client, "h2") == h2_baseline

        discarded = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/discard"
        )
        assert discarded.status_code == 200, discarded.text
        assert discarded.json()["status"] == "discarded"
        assert discarded.json()["resolved_at"] is not None

        confirm_after = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/confirm",
            json={"items": [{"food_id": "rice", "grams": 100}]},
        )
        assert confirm_after.status_code == 409
        again = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/discard"
        )
        assert again.status_code == 200
        assert again.json()["status"] == "discarded"
        assert len(_inventory(client)) == 25


def test_confirm_rejects_unknown_food_without_mutating_draft() -> None:
    fake = FakeVisionClient(
        [
            json.dumps(
                {"items": [{"food_id": "rice", "grams": 300, "confidence": 0.9}]}
            )
        ]
    )
    with _app_client(vision=fake) as client:
        draft = client.post(
            "/api/v1/households/h1/inventory-photos/analyze",
            json=_upload_payload(),
        ).json()
        response = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/confirm",
            json={"items": [{"food_id": "not_a_food", "grams": 100}]},
        )
        assert response.status_code == 404, response.text
        assert (
            client.get(f"/api/v1/households/h1/inventory-photos/{draft['id']}").json()[
                "status"
            ]
            == "awaiting_confirmation"
        )
        assert len(_inventory(client)) == 25


def test_unconfirmed_draft_does_not_enter_plan_and_confirmed_stock_does() -> None:
    fake = FakeVisionClient(
        [
            json.dumps(
                {"items": [{"food_id": "rice", "grams": 800, "confidence": 0.9}]}
            )
        ]
    )
    with _app_client(vision=fake) as client:
        state = client.app.state.api_state  # type: ignore[attr-defined]
        catalog = state.catalog
        household = catalog.household("h1")
        catalog.households["h1"] = household.model_copy(
            update={
                "inventory": [lot for lot in household.inventory if lot.food_id != "rice"]
            }
        )

        def plan_rice_row() -> dict[str, object]:
            response = client.post(
                "/api/v1/plans",
                json={"household_id": "h1", "time_limit_s": 2.0},
            )
            assert response.status_code == 201, response.text
            body = response.json()
            assert body["verified"] is True
            grocery = body["plan"]["grocery"]
            assert isinstance(grocery, dict)
            items = grocery["items"]
            assert isinstance(items, list)
            row = next(item for item in items if item["food_id"] == "rice")
            assert isinstance(row, dict)
            return row

        before = plan_rice_row()
        assert before["stock_g"] == 0
        assert before["stock_used_g"] == 0
        assert float(before["purchase_g"]) > 0  # type: ignore[arg-type]

        draft = client.post(
            "/api/v1/households/h1/inventory-photos/analyze",
            json=_upload_payload(),
        )
        assert draft.status_code == 201, draft.text
        pending_plan = plan_rice_row()
        assert pending_plan["stock_g"] == 0
        assert pending_plan["stock_used_g"] == 0
        assert pending_plan["purchase_g"] == before["purchase_g"]

        confirmed = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft.json()['id']}/confirm",
            json={"items": [{"food_id": "rice", "grams": 800}]},
        )
        assert confirmed.status_code == 200, confirmed.text
        after = plan_rice_row()
        assert after["stock_g"] == 800
        # The 2s CP-SAT plan may consume only part of the 800g rice stock
        # (CI observed 748.4g); assert the invariant rather than the chosen menu.
        assert 0 < float(after["stock_used_g"]) <= 800  # type: ignore[arg-type]
        assert float(after["stock_left_g"]) == pytest.approx(  # type: ignore[arg-type]
            800 - float(after["stock_used_g"])  # type: ignore[arg-type]
        )
        assert float(after["purchase_g"]) <= float(before["purchase_g"])  # type: ignore[arg-type]


def test_app_wires_configured_nvidia_vision_gateway(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}
    model = "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"

    def fake_post(url: str, **kwargs: object) -> httpx.Response:
        captured["url"] = url
        captured.update(kwargs)
        return httpx.Response(
            200,
            json={
                "model": model,
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "items": [
                                        {
                                            "food_id": "rice",
                                            "grams": 300,
                                            "confidence": 0.9,
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ],
            },
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr("shiheng.ai.ollama.httpx.post", fake_post)
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g25-nvidia-", dir=Path("tests")))
    try:
        settings = _settings(
            temp_dir,
            vision_base_url="https://integrate.api.nvidia.com/v1",
            vision_model=model,
            vision_timeout_s=45.0,
            vision_api_key="nvapi-test-key",
            vision_disable_thinking=True,
        )
        app = create_app(settings, embedder=HashingEmbeddingClient())
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            )
            assert response.status_code == 201, response.text
            draft = response.json()
        assert draft["provider"] == "openai_compatible"
        assert draft["model"] == model
        assert draft["items"][0]["food_id"] == "rice"
        assert draft["items"][0]["grams"] == 300.0
        assert captured["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
        assert captured["headers"] == {"Authorization": "Bearer nvapi-test-key"}
        assert captured["timeout"] == 45.0
        payload = captured["json"]
        assert isinstance(payload, dict)
        assert payload["model"] == model
        assert payload["chat_template_kwargs"] == {"enable_thinking": False}
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_confirmed_lots_survive_restart_and_are_not_reapplied_on_second_boot() -> None:
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g25-restart-", dir=Path("tests")))
    try:
        settings = _settings(temp_dir)
        fake = FakeVisionClient(
            [
                json.dumps(
                    {"items": [{"food_id": "rice", "grams": 300, "confidence": 0.9}]}
                ),
                json.dumps(
                    {"items": [{"food_id": "egg", "grams": 222, "confidence": 0.9}]}
                ),
            ]
        )
        with _app_client(vision=fake, settings=settings, temp_dir=temp_dir) as client:
            confirmed = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            ).json()
            ok = client.post(
                f"/api/v1/households/h1/inventory-photos/{confirmed['id']}/confirm",
                json={"items": [{"food_id": "rice", "grams": 300}]},
            )
            assert ok.status_code == 200, ok.text
            pending = client.post(
                "/api/v1/households/h1/inventory-photos/analyze",
                json=_upload_payload(),
            ).json()
            assert pending["status"] == "awaiting_confirmation"

        with _app_client(
            vision=FakeVisionClient([]), settings=settings, temp_dir=temp_dir
        ) as client:
            inventory = _inventory(client)
            assert len(inventory) == 26
            assert sum(
                float(lot["grams"]) for lot in inventory if lot["food_id"] == "rice"
            ) == 20300.0
            assert not any(
                lot["food_id"] == "egg" and float(lot["grams"]) == 222.0
                for lot in inventory
            )
            drafts = client.get("/api/v1/households/h1/inventory-photos").json()
            assert {row["id"]: row["status"] for row in drafts} == {
                confirmed["id"]: "confirmed",
                pending["id"]: "awaiting_confirmation",
            }

        with _app_client(
            vision=FakeVisionClient([]), settings=settings, temp_dir=temp_dir
        ) as client:
            inventory = _inventory(client)
            assert len(inventory) == 26
            assert sum(
                float(lot["grams"]) for lot in inventory if lot["food_id"] == "rice"
            ) == 20300.0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def test_analyze_filters_unknown_foods_and_returns_persisted_warning() -> None:
    fake = FakeVisionClient(
        [
            '{"items":['
            '{"food_id":"rice","grams":300,"confidence":0.9},'
            '{"food_id":"lime","grams":50,"confidence":0.8},'
            '{"food_id":"egg","grams":100,"confidence":0.9}'
            ']} trailing duplicate {"items":[]}'
        ]
    )
    with _app_client(vision=fake) as client:
        baseline = _inventory(client)
        response = client.post(
            "/api/v1/households/h1/inventory-photos/analyze",
            json=_upload_payload(),
        )
        assert response.status_code == 201, response.text
        draft = response.json()
        assert draft["status"] == "awaiting_confirmation"
        assert draft["unknown_food_ids"] == ["lime"]
        assert [(item["food_id"], item["grams"]) for item in draft["items"]] == [
            ("egg", 100.0),
            ("rice", 300.0),
        ]
        detail = client.get(f"/api/v1/households/h1/inventory-photos/{draft['id']}")
        assert detail.status_code == 200
        assert detail.json() == draft
        listed = client.get("/api/v1/households/h1/inventory-photos")
        assert listed.status_code == 200
        assert listed.json()[0]["unknown_food_ids"] == ["lime"]

        state = client.app.state.api_state  # type: ignore[attr-defined]
        with state.database.session() as session:
            runs = session.scalars(select(AIRunRow)).all()
        assert len(runs) == 1
        assert runs[0].output["unknown_food_ids"] == ["lime"]
        assert [item["food_id"] for item in runs[0].output["items"]] == ["egg", "rice"]
        assert _inventory(client) == baseline

        confirmed = client.post(
            f"/api/v1/households/h1/inventory-photos/{draft['id']}/confirm",
            json={
                "items": [
                    {"food_id": "egg", "grams": 100},
                    {"food_id": "rice", "grams": 300},
                ]
            },
        )
        assert confirmed.status_code == 200, confirmed.text
        after = _inventory(client)
        assert sum(
            float(lot["grams"]) for lot in after if lot["food_id"] == "rice"
        ) == 20300.0
        assert not any(
            lot["food_id"] == "lime" or float(lot["grams"]) == 50.0 for lot in after
        )