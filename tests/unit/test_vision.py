"""G25 unit proof for FR-H-06 inventory photo recognition drafts."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest

from shiheng.ai.contracts import AIRun
from shiheng.ai.fake import FakeVisionClient
from shiheng.ai.vision import (
    InventoryPhotoService,
    build_vision_prompt,
    parse_vision_extraction,
    validate_image_upload,
)
from shiheng.ai.vision_contracts import (
    ConfirmInventoryItem,
    ConfirmInventoryPhotoRequest,
    InventoryLotRecord,
    InventoryPhotoDraft,
    InventoryPhotoUpload,
    VisionItem,
)
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.shared.errors import (
    AIOutputInvalidError,
    AIUnavailableError,
    ConflictError,
    NotFoundError,
    ValidationError,
)

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 16
WEBP_BYTES = b"RIFF\x10\x00\x00\x00WEBP" + b"\x00" * 8
NOW = datetime(2026, 12, 17, 8, 0, tzinfo=UTC)


def _catalog() -> Catalog:
    return Catalog.from_dir(default_fixture_dir())


def _upload(
    data: bytes = PNG_BYTES,
    *,
    mime: str = "image/png",
    filename: str = "fridge.png",
) -> InventoryPhotoUpload:
    return InventoryPhotoUpload(
        filename=filename,
        mime_type=mime,  # type: ignore[arg-type]
        image_base64=base64.b64encode(data).decode("ascii"),
    )


class MemoryPhotoRepo:
    def __init__(self) -> None:
        self.drafts: dict[str, InventoryPhotoDraft] = {}
        self.lots: list[InventoryLotRecord] = []

    def add_draft(self, draft: InventoryPhotoDraft) -> None:
        self.drafts[draft.id] = draft

    def get_draft(self, draft_id: str) -> InventoryPhotoDraft | None:
        return self.drafts.get(draft_id)

    def list_drafts(self, household_id: str) -> list[InventoryPhotoDraft]:
        rows = [d for d in self.drafts.values() if d.household_id == household_id]
        return sorted(rows, key=lambda d: (d.created_at, d.id), reverse=True)

    def discard_draft(self, draft: InventoryPhotoDraft) -> bool:
        row = self.drafts.get(draft.id)
        if row is None or row.status != "awaiting_confirmation":
            return False
        self.drafts[draft.id] = draft
        return True

    def confirm_draft(
        self, draft: InventoryPhotoDraft, lots: list[InventoryLotRecord]
    ) -> bool:
        row = self.drafts.get(draft.id)
        if row is None or row.status != "awaiting_confirmation":
            return False
        self.drafts[draft.id] = draft
        self.lots.extend(lots)
        return True

    def list_lots(self, household_id: str | None = None) -> list[InventoryLotRecord]:
        if household_id is None:
            return list(self.lots)
        return [lot for lot in self.lots if lot.household_id == household_id]


class MemoryAIRunRepo:
    def __init__(self) -> None:
        self.runs: list[AIRun] = []

    def add(self, run: AIRun) -> None:
        self.runs.append(run)

    def list_by_plan(self, plan_id: str) -> list[AIRun]:
        return [run for run in self.runs if run.plan_id == plan_id]


class FailingVisionClient:
    provider = "fake"
    model = "down-vision"

    def analyze(self, **kwargs: object) -> object:
        raise AIUnavailableError("vision endpoint unreachable")


def _service(
    catalog: Catalog,
    texts: list[str] | None = None,
    *,
    vision: object | None = None,
    repo: MemoryPhotoRepo | None = None,
    runs: MemoryAIRunRepo | None = None,
    threshold: float = 0.75,
    max_bytes: int = 5 * 1024 * 1024,
) -> tuple[InventoryPhotoService, MemoryPhotoRepo, MemoryAIRunRepo, FakeVisionClient]:
    fake = FakeVisionClient(texts or [])
    repo = repo or MemoryPhotoRepo()
    runs = runs or MemoryAIRunRepo()
    service = InventoryPhotoService(
        catalog,
        repo,
        runs,
        vision if vision is not None else fake,  # type: ignore[arg-type]
        confidence_threshold=threshold,
        max_image_bytes=max_bytes,
    )
    return service, repo, runs, fake


def _inventory_grams(catalog: Catalog, household_id: str = "h1") -> float:
    return sum(lot.grams for lot in catalog.household(household_id).inventory)


def test_validate_image_upload_accepts_supported_magic_and_rejects_bad_inputs() -> None:
    assert validate_image_upload(_upload(), max_bytes=1024) == PNG_BYTES
    assert (
        validate_image_upload(
            _upload(JPEG_BYTES, mime="image/jpeg", filename="a.jpg"), max_bytes=1024
        )
        == JPEG_BYTES
    )
    assert (
        validate_image_upload(
            _upload(WEBP_BYTES, mime="image/webp", filename="a.webp"), max_bytes=1024
        )
        == WEBP_BYTES
    )

    with pytest.raises(ValidationError, match="base64"):
        validate_image_upload(
            InventoryPhotoUpload(
                filename="bad.png",
                mime_type="image/png",
                image_base64="not-base64!!",
            )
        )
    with pytest.raises(ValidationError, match="does not match image/png"):
        validate_image_upload(_upload(JPEG_BYTES, mime="image/png"))
    with pytest.raises(ValidationError, match="exceeds 10 bytes"):
        validate_image_upload(_upload(), max_bytes=10)


def test_prompt_lists_every_catalog_food_and_parser_is_strict() -> None:
    catalog = _catalog()
    prompt = build_vision_prompt(catalog)
    assert len(catalog.foods) == 25
    for food_id in catalog.foods:
        assert f"- {food_id}: " in prompt
    assert '"items"' in prompt

    parsed = parse_vision_extraction(
        json.dumps({"items": [{"food_id": "rice", "grams": 500, "confidence": 0.9}]})
    )
    assert parsed.items == [VisionItem(food_id="rice", grams=500, confidence=0.9)]

    for invalid in (
        "not json",
        json.dumps({"items": [{"food_id": "rice", "grams": -1, "confidence": 0.9}]}),
        json.dumps(
            {
                "items": [
                    {
                        "food_id": "rice",
                        "grams": 100,
                        "confidence": 0.9,
                        "extra": True,
                    }
                ]
            }
        ),
        json.dumps({"items": [{"food_id": "rice", "grams": 100, "confidence": 1.2}]}),
    ):
        with pytest.raises(AIOutputInvalidError):
            parse_vision_extraction(invalid)


def test_analyze_creates_awaiting_draft_merges_duplicates_and_records_ai_run() -> None:
    catalog = _catalog()
    before = _inventory_grams(catalog)
    service, repo, runs, fake = _service(
        catalog,
        [
            json.dumps(
                {
                    "items": [
                        {"food_id": "rice", "grams": 300, "confidence": 0.9},
                        {"food_id": "rice", "grams": 200, "confidence": 0.6},
                        {"food_id": "egg", "grams": 120, "confidence": 0.75},
                    ]
                }
            )
        ],
    )
    draft = service.analyze("h1", _upload(), now=NOW)

    assert draft.status == "awaiting_confirmation"
    assert draft.resolved_at is None
    assert draft.provider == "fake"
    assert draft.model == "fixture-vision-v1"
    assert draft.image_sha256 == hashlib.sha256(PNG_BYTES).hexdigest()
    assert draft.image_mime == "image/png"
    assert draft.image_bytes == len(PNG_BYTES)
    assert [(i.food_id, i.grams, i.confidence, i.requires_confirmation) for i in draft.items] == [
        ("egg", 120.0, 0.75, False),
        ("rice", 500.0, 0.6, True),
    ]
    assert "image_base64" not in draft.model_dump()
    assert repo.drafts[draft.id] == draft
    assert _inventory_grams(catalog) == before
    assert len(catalog.household("h1").inventory) == 25
    assert len(fake.calls) == 1
    assert fake.calls[0][0] == "image/png"
    assert fake.calls[0][1] == len(PNG_BYTES)
    assert "rice" in fake.calls[0][3]
    assert len(runs.runs) == 1
    run = runs.runs[0]
    assert run.kind == "vision"
    assert run.plan_id is None
    assert run.prompt_version == "vision-inventory-v1"
    assert run.model == "fixture-vision-v1"
    assert run.output["draft_id"] == draft.id
    assert run.output["image_sha256"] == draft.image_sha256


@pytest.mark.parametrize(
    ("text", "error_type"),
    [
        ("not json", AIOutputInvalidError),
        (
            json.dumps(
                {"items": [{"food_id": "dragon_fruit", "grams": 100, "confidence": 0.9}]}
            ),
            AIOutputInvalidError,
        ),
        (
            json.dumps(
                {
                    "items": [
                        {"food_id": "rice", "grams": 3000, "confidence": 0.9},
                        {"food_id": "rice", "grams": 2500, "confidence": 0.9},
                    ]
                }
            ),
            AIOutputInvalidError,
        ),
    ],
)
def test_invalid_ai_output_leaves_no_draft_or_run(
    text: str, error_type: type[Exception]
) -> None:
    catalog = _catalog()
    before = _inventory_grams(catalog)
    service, repo, runs, _ = _service(catalog, [text])
    with pytest.raises(error_type):
        service.analyze("h1", _upload(), now=NOW)
    assert repo.drafts == {}
    assert runs.runs == []
    assert _inventory_grams(catalog) == before


def test_ai_unavailable_and_invalid_upload_leave_no_draft_or_run() -> None:
    catalog = _catalog()
    before = _inventory_grams(catalog)
    service, repo, runs, fake = _service(
        catalog, vision=FailingVisionClient()
    )
    with pytest.raises(AIUnavailableError):
        service.analyze("h1", _upload(), now=NOW)
    assert repo.drafts == {}
    assert runs.runs == []
    assert _inventory_grams(catalog) == before

    service2, repo2, runs2, fake2 = _service(catalog, ['{"items":[]}'])
    bad = InventoryPhotoUpload(
        filename="bad.png",
        mime_type="image/png",
        image_base64=base64.b64encode(JPEG_BYTES).decode("ascii"),
    )
    with pytest.raises(ValidationError, match="does not match image/png"):
        service2.analyze("h1", bad, now=NOW)
    assert fake2.calls == []
    assert repo2.drafts == {}
    assert runs2.runs == []
    assert fake.calls == []


def test_confirm_requires_low_confidence_ack_then_persists_and_appends_stock() -> None:
    catalog = _catalog()
    before = _inventory_grams(catalog)
    service, repo, _, _ = _service(
        catalog,
        [json.dumps({"items": [{"food_id": "rice", "grams": 800, "confidence": 0.5}]})],
    )
    draft = service.analyze("h1", _upload(), now=NOW)
    assert draft.items[0].requires_confirmation is True

    with pytest.raises(ValidationError, match="low-confidence items") as exc:
        service.confirm(
            "h1",
            draft.id,
            ConfirmInventoryPhotoRequest(
                items=[ConfirmInventoryItem(food_id="rice", grams=500)]
            ),
            now=NOW + timedelta(minutes=1),
        )
    assert exc.value.details["food_ids"] == ["rice"]
    assert repo.drafts[draft.id].status == "awaiting_confirmation"
    assert repo.lots == []
    assert _inventory_grams(catalog) == before
    assert len(catalog.household("h1").inventory) == 25

    response = service.confirm(
        "h1",
        draft.id,
        ConfirmInventoryPhotoRequest(
            items=[
                ConfirmInventoryItem(
                    food_id="rice",
                    grams=500,
                    expires_in_days=3,
                    acknowledge_low_confidence=True,
                )
            ]
        ),
        now=NOW + timedelta(minutes=2),
    )
    assert response.draft.status == "confirmed"
    assert response.draft.resolved_at == NOW + timedelta(minutes=2)
    assert len(response.added_lots) == 1
    lot = response.added_lots[0]
    assert lot.food_id == "rice"
    assert lot.name == catalog.food("rice").name
    assert lot.grams == 500
    assert lot.expires_in_days == 3
    assert lot.source == "photo"
    assert lot.draft_id == draft.id
    assert repo.drafts[draft.id].status == "confirmed"
    assert repo.lots == [lot]
    assert _inventory_grams(catalog) == before + 500
    assert len(catalog.household("h1").inventory) == 26
    last = catalog.household("h1").inventory[-1]
    assert last.food_id == "rice"
    assert last.grams == 500
    assert last.note == f"photo:{draft.id}"

    with pytest.raises(ConflictError):
        service.confirm(
            "h1",
            draft.id,
            ConfirmInventoryPhotoRequest(
                items=[
                    ConfirmInventoryItem(
                        food_id="rice", grams=100, acknowledge_low_confidence=True
                    )
                ]
            ),
        )
    with pytest.raises(ConflictError):
        service.discard("h1", draft.id)
    assert len(repo.lots) == 1
    assert _inventory_grams(catalog) == before + 500
    assert len(catalog.household("h1").inventory) == 26


def test_confirm_accepts_manual_replacement_and_discard_blocks_confirm() -> None:
    catalog = _catalog()
    service, repo, _, _ = _service(
        catalog,
        [
            json.dumps({"items": [{"food_id": "rice", "grams": 600, "confidence": 0.4}]}),
            json.dumps({"items": [{"food_id": "rice", "grams": 600, "confidence": 0.9}]}),
        ],
    )
    first = service.analyze("h1", _upload(), now=NOW)
    replaced = service.confirm(
        "h1",
        first.id,
        ConfirmInventoryPhotoRequest(
            items=[ConfirmInventoryItem(food_id="egg", grams=150)]
        ),
        now=NOW + timedelta(minutes=1),
    )
    assert replaced.draft.status == "confirmed"
    assert [lot.food_id for lot in replaced.added_lots] == ["egg"]
    assert replaced.added_lots[0].grams == 150

    second = service.analyze("h1", _upload(), now=NOW + timedelta(minutes=2))
    discarded = service.discard("h1", second.id, now=NOW + timedelta(minutes=3))
    assert discarded.status == "discarded"
    assert discarded.resolved_at == NOW + timedelta(minutes=3)
    again = service.discard("h1", second.id, now=NOW + timedelta(minutes=4))
    assert again == discarded
    with pytest.raises(ConflictError):
        service.confirm(
            "h1",
            second.id,
            ConfirmInventoryPhotoRequest(
                items=[ConfirmInventoryItem(food_id="rice", grams=100)]
            ),
        )
    assert len(repo.lots) == 1
    assert len(catalog.household("h1").inventory) == 26


def test_cross_household_access_is_not_found_and_has_no_side_effect() -> None:
    catalog = _catalog()
    service, repo, _, _ = _service(
        catalog,
        [json.dumps({"items": [{"food_id": "rice", "grams": 400, "confidence": 0.9}]})],
    )
    draft = service.analyze("h1", _upload(), now=NOW)
    h2_before = _inventory_grams(catalog, "h2")
    with pytest.raises(NotFoundError):
        service.get_draft("h2", draft.id)
    with pytest.raises(NotFoundError):
        service.confirm(
            "h2",
            draft.id,
            ConfirmInventoryPhotoRequest(
                items=[ConfirmInventoryItem(food_id="rice", grams=100)]
            ),
        )
    with pytest.raises(NotFoundError):
        service.discard("h2", draft.id)
    assert repo.drafts[draft.id].status == "awaiting_confirmation"
    assert repo.lots == []
    assert _inventory_grams(catalog, "h2") == h2_before
    assert len(catalog.household("h2").inventory) == 25


def test_load_persisted_inventory_applies_confirmed_lots_once_and_ignores_pending() -> None:
    catalog = _catalog()
    service, repo, runs, _ = _service(
        catalog,
        [
            json.dumps({"items": [{"food_id": "rice", "grams": 500, "confidence": 0.9}]}),
            json.dumps({"items": [{"food_id": "egg", "grams": 999, "confidence": 0.9}]}),
        ],
    )
    confirmed = service.analyze("h1", _upload(), now=NOW)
    service.confirm(
        "h1",
        confirmed.id,
        ConfirmInventoryPhotoRequest(
            items=[ConfirmInventoryItem(food_id="rice", grams=500)]
        ),
        now=NOW + timedelta(minutes=1),
    )
    pending = service.analyze("h1", _upload(), now=NOW + timedelta(minutes=2))
    assert pending.status == "awaiting_confirmation"

    restored_catalog = _catalog()
    restored = InventoryPhotoService(
        restored_catalog,
        repo,
        runs,
        FakeVisionClient([]),
    )
    assert _inventory_grams(restored_catalog) == 25 * 20000
    restored.load_persisted_inventory()
    assert _inventory_grams(restored_catalog) == 25 * 20000 + 500
    assert len(restored_catalog.household("h1").inventory) == 26
    restored.load_persisted_inventory()
    assert len(restored_catalog.household("h1").inventory) == 26
    assert not any(
        lot.food_id == "egg" and lot.grams == 999
        for lot in restored_catalog.household("h1").inventory
    )


def test_parse_vision_extraction_extracts_first_object_and_closes_truncated_brackets() -> None:
    body = '{"items":[{"food_id":"apple","grams":180,"confidence":0.98}]}'
    for text in (
        body + "}",
        body + "\n```",
        body + '\n```json\n{"items":[{"food_id":"banana","grams":100,"confidence":0.9}]}\n```',
        body + "\n" + body,
    ):
        parsed = parse_vision_extraction(text)
        assert [(i.food_id, i.grams, i.confidence) for i in parsed.items] == [
            ("apple", 180.0, 0.98)
        ]
    truncated_one = body[:-1]
    truncated_two = body[:-2]
    assert parse_vision_extraction(truncated_one).items[0].food_id == "apple"
    assert parse_vision_extraction(truncated_two).items[0].food_id == "apple"


def test_parse_vision_extraction_keeps_strict_schema_for_malformed_or_bad_values() -> None:
    for text in (
        "not json",
        '{"items":[{"food_id":"apple" "grams":180,"confidence":0.98}]}',
        '{"items":[{"food_id":"apple","grams":180',
        '{"items":[{"food_id":"apple","grams":180,"confidence":0.98},]}',
        '{"items":[{"food_id":"apple","grams":0,"confidence":0.0}]}',
        '{"items":[{"food_id":"apple","grams":100,"confidence":0.9,"extra":1}]}',
    ):
        with pytest.raises(AIOutputInvalidError):
            parse_vision_extraction(text)


def test_analyze_filters_unknown_foods_into_warning_and_only_keeps_known_items() -> None:
    catalog = _catalog()
    before = _inventory_grams(catalog)
    service, repo, runs, _ = _service(
        catalog,
        [
            '{"items":['
            '{"food_id":"apple","grams":150,"confidence":0.9},'
            '{"food_id":"dragon_fruit","grams":200,"confidence":0.9},'
            '{"food_id":"apple","grams":50,"confidence":0.6},'
            '{"food_id":"avocado","grams":100,"confidence":0.8}'
            ']} trailing text'
        ],
    )
    draft = service.analyze("h1", _upload(), now=NOW)
    assert draft.status == "awaiting_confirmation"
    assert [(i.food_id, i.grams, i.confidence) for i in draft.items] == [
        ("apple", 200.0, 0.6)
    ]
    assert draft.unknown_food_ids == ["avocado", "dragon_fruit"]
    assert repo.drafts[draft.id] == draft
    assert len(runs.runs) == 1
    assert runs.runs[0].output["unknown_food_ids"] == ["avocado", "dragon_fruit"]
    assert runs.runs[0].output["items"][0]["food_id"] == "apple"
    assert _inventory_grams(catalog) == before


def test_analyze_rejects_all_unknown_foods_without_creating_draft_or_run() -> None:
    catalog = _catalog()
    before = _inventory_grams(catalog)
    service, repo, runs, _ = _service(
        catalog,
        [
            json.dumps(
                {
                    "items": [
                        {"food_id": "avocado", "grams": 100, "confidence": 0.9},
                        {"food_id": "lime", "grams": 50, "confidence": 0.8},
                    ]
                }
            )
        ],
    )
    with pytest.raises(AIOutputInvalidError, match="no known catalog foods"):
        service.analyze("h1", _upload(), now=NOW)
    assert repo.drafts == {}
    assert runs.runs == []
    assert _inventory_grams(catalog) == before


def test_old_draft_payload_without_unknown_food_ids_defaults_to_empty() -> None:
    payload = InventoryPhotoDraft(
        id="vinv-old",
        household_id="h1",
        status="awaiting_confirmation",
        provider="fake",
        model="fixture-vision-v1",
        confidence_threshold=0.75,
        latency_ms=1,
        image_sha256="a" * 64,
        image_mime="image/png",
        image_bytes=1,
        items=[],
        created_at=NOW,
    ).model_dump(mode="json")
    payload.pop("unknown_food_ids")
    restored = InventoryPhotoDraft.model_validate(payload)
    assert restored.unknown_food_ids == []