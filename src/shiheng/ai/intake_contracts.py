"""Contracts for the natural-language constraint understanding slice."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from shiheng.ai.contracts import AIResultMeta

AllergenCode = Literal["egg", "fish", "gluten", "milk", "shrimp", "soy"]
DietPatternCode = Literal["omnivore", "pescatarian", "vegetarian", "vegan"]
EquipmentCode = Literal["pot", "rice_cooker", "wok", "oven"]

ALLERGEN_CODES: tuple[str, ...] = ("egg", "fish", "gluten", "milk", "shrimp", "soy")
ALLERGEN_LABELS: dict[str, str] = {
    "egg": "鸡蛋",
    "fish": "鱼",
    "gluten": "小麦麸质",
    "milk": "牛奶",
    "shrimp": "虾",
    "soy": "大豆",
}
DIET_LABELS: dict[str, str] = {
    "omnivore": "杂食",
    "pescatarian": "可吃鱼虾",
    "vegetarian": "蛋奶素",
    "vegan": "纯素",
}
EQUIPMENT_LABELS: dict[str, str] = {
    "pot": "汤锅",
    "rice_cooker": "电饭煲",
    "wok": "炒锅",
    "oven": "烤箱",
}
CONFIDENCE_THRESHOLD = 0.75
MAX_QUESTIONS_PER_ROUND = 3
MAX_CLARIFICATION_ROUNDS = 2


class LLMAllergyMention(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: str | None = None
    allergen: AllergenCode
    confidence: float = Field(ge=0.0, le=1.0)


class LLMUnderstandingDraft(BaseModel):
    """Raw JSON shape the model must return (extra fields are rejected)."""

    model_config = ConfigDict(extra="forbid")

    allergies: list[LLMAllergyMention]
    unknown_allergens: list[str]
    weekly_budget_cny: float | None = Field(ge=30, le=50000)
    diet_pattern: DietPatternCode | None
    equipment: list[EquipmentCode] | None
    max_cook_minutes: int | None = Field(ge=5, le=240)
    preferences: list[str]
    confidence: dict[str, float]

    @field_validator("allergies", "unknown_allergens", "preferences", mode="before")
    @classmethod
    def _none_to_empty_list(cls, value: Any) -> Any:
        return [] if value is None else value

    @field_validator("confidence", mode="before")
    @classmethod
    def _none_to_empty_dict(cls, value: Any) -> Any:
        return {} if value is None else value

    @model_validator(mode="before")
    @classmethod
    def _reroute_unknown_allergens(cls, data: Any) -> Any:
        """Small models sometimes put an out-of-vocabulary term (e.g. 坚果) into
        `allergies[].allergen`. Route it to `unknown_allergens` instead of
        rejecting the whole extraction."""
        if not isinstance(data, dict):
            return data
        raw_allergies = data.get("allergies")
        if not isinstance(raw_allergies, list):
            return data
        kept: list[Any] = []
        moved: list[str] = []
        for item in raw_allergies:
            if isinstance(item, dict):
                allergen = item.get("allergen")
                if isinstance(allergen, str) and allergen not in ALLERGEN_CODES:
                    moved.append(allergen)
                    continue
            kept.append(item)
        if not moved:
            return data
        patched = dict(data)
        patched["allergies"] = kept
        existing = patched.get("unknown_allergens")
        merged: list[Any] = list(existing) if isinstance(existing, list) else []
        for term in moved:
            if term not in merged:
                merged.append(term)
        patched["unknown_allergens"] = merged
        return patched


class AllergyFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    member_id: str | None = None
    allergen: AllergenCode
    confidence: float = Field(default=0.8, ge=0.0, le=1.0)


class ConstraintDraft(BaseModel):
    """Validated constraint draft. Never contains nutrition numbers or recipes."""

    model_config = ConfigDict(extra="forbid")

    household_id: str
    allergies: list[AllergyFinding] = Field(default_factory=list)
    unknown_allergens: list[str] = Field(default_factory=list, max_length=5)
    weekly_budget_cny: float | None = Field(default=None, ge=30, le=50000)
    diet_pattern: DietPatternCode | None = None
    equipment: list[EquipmentCode] | None = None
    max_cook_minutes: int | None = Field(default=None, ge=5, le=240)
    preferences: list[str] = Field(default_factory=list, max_length=5)
    confidence: dict[str, float] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    source: Literal["llm", "rule"] = "llm"


class ClarificationQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    field: str
    question: str
    options: list[str] = Field(min_length=2, max_length=8)
    impact: Literal["high", "medium", "low"]
    round: int = Field(ge=1, le=2)
    reason: str


class IntakeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "needs_clarification", "needs_form"]
    round: int = Field(default=0, ge=0, le=2)
    draft: ConstraintDraft
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    guardrail_flags: list[str] = Field(default_factory=list)
    meta: AIResultMeta | None = None


class ClarifyAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    answer: str


class ClarifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str
    draft: ConstraintDraft
    questions: list[ClarificationQuestion]
    answers: list[ClarifyAnswer]
    round: int = Field(ge=1, le=2)
    guardrail_flags: list[str] = Field(default_factory=list)
    meta: AIResultMeta | None = None


class UnderstandRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str
    text: str = Field(min_length=1, max_length=2000)


class CommitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draft: ConstraintDraft


class CommitResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    household_id: str
    base_household_id: str
    name: str
    members: int
    weekly_budget_cny: float
    equipment: list[str]
    max_cook_minutes: int
    allergies: dict[str, list[str]]