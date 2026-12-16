"""Natural-language constraint understanding with clarification and guardrails.

The LLM only proposes a typed ``ConstraintDraft``. Guardrails, schema
validation, clarification templates and household derivation stay deterministic;
the CP-SAT solver and the independent Verifier remain the only authorities for
hard constraints once a plan is requested.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Literal
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.contracts import AIResultMeta, AIRun
from shiheng.ai.guardrails import inspect_input
from shiheng.ai.intake_contracts import (
    ALLERGEN_CODES,
    ALLERGEN_LABELS,
    CONFIDENCE_THRESHOLD,
    DIET_LABELS,
    MAX_CLARIFICATION_ROUNDS,
    MAX_QUESTIONS_PER_ROUND,
    AllergenCode,
    AllergyFinding,
    ClarificationQuestion,
    ClarifyAnswer,
    ConstraintDraft,
    IntakeResult,
    LLMUnderstandingDraft,
)
from shiheng.ai.parsing import parse_json_object
from shiheng.ai.ports import LLMClient, LLMResponse
from shiheng.ai.prompts import (
    INTAKE_PROMPT_VERSION,
    UNDERSTANDING_SYSTEM,
    build_understanding_prompt,
)
from shiheng.application.ports import AIRunRepository, HouseholdRepository
from shiheng.catalog.models import Household, Member
from shiheng.catalog.repository import Catalog
from shiheng.planning.candidates import DIET_RANK
from shiheng.shared.errors import (
    AIOutputInvalidError,
    AIUnavailableError,
    GuardrailBlockedError,
    ValidationError,
)

_KNOWN_ALLERGEN_KEYWORDS: dict[AllergenCode, tuple[str, ...]] = {
    "milk": ("牛奶", "乳制品", "乳糖", "酸奶", "奶酪", "奶制品"),
    "egg": ("鸡蛋", "蛋类", "蛋"),
    "shrimp": ("虾仁", "虾", "海鲜"),
    "fish": ("三文鱼", "鱼"),
    "gluten": ("小麦", "麸质", "面筋", "面粉", "面条"),
    "soy": ("大豆", "黄豆", "豆制品", "豆腐", "豆浆", "豆"),
}
_UNKNOWN_ALLERGEN_KEYWORDS: tuple[str, ...] = (
    "花生",
    "坚果",
    "腰果",
    "核桃",
    "杏仁",
    "芝麻",
    "芒果",
    "菠萝",
    "猕猴桃",
    "荞麦",
)
_MEMBER_ALIASES: dict[str, tuple[str, ...]] = {
    "丈夫": ("丈夫", "老公", "先生"),
    "妻子": ("妻子", "老婆", "太太"),
    "父亲": ("父亲", "爸爸", "孩他爸"),
    "母亲": ("母亲", "妈妈", "孩他妈"),
    "儿子": ("儿子", "男宝"),
    "女儿": ("女儿", "女宝"),
    "爷爷": ("爷爷", "祖父"),
    "奶奶": ("奶奶", "祖母"),
}
_CHILD_WORDS = ("孩子", "小孩", "宝宝", "娃")
_AVOID_WORDS = ("过敏", "不能吃", "不能喝", "忌口", "不能碰", "不舒服")
_EQUIP_KEYWORDS: dict[str, tuple[str, ...]] = {
    "oven": ("烤箱",),
    "rice_cooker": ("电饭煲", "电饭锅"),
    "wok": ("炒锅",),
    "pot": ("汤锅", "炖锅"),
}
_PREFERENCE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("少辣", r"少辣|不吃辣|别太辣|清淡点"),
    ("清淡", r"清淡|少油少盐"),
)
_DIET_TEXT_KEYWORDS: tuple[str, ...] = (
    "吃素",
    "素食",
    "纯素",
    "全素",
    "鱼素",
    "vegan",
    "不吃肉",
    "吃鱼不吃肉",
)
_EQUIP_TEXT_HINTS: tuple[str, ...] = ("没有", "只有", "不用", "没")
_LABEL_TO_ALLERGEN_CODE: dict[str, AllergenCode] = {
    "鸡蛋": "egg",
    "鱼": "fish",
    "小麦麸质": "gluten",
    "牛奶": "milk",
    "虾": "shrimp",
    "大豆": "soy",
}

_WEEKLY_BUDGET_RE = re.compile(
    r"(?:预算|每周|一周|一个星期|控制在|不超过|最多(?:花)?)[^0-9]{0,6}(\d{2,5})\s*(?:元|块)?"
)
_WEEKLY_BUDGET_SUFFIX_RE = re.compile(r"(\d{2,5})\s*(?:元|块)\s*(?:以内|左右|每周|/周|一周)")
_MONTHLY_BUDGET_RE = re.compile(
    r"(?:每?月|每个月)[^0-9]{0,6}(\d{2,5})|(\d{2,5})\s*(?:元|块)?\s*(?:每?月|一个月)"
)
_COOK_MINUTES_RE = re.compile(
    r"(?:做饭|做菜|下厨|烹饪)[^0-9]{0,6}(\d{1,3})\s*分钟|(\d{1,3})\s*分钟(?:以内|内)?\s*(?:做好|做完|搞定)"
)
_SENTENCE_SPLIT_RE = re.compile(r"[。；;!！?？\n]")


class IntakeService:
    def __init__(
        self,
        catalog: Catalog,
        household_repository: HouseholdRepository,
        ai_run_repository: AIRunRepository,
        llm: LLMClient,
    ) -> None:
        self._catalog = catalog
        self._households = household_repository
        self._runs = ai_run_repository
        self._llm = llm

    def load_persisted_households(self) -> None:
        for household in self._households.list_all():
            if household.id not in self._catalog.households:
                self._catalog.register_household(household)

    # ------------------------------------------------------------------ public
    def understand(self, household_id: str, text: str) -> IntakeResult:
        household = self._catalog.household(household_id)
        report = inspect_input(text)
        if not report.allowed:
            raise GuardrailBlockedError(
                "input blocked by guardrails: " + (report.blocked_reason or "unknown"),
                details={"reason": report.blocked_reason, "flags": list(report.flags)},
            )
        draft, response, fallback_reason = self._extract(household, report.redacted_text)
        run = self._record(
            household_id=household_id,
            source="fallback" if fallback_reason else "llm",
            fallback_reason=fallback_reason,
            response=response,
            output=draft.model_dump(mode="json"),
        )
        meta = self._meta(run, source="fallback" if fallback_reason else "llm")
        if draft.source == "rule":
            return IntakeResult(
                status="needs_form",
                round=0,
                draft=finalize_draft(draft, household),
                questions=[],
                guardrail_flags=list(report.flags),
                meta=meta,
            )
        questions = build_questions(draft, household, round_no=1)
        if questions:
            return IntakeResult(
                status="needs_clarification",
                round=1,
                draft=draft,
                questions=questions,
                guardrail_flags=list(report.flags),
                meta=meta,
            )
        return IntakeResult(
            status="ready",
            round=0,
            draft=finalize_draft(draft, household),
            questions=[],
            guardrail_flags=list(report.flags),
            meta=meta,
        )

    def clarify(
        self,
        household_id: str,
        draft: ConstraintDraft,
        questions: list[ClarificationQuestion],
        answers: list[ClarifyAnswer],
        round_no: int,
        *,
        guardrail_flags: list[str] | None = None,
        meta: AIResultMeta | None = None,
    ) -> IntakeResult:
        household = self._catalog.household(household_id)
        if draft.household_id != household_id:
            raise ValidationError("draft.household_id does not match request household_id")
        if round_no < 1 or round_no > MAX_CLARIFICATION_ROUNDS:
            raise ValidationError("round must be 1 or 2")
        question_by_id = {question.question_id: question for question in questions}
        answer_by_id = {item.question_id: item.answer for item in answers}
        unknown_ids = set(answer_by_id) - set(question_by_id)
        if unknown_ids:
            raise ValidationError("unknown question ids: " + ", ".join(sorted(unknown_ids)))
        current = draft
        for question_id, answer in answer_by_id.items():
            question = question_by_id[question_id]
            if answer not in question.options:
                raise ValidationError(f"answer for {question_id} is not one of the options")
            current = _apply_answer(current, question, answer, household)

        next_round = round_no + 1
        if next_round > MAX_CLARIFICATION_ROUNDS:
            return IntakeResult(
                status="needs_form",
                round=round_no,
                draft=current,
                questions=[],
                guardrail_flags=list(guardrail_flags or []),
                meta=meta,
            )
        remaining = build_questions(current, household, round_no=next_round)
        if remaining:
            return IntakeResult(
                status="needs_clarification",
                round=next_round,
                draft=current,
                questions=remaining,
                guardrail_flags=list(guardrail_flags or []),
                meta=meta,
            )
        return IntakeResult(
            status="ready",
            round=round_no,
            draft=finalize_draft(current, household),
            questions=[],
            guardrail_flags=list(guardrail_flags or []),
            meta=meta,
        )

    def commit(self, draft: ConstraintDraft) -> Household:
        household = self._catalog.household(draft.household_id)
        if draft.unknown_allergens:
            raise ValidationError(
                "unresolved unknown allergens: " + ", ".join(draft.unknown_allergens)
            )
        member_ids = {member.id for member in household.members}
        for finding in draft.allergies:
            if finding.member_id is None:
                if len(household.members) == 1:
                    continue
                raise ValidationError("allergy finding has no member_id")
            if finding.member_id not in member_ids:
                raise ValidationError(f"unknown member id in draft: {finding.member_id}")

        derived = derive_household(household, draft)
        self._households.add(derived, base_household_id=household.id)
        self._catalog.register_household(derived)
        return derived

    # ----------------------------------------------------------------- private
    def _extract(
        self, household: Household, text: str
    ) -> tuple[ConstraintDraft, LLMResponse | None, str | None]:
        prompt = build_understanding_prompt(self._catalog, household, text)
        last_response: LLMResponse | None = None
        for _attempt in range(2):
            try:
                response = self._llm.complete(
                    system=UNDERSTANDING_SYSTEM,
                    user=prompt,
                    temperature=0.0,
                    max_tokens=500,
                )
                last_response = response
                parsed = LLMUnderstandingDraft.model_validate(parse_json_object(response.text))
                return _draft_from_llm(parsed, household, text), response, None
            except AIUnavailableError:
                return rule_extract(text, household), last_response, "llm_unavailable"
            except (AIOutputInvalidError, PydanticValidationError):
                continue
        return rule_extract(text, household), last_response, "invalid_llm_output"

    def _record(
        self,
        *,
        household_id: str,
        source: str,
        fallback_reason: str | None,
        response: LLMResponse | None,
        output: dict[str, object],
    ) -> AIRun:
        run = AIRun(
            id=f"airun-{uuid4().hex[:12]}",
            plan_id=None,
            kind="understanding",
            provider=self._llm.provider,
            model=response.model if response else self._llm.model,
            prompt_version=INTAKE_PROMPT_VERSION,
            latency_ms=response.latency_ms if response else 0,
            prompt_tokens=response.prompt_tokens if response else None,
            completion_tokens=response.completion_tokens if response else None,
            source="fallback" if source == "fallback" else "llm",
            fallback_reason=fallback_reason,
            output={**output, "household_id": household_id},
        )
        self._runs.add(run)
        return run

    @staticmethod
    def _meta(run: AIRun, *, source: str) -> AIResultMeta:
        return AIResultMeta(
            run_id=run.id,
            source="fallback" if source == "fallback" else "llm",
            fallback_reason=run.fallback_reason,
            latency_ms=run.latency_ms,
            model=run.model,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
        )


# --------------------------------------------------------------------- helpers
def _member_aliases(household: Household) -> list[tuple[str, tuple[str, ...]]]:
    aliases: list[tuple[str, tuple[str, ...]]] = []
    for member in household.members:
        words: list[str] = [member.name]
        for key, synonyms in _MEMBER_ALIASES.items():
            if key in member.name:
                words.extend(synonyms)
        aliases.append((member.id, tuple(dict.fromkeys(words))))
    return aliases


def _attribute_member(text: str, household: Household) -> str | None:
    """Return the single member a sentence refers to, or None when ambiguous."""
    matched: list[str] = []
    for member_id, words in _member_aliases(household):
        if any(word in text for word in words):
            matched.append(member_id)
    if len(matched) == 1:
        return matched[0]
    if len(matched) > 1:
        return None
    children = [member for member in household.members if member.age < 18]
    if any(word in text for word in _CHILD_WORDS):
        if len(children) == 1:
            return children[0].id
        return None
    return None


def _split_sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE_SPLIT_RE.split(text) if part.strip()]


def _empty_confidence() -> dict[str, float]:
    return {
        "allergies": 0.0,
        "weekly_budget_cny": 0.0,
        "diet_pattern": 0.0,
        "equipment": 0.0,
        "max_cook_minutes": 0.0,
    }


def _missing_fields(draft: ConstraintDraft) -> list[str]:
    missing: list[str] = []
    if not draft.allergies:
        missing.append("allergies")
    if draft.weekly_budget_cny is None:
        missing.append("weekly_budget_cny")
    if draft.diet_pattern is None:
        missing.append("diet_pattern")
    if draft.equipment is None:
        missing.append("equipment")
    if draft.max_cook_minutes is None:
        missing.append("max_cook_minutes")
    return missing


def finalize_draft(draft: ConstraintDraft, household: Household) -> ConstraintDraft:
    findings = list(draft.allergies)
    if len(household.members) == 1:
        only = household.members[0].id
        findings = [
            finding.model_copy(update={"member_id": only})
            if finding.member_id is None
            else finding
            for finding in findings
        ]
    deduped: list[AllergyFinding] = []
    seen: set[tuple[str | None, str]] = set()
    for finding in findings:
        key = (finding.member_id, finding.allergen)
        if key not in seen:
            seen.add(key)
            deduped.append(finding)
    updated = draft.model_copy(update={"allergies": deduped})
    return updated.model_copy(update={"missing_fields": _missing_fields(updated)})


def _draft_from_llm(
    parsed: LLMUnderstandingDraft, household: Household, text: str
) -> ConstraintDraft:
    valid_members = {member.id for member in household.members}
    findings: list[AllergyFinding] = []
    for mention in parsed.allergies:
        if mention.member_id is not None and mention.member_id not in valid_members:
            raise AIOutputInvalidError(f"unknown member_id from LLM: {mention.member_id}")
        findings.append(
            AllergyFinding(
                member_id=mention.member_id,
                allergen=mention.allergen,
                confidence=mention.confidence,
            )
        )
    confidence: dict[str, float] = _empty_confidence()
    for key, value in parsed.confidence.items():
        if key not in confidence or not 0.0 <= value <= 1.0:
            raise AIOutputInvalidError(f"invalid confidence entry: {key}")
        confidence[key] = value
    unknown = [term.strip() for term in parsed.unknown_allergens if term.strip()][:5]
    preferences = [item.strip() for item in parsed.preferences if item.strip()][:5]
    draft = ConstraintDraft(
        household_id=household.id,
        allergies=findings,
        unknown_allergens=unknown,
        weekly_budget_cny=parsed.weekly_budget_cny,
        diet_pattern=parsed.diet_pattern,
        equipment=parsed.equipment,
        max_cook_minutes=parsed.max_cook_minutes,
        preferences=preferences,
        confidence=confidence,
        source="llm",
    )
    return _ground_llm_draft(draft, text, household)


def _member_grounded(text: str, household: Household, member_id: str | None) -> str | None:
    """Keep an LLM member attribution only when the text actually points at a member."""
    implied = _attribute_member(text, household)
    if implied is not None:
        return implied
    if member_id is None:
        return None
    for candidate_id, words in _member_aliases(household):
        if candidate_id == member_id:
            return member_id if any(word in text for word in words) else None
    return None


def _ground_llm_draft(draft: ConstraintDraft, text: str, household: Household) -> ConstraintDraft:
    """Drop or reconcile LLM-proposed fields that have no support in the user text.

    Small local models sometimes copy the household's current budget, cook
    time, equipment or allergies into the draft, confuse diet labels, or guess
    a family member. Every kept field must be grounded in the utterance.
    """
    confidence = dict(draft.confidence)
    updates: dict[str, Any] = {}
    lowered = text.lower()
    has_budget_signal = re.search(r"\d", text) is not None and any(
        token in lowered
        for token in ("预算", "元", "块", "¥", "￥", "rmb", "每周", "一周", "每个月", "每月")
    )
    if draft.weekly_budget_cny is not None and not has_budget_signal:
        updates["weekly_budget_cny"] = None
        confidence["weekly_budget_cny"] = 0.0
    monthly = _MONTHLY_BUDGET_RE.search(text)
    if monthly is not None:
        raw_amount = monthly.group(1) or monthly.group(2)
        if raw_amount is not None:
            weekly = round(float(raw_amount) / 4.3, 2)
            if 30 <= weekly <= 50000 and draft.weekly_budget_cny != weekly:
                updates["weekly_budget_cny"] = weekly
                confidence["weekly_budget_cny"] = min(confidence.get("weekly_budget_cny", 0.6), 0.6)
    has_cook_signal = re.search(r"\d+\s*(?:分钟|分|min)", text) is not None
    if draft.max_cook_minutes is not None and not has_cook_signal:
        updates["max_cook_minutes"] = None
        confidence["max_cook_minutes"] = 0.0
    explicit_diet: Literal["vegan", "vegetarian", "pescatarian"] | None = None
    if "纯素" in text or "全素" in text or "vegan" in lowered:
        explicit_diet = "vegan"
    elif "吃素" in text or "素食" in text:
        explicit_diet = "vegetarian"
    elif "鱼素" in text or "吃鱼不吃肉" in text:
        explicit_diet = "pescatarian"
    if explicit_diet is not None:
        if draft.diet_pattern != explicit_diet:
            updates["diet_pattern"] = explicit_diet
            confidence["diet_pattern"] = max(confidence.get("diet_pattern", 0.0), 0.85)
    elif not any(keyword in lowered for keyword in _DIET_TEXT_KEYWORDS) and draft.diet_pattern is not None:
        updates["diet_pattern"] = None
        confidence["diet_pattern"] = 0.0
    has_equipment_word = any(
        keyword in text for keywords in _EQUIP_KEYWORDS.values() for keyword in keywords
    )
    if draft.equipment is not None and not (
        has_equipment_word and any(hint in text for hint in _EQUIP_TEXT_HINTS)
    ):
        updates["equipment"] = None
        confidence["equipment"] = 0.0
    if not any(word in text for word in _AVOID_WORDS):
        if draft.allergies:
            updates["allergies"] = []
            confidence["allergies"] = 0.0
        grounded_unknown: list[str] = []
    else:
        grounded: list[AllergyFinding] = []
        for finding in draft.allergies:
            if not any(keyword in text for keyword in _KNOWN_ALLERGEN_KEYWORDS[finding.allergen]):
                continue
            member_id = _member_grounded(text, household, finding.member_id)
            grounded.append(finding.model_copy(update={"member_id": member_id}))
        grounded_unknown = []
        reclassified = False
        for term in draft.unknown_allergens:
            code = _LABEL_TO_ALLERGEN_CODE.get(term)
            if code is not None:
                if not any(keyword in text for keyword in _KNOWN_ALLERGEN_KEYWORDS[code]):
                    continue
                reclassified = True
                if not any(item.allergen == code for item in grounded):
                    grounded.append(
                        AllergyFinding(
                            member_id=_member_grounded(text, household, None),
                            allergen=code,
                            confidence=0.8,
                        )
                    )
                continue
            if term not in text:
                continue
            grounded_unknown.append(term)
        if grounded != draft.allergies:
            updates["allergies"] = grounded
            if not grounded:
                confidence["allergies"] = 0.0
        if reclassified:
            confidence["allergies"] = max(confidence.get("allergies", 0.0), 0.8)
            updates["allergies"] = grounded
    if grounded_unknown != draft.unknown_allergens:
        updates["unknown_allergens"] = grounded_unknown
    if updates:
        updates["confidence"] = confidence
        return draft.model_copy(update=updates)
    return draft


def rule_extract(text: str, household: Household) -> ConstraintDraft:
    """Deterministic fallback extractor: only high-precision patterns."""
    sentences = _split_sentences(text)
    findings: list[AllergyFinding] = []
    unknown: list[str] = []
    preferences: list[str] = []
    confidence = _empty_confidence()

    allergy_sentences = [s for s in sentences if any(word in s for word in _AVOID_WORDS)]
    for sentence in allergy_sentences:
        member_id = _attribute_member(sentence, household)
        for code, keywords in _KNOWN_ALLERGEN_KEYWORDS.items():
            if any(keyword in sentence for keyword in keywords):
                findings.append(
                    AllergyFinding(member_id=member_id, allergen=code, confidence=0.85)
                )
        for term in _UNKNOWN_ALLERGEN_KEYWORDS:
            if term in sentence and term not in unknown:
                unknown.append(term)
    if findings:
        confidence["allergies"] = 0.85

    weekly_budget: float | None = None
    monthly = _MONTHLY_BUDGET_RE.search(text)
    if monthly:
        raw = monthly.group(1) or monthly.group(2)
        if raw:
            weekly_budget = round(float(raw) / 4.3, 2)
            confidence["weekly_budget_cny"] = 0.55
    else:
        match = _WEEKLY_BUDGET_RE.search(text) or _WEEKLY_BUDGET_SUFFIX_RE.search(text)
        if match:
            weekly_budget = float(match.group(1))
            confidence["weekly_budget_cny"] = 0.85
    if weekly_budget is not None and not 30 <= weekly_budget <= 50000:
        weekly_budget = None
        confidence["weekly_budget_cny"] = 0.0

    diet: str | None = None
    if "纯素" in text or "全素" in text or "vegan" in text.lower():
        diet, confidence["diet_pattern"] = "vegan", 0.9
    elif "鱼素" in text or "吃鱼不吃肉" in text:
        diet, confidence["diet_pattern"] = "pescatarian", 0.85
    elif "吃素" in text or "素食" in text:
        diet, confidence["diet_pattern"] = "vegetarian", 0.85
    elif "不吃肉" in text:
        diet, confidence["diet_pattern"] = "vegetarian", 0.55

    max_minutes: int | None = None
    cook_match = _COOK_MINUTES_RE.search(text)
    if cook_match:
        raw_minutes = cook_match.group(1) or cook_match.group(2)
        if raw_minutes and 5 <= int(raw_minutes) <= 240:
            max_minutes = int(raw_minutes)
            confidence["max_cook_minutes"] = 0.85

    equipment: list[str] | None = None
    removed: set[str] = set()
    for equip_code, keywords in _EQUIP_KEYWORDS.items():
        for keyword in keywords:
            if f"没有{keyword}" in text or f"没{keyword}" in text or f"不用{keyword}" in text:
                removed.add(equip_code)
    only_match = re.search(r"只有([^。；;，,]{1,12})", text)
    if only_match:
        only_text = only_match.group(1)
        equipment = [
            equip_code
            for equip_code, keywords in _EQUIP_KEYWORDS.items()
            if any(keyword in only_text for keyword in keywords)
        ]
        confidence["equipment"] = 0.8 if equipment else 0.3
    elif removed:
        equipment = sorted(set(household.equipment) - removed)
        confidence["equipment"] = 0.85

    for label, pattern in _PREFERENCE_PATTERNS:
        if re.search(pattern, text) and label not in preferences:
            preferences.append(label)

    return ConstraintDraft(
        household_id=household.id,
        allergies=findings,
        unknown_allergens=unknown,
        weekly_budget_cny=weekly_budget,
        diet_pattern=diet,  # type: ignore[arg-type]
        equipment=equipment,  # type: ignore[arg-type]
        max_cook_minutes=max_minutes,
        preferences=preferences,
        confidence=confidence,
        source="rule",
    )


def _confirm_question(
    *,
    question_id: str,
    field: str,
    prompt: str,
    confirm_option: str,
    reject_option: str,
    impact: Literal["high", "medium", "low"],
    round_no: int,
    reason: str,
) -> ClarificationQuestion:
    return ClarificationQuestion(
        question_id=question_id,
        field=field,
        question=prompt,
        options=[confirm_option, reject_option],
        impact=impact,
        round=round_no,
        reason=reason,
    )


def build_questions(
    draft: ConstraintDraft, household: Household, *, round_no: int
) -> list[ClarificationQuestion]:
    """Deterministic clarification templates ordered by impact, max 3 per round."""
    high: list[ClarificationQuestion] = []
    medium: list[ClarificationQuestion] = []
    low: list[ClarificationQuestion] = []

    for index, term in enumerate(draft.unknown_allergens):
        options = [f"{ALLERGEN_LABELS[code]}({code})" for code in ALLERGEN_CODES]
        options.append("不是过敏，只是不爱吃")
        high.append(
            ClarificationQuestion(
                question_id=f"q-r{round_no}-unknown-{index}",
                field=f"unknown_allergens.{term}",
                question=(
                    f"你提到的「{term}」不在已知过敏原词表里，系统无法自动校验。"
                    "如果其实是下列常见过敏原之一请选择，否则选最后一项。"
                ),
                options=options,
                impact="high",
                round=round_no,
                reason="unknown_allergen",
            )
        )

    for index, finding in enumerate(draft.allergies):
        if finding.member_id is not None or len(household.members) <= 1:
            continue
        options = [f"{member.name}({member.id})" for member in household.members]
        options.append("全家")
        high.append(
            ClarificationQuestion(
                question_id=f"q-r{round_no}-allergy-member-{finding.allergen}-{index}",
                field=f"allergies.{finding.allergen}",
                question=(
                    f"谁对「{ALLERGEN_LABELS[finding.allergen]}」过敏？"
                    "请选择具体成员，或选择全家。"
                ),
                options=options,
                impact="high",
                round=round_no,
                reason="allergy_member_ambiguous",
            )
        )

    budget_conf = draft.confidence.get("weekly_budget_cny", 0.0)
    if draft.weekly_budget_cny is not None and budget_conf < CONFIDENCE_THRESHOLD:
        value = draft.weekly_budget_cny
        current = float(household.weekly_budget_cny)
        medium.append(
            _confirm_question(
                question_id=f"q-r{round_no}-budget",
                field="weekly_budget_cny",
                prompt=f"你说的预算折算为每周 ¥{value:.0f}，确认吗？",
                confirm_option=f"确认 ¥{value:.0f}/周",
                reject_option=f"沿用当前家庭预算 ¥{current:.0f}/周",
                impact="medium",
                round_no=round_no,
                reason="budget_low_confidence",
            )
        )

    diet_conf = draft.confidence.get("diet_pattern", 0.0)
    if draft.diet_pattern is not None and diet_conf < CONFIDENCE_THRESHOLD:
        label = DIET_LABELS[draft.diet_pattern]
        medium.append(
            _confirm_question(
                question_id=f"q-r{round_no}-diet",
                field="diet_pattern",
                prompt=f"饮食模式按「{label}」处理，对吗？",
                confirm_option="确认",
                reject_option="不限制，保持杂食",
                impact="medium",
                round_no=round_no,
                reason="diet_low_confidence",
            )
        )

    minutes_conf = draft.confidence.get("max_cook_minutes", 0.0)
    if draft.max_cook_minutes is not None and minutes_conf < CONFIDENCE_THRESHOLD:
        low.append(
            _confirm_question(
                question_id=f"q-r{round_no}-cook-minutes",
                field="max_cook_minutes",
                prompt=f"每次做饭最多 {draft.max_cook_minutes} 分钟，对吗？",
                confirm_option="确认",
                reject_option="取消这条限制",
                impact="low",
                round_no=round_no,
                reason="cook_minutes_low_confidence",
            )
        )

    ordered = high + medium + low
    return ordered[:MAX_QUESTIONS_PER_ROUND]


def _apply_answer(
    draft: ConstraintDraft,
    question: ClarificationQuestion,
    answer: str,
    household: Household,
) -> ConstraintDraft:
    if question.field.startswith("unknown_allergens."):
        term = question.field.split(".", 1)[1]
        unknown = [item for item in draft.unknown_allergens if item != term]
        confidence = dict(draft.confidence)
        if answer == "不是过敏，只是不爱吃":
            preferences = [*draft.preferences, f"避免{term}(非过敏,不做安全过滤)"][:5]
            return draft.model_copy(
                update={
                    "unknown_allergens": unknown,
                    "preferences": preferences,
                    "confidence": confidence,
                }
            )
        code = answer.rsplit("(", 1)[1].rstrip(")")
        if code not in ALLERGEN_CODES:
            raise ValidationError(f"unsupported allergen code in answer: {answer}")
        findings = [
            *draft.allergies,
            AllergyFinding(member_id=None, allergen=code, confidence=0.9),  # type: ignore[arg-type]
        ]
        confidence["allergies"] = max(confidence.get("allergies", 0.0), 0.9)
        return draft.model_copy(
            update={
                "unknown_allergens": unknown,
                "allergies": findings,
                "confidence": confidence,
            }
        )

    if question.field.startswith("allergies."):
        allergen = question.field.split(".", 1)[1]
        updated_findings: list[AllergyFinding] = []
        for finding in draft.allergies:
            if finding.allergen != allergen or finding.member_id is not None:
                updated_findings.append(finding)
                continue
            if answer == "全家":
                updated_findings.extend(
                    finding.model_copy(update={"member_id": member.id, "confidence": 1.0})
                    for member in household.members
                )
            else:
                member = next((m for m in household.members if answer == f"{m.name}({m.id})"), None)
                if member is None:
                    raise ValidationError(f"unexpected member answer: {answer}")
                updated_findings.append(
                    finding.model_copy(update={"member_id": member.id, "confidence": 1.0})
                )
        return draft.model_copy(update={"allergies": updated_findings})

    confidence = dict(draft.confidence)
    if question.field == "weekly_budget_cny":
        if answer == question.options[0] and draft.weekly_budget_cny is not None:
            confidence["weekly_budget_cny"] = 1.0
            return draft.model_copy(update={"confidence": confidence})
        confidence["weekly_budget_cny"] = 1.0
        return draft.model_copy(update={"weekly_budget_cny": None, "confidence": confidence})

    if question.field == "diet_pattern":
        if answer == question.options[1]:
            confidence["diet_pattern"] = 1.0
            return draft.model_copy(update={"diet_pattern": None, "confidence": confidence})
        confidence["diet_pattern"] = 1.0
        return draft.model_copy(update={"confidence": confidence})

    if question.field == "max_cook_minutes":
        if answer == question.options[1]:
            confidence["max_cook_minutes"] = 1.0
            return draft.model_copy(update={"max_cook_minutes": None, "confidence": confidence})
        confidence["max_cook_minutes"] = 1.0
        return draft.model_copy(update={"confidence": confidence})

    raise ValidationError(f"unsupported clarification field: {question.field}")


def derive_household(base: Household, draft: ConstraintDraft) -> Household:
    """Create a new Household id from the base one plus the accepted draft."""
    by_member: dict[str, set[str]] = {}
    for finding in draft.allergies:
        member_id = finding.member_id
        if member_id is None and len(base.members) == 1:
            member_id = base.members[0].id
        if member_id is None:
            raise ValidationError("allergy finding has no member_id")
        by_member.setdefault(member_id, set()).add(finding.allergen)

    members: list[Member] = []
    for member in base.members:
        diet = member.diet_pattern
        if draft.diet_pattern is not None:
            candidate = draft.diet_pattern
            if DIET_RANK[candidate] > DIET_RANK[diet]:
                diet = candidate
        members.append(
            member.model_copy(
                update={
                    "allergies": member.allergies | by_member.get(member.id, set()),
                    "diet_pattern": diet,
                }
            )
        )
    budget = (
        Decimal(str(draft.weekly_budget_cny))
        if draft.weekly_budget_cny is not None
        else base.weekly_budget_cny
    )
    equipment = (
        frozenset(draft.equipment) if draft.equipment is not None else base.equipment
    )
    max_cook = draft.max_cook_minutes if draft.max_cook_minutes is not None else base.max_cook_minutes
    return Household(
        id=f"hx-{uuid4().hex[:8]}",
        name=f"{base.name}（文字单）",
        members=members,
        weekly_budget_cny=budget,
        currency=base.currency,
        equipment=equipment,
        inventory=list(base.inventory),
        max_cook_minutes=max_cook,
    )