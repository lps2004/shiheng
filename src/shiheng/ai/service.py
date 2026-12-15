"""AI decision points: critique, explanation, and a closed-loop improvement.

Contract: the LLM may propose soft changes only. CP-SAT and the independent
Verifier remain the only authorities for hard constraints.
"""

from __future__ import annotations

import json
import re
from uuid import uuid4

from pydantic import ValidationError as PydanticValidationError

from shiheng.ai.contracts import (
    AIResultMeta,
    AIRun,
    Critique,
    CritiqueIssue,
    CritiqueResult,
    ExplanationResult,
    ImprovementProposal,
    ImprovementResult,
)
from shiheng.ai.parsing import parse_json_object
from shiheng.ai.ports import LLMClient, LLMResponse
from shiheng.ai.prompts import (
    CRITIC_SYSTEM,
    EXPLANATION_SYSTEM,
    IMPROVEMENT_SYSTEM,
    PROMPT_VERSION,
    build_critic_prompt,
    build_explanation_prompt,
    build_improvement_prompt,
    plan_facts,
)
from shiheng.application.planning_service import PlanningService
from shiheng.application.ports import AIRunRepository, PlanRepository
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan
from shiheng.planning.revisions import diff_plans
from shiheng.shared.errors import (
    AIOutputInvalidError,
    AIUnavailableError,
    InfeasibleError,
    NotFoundError,
    VerificationFailedError,
)
from shiheng.verifier.verifier import verify_plan

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")


class PlanInsightService:
    def __init__(
        self,
        catalog: Catalog,
        plan_repository: PlanRepository,
        ai_run_repository: AIRunRepository,
        llm: LLMClient,
        planning_service: PlanningService,
    ) -> None:
        self._catalog = catalog
        self._plans = plan_repository
        self._runs = ai_run_repository
        self._llm = llm
        self._planning = planning_service

    def critique(self, plan_id: str) -> CritiqueResult:
        plan = self._plan(plan_id)
        critique, response, fallback_reason = self._critique(plan)
        run = self._record(
            plan_id=plan_id,
            kind="critique",
            source="fallback" if fallback_reason else "llm",
            fallback_reason=fallback_reason,
            response=response,
            output=critique.model_dump(mode="json"),
        )
        return CritiqueResult(
            critique=critique,
            meta=self._meta(run, source="fallback" if fallback_reason else "llm"),
        )

    def explain(self, plan_id: str) -> ExplanationResult:
        plan = self._plan(plan_id)
        report = verify_plan(self._catalog, plan)
        if not report.passed:
            raise VerificationFailedError(report.violations)
        budget = float(self._catalog.household(plan.household_id).weekly_budget_cny)
        prompt = build_explanation_prompt(
            self._catalog,
            plan,
            verifier_passed=True,
            budget_cny=budget,
        )
        fallback_reason: str | None = None
        response: LLMResponse | None = None
        text: str
        try:
            response = self._llm.complete(
                system=EXPLANATION_SYSTEM,
                user=prompt,
                temperature=0.2,
                max_tokens=500,
            )
            payload = parse_json_object(response.text)
            candidate = payload.get("text")
            if not isinstance(candidate, str) or not candidate.strip():
                raise AIOutputInvalidError("explanation text missing")
            text = candidate.strip()
            if len(text) > 800 or not self._numbers_are_grounded(text, plan, budget):
                raise AIOutputInvalidError("explanation contains ungrounded numbers")
        except AIUnavailableError:
            fallback_reason = "llm_unavailable"
            text = self._fallback_explanation(plan, budget)
        except (AIOutputInvalidError, PydanticValidationError):
            fallback_reason = "invalid_llm_output"
            text = self._fallback_explanation(plan, budget)
        run = self._record(
            plan_id=plan_id,
            kind="explanation",
            source="fallback" if fallback_reason else "llm",
            fallback_reason=fallback_reason,
            response=response,
            output={"text": text},
        )
        return ExplanationResult(
            text=text,
            meta=self._meta(run, source="fallback" if fallback_reason else "llm"),
        )

    def improve(self, plan_id: str, *, time_limit_s: float = 5.0) -> ImprovementResult:
        base = self._plan(plan_id)
        cached = self._cached_critique(plan_id)
        critique_reused = cached is not None
        if cached is None:
            critique, critique_response, critique_fallback = self._critique(base)
        else:
            critique, critique_fallback = cached
            critique_response = None
        prompt = build_improvement_prompt(self._catalog, base, critique)
        response: LLMResponse | None = None
        fallback_reason: str | None = critique_fallback
        proposal: ImprovementProposal | None = None
        try:
            response = self._llm.complete(
                system=IMPROVEMENT_SYSTEM,
                user=prompt,
                temperature=0.1,
                max_tokens=300,
            )
            proposal = ImprovementProposal.model_validate(parse_json_object(response.text))
            allowed = set(plan_facts(self._catalog, base)["allowed_recipe_ids"])
            if any(recipe_id not in allowed for recipe_id in proposal.exclude_recipe_ids):
                raise AIOutputInvalidError("proposal contains recipe ids outside the plan")
        except AIUnavailableError:
            fallback_reason = "llm_unavailable"
        except (AIOutputInvalidError, PydanticValidationError):
            fallback_reason = "invalid_llm_output"

        applied = False
        reason = "LLM 未提出可执行的排除项"
        new_plan_id: str | None = None
        changed_items = 0
        excluded: list[str] = []
        frozen_days: list[int] = []
        attempts: list[dict[str, object]] = []
        if proposal is not None and proposal.exclude_recipe_ids:
            proposed = list(dict.fromkeys(proposal.exclude_recipe_ids))
            attempt_sets = [proposed] + [[recipe_id] for recipe_id in proposed]
            for candidate_exclusions in attempt_sets:
                excluded_set = set(candidate_exclusions)
                affected_days = {
                    day.day
                    for day in base.days
                    if any(item.recipe_id in excluded_set for item in day.items)
                }
                candidate_frozen = [
                    day for day in range(1, len(base.days) + 1) if day not in affected_days
                ]
                try:
                    new_plan = self._planning.replan(
                        plan_id,
                        freeze_days=tuple(candidate_frozen),
                        exclude_recipe_ids=frozenset(candidate_exclusions),
                        time_limit_s=time_limit_s,
                    )
                except (InfeasibleError, VerificationFailedError) as exc:
                    attempts.append(
                        {
                            "excluded": candidate_exclusions,
                            "frozen_days": candidate_frozen,
                            "result": "rejected",
                            "error": type(exc).__name__,
                            "violations": [
                                violation.as_dict() for violation in getattr(exc, "violations", ())
                            ][:3],
                        }
                    )
                    continue
                attempts.append(
                    {
                        "excluded": candidate_exclusions,
                        "frozen_days": candidate_frozen,
                        "result": "applied",
                    }
                )
                applied = True
                excluded = candidate_exclusions
                frozen_days = candidate_frozen
                new_plan_id = new_plan.id
                changed_items = len(diff_plans(base, new_plan).changes)
                if candidate_exclusions != proposed:
                    reason = "完整提议不可行，已回退到单菜排除：" + proposal.reason
                else:
                    reason = proposal.reason
                break
            if not applied:
                reason = "排除提议后无可行解；已保留原计划"

        run = self._record(
            plan_id=plan_id,
            kind="improvement",
            source="fallback" if fallback_reason else "llm",
            fallback_reason=fallback_reason,
            response=response or critique_response,
            output={
                "critique": critique.model_dump(mode="json"),
                "critique_reused": critique_reused,
                "proposal": proposal.model_dump(mode="json") if proposal else None,
                "applied": applied,
                "reason": reason,
                "new_plan_id": new_plan_id,
                "changed_items": changed_items,
                "frozen_days": frozen_days,
                "attempts": attempts,
            },
        )
        return ImprovementResult(
            applied=applied,
            reason=reason,
            excluded_recipe_ids=excluded,
            frozen_days=frozen_days,
            new_plan_id=new_plan_id,
            changed_items=changed_items,
            meta=self._meta(run, source="fallback" if fallback_reason else "llm"),
        )

    def list_runs(self, plan_id: str) -> list[AIRun]:
        self._plan(plan_id)
        return self._runs.list_by_plan(plan_id)

    def _cached_critique(self, plan_id: str) -> tuple[Critique, str | None] | None:
        """Reuse the latest valid critique for the same plan.

        Improvement used to spend a second LLM round on a critique the caller had
        just requested. Reusing it keeps the two decision points traceable while
        cutting one model round from the maintenance path.
        """
        for run in self._runs.list_by_plan(plan_id):
            if run.kind != "critique" or run.prompt_version != PROMPT_VERSION:
                continue
            try:
                return Critique.model_validate(run.output), run.fallback_reason
            except PydanticValidationError:
                continue
        return None

    def _plan(self, plan_id: str) -> Plan:
        plan = self._plans.get(plan_id)
        if plan is None:
            raise NotFoundError(f"unknown plan: {plan_id}")
        return plan

    def _critique(self, plan: Plan) -> tuple[Critique, LLMResponse | None, str | None]:
        prompt = build_critic_prompt(self._catalog, plan)
        try:
            response = self._llm.complete(
                system=CRITIC_SYSTEM,
                user=prompt,
                temperature=0.2,
                max_tokens=700,
            )
            critique = Critique.model_validate(parse_json_object(response.text))
            return critique, response, None
        except AIUnavailableError:
            return self._fallback_critique(plan), None, "llm_unavailable"
        except (AIOutputInvalidError, PydanticValidationError):
            return self._fallback_critique(plan), None, "invalid_llm_output"

    def _fallback_critique(self, plan: Plan) -> Critique:
        facts = plan_facts(self._catalog, plan)
        unique = int(facts["unique_recipe_count"])
        slots = int(facts["total_recipe_slots"])
        issues: list[CritiqueIssue] = []
        if slots - unique >= 8:
            issues.append(
                CritiqueIssue(
                    code="DIVERSITY",
                    severity="medium",
                    message="计划中的菜谱重复偏多，可能降低一周内的用餐体验。",
                    suggestion="在下一版中减少重复主菜的次数。",
                )
            )
        return Critique(
            summary="LLM 不可用或输出不合法，已返回基于规则的兜底评审。",
            issues=issues,
            confidence=0.2,
        )

    def _fallback_explanation(self, plan: Plan, budget: float) -> str:
        facts = plan_facts(self._catalog, plan)
        return (
            f"这份 {len(plan.days)} 天计划已通过独立校验，总成本为 ¥{plan.total_cost_cny:.2f}，"
            f"周预算为 ¥{budget:.2f}。计划共使用 {facts['unique_recipe_count']} 道不同菜谱，"
            f"覆盖 {facts['total_recipe_slots']} 个餐位；如预算、过敏原或库存变化，可生成下一版本并保留原计划。"
        )

    def _numbers_are_grounded(self, text: str, plan: Plan, budget: float) -> bool:
        facts_text = json.dumps(
            {
                "cost": plan.total_cost_cny,
                "budget": budget,
                "version": plan.version,
                "days": len(plan.days),
                "facts": plan_facts(self._catalog, plan),
            },
            ensure_ascii=False,
        )
        allowed = {float(number) for number in _NUMBER_RE.findall(facts_text)}
        allowed.update({0.0, 1.0, 2.0, 3.0, 7.0})
        return all(float(number) in allowed for number in _NUMBER_RE.findall(text))

    def _record(
        self,
        *,
        plan_id: str,
        kind: str,
        source: str,
        fallback_reason: str | None,
        response: LLMResponse | None,
        output: dict[str, object],
    ) -> AIRun:
        if fallback_reason and response is not None:
            output = {**output, "raw": response.text[:2000]}
        run = AIRun(
            id=f"airun-{uuid4().hex[:12]}",
            plan_id=plan_id,
            kind=kind,  # type: ignore[arg-type]
            provider=self._llm.provider,
            model=response.model if response else self._llm.model,
            prompt_version=PROMPT_VERSION,
            latency_ms=response.latency_ms if response else 0,
            prompt_tokens=response.prompt_tokens if response else None,
            completion_tokens=response.completion_tokens if response else None,
            source=source,  # type: ignore[arg-type]
            fallback_reason=fallback_reason,
            output=output,
        )
        self._runs.add(run)
        return run

    @staticmethod
    def _meta(run: AIRun, *, source: str) -> AIResultMeta:
        return AIResultMeta(
            run_id=run.id,
            source=source,  # type: ignore[arg-type]
            fallback_reason=run.fallback_reason,
            latency_ms=run.latency_ms,
            model=run.model,
            prompt_tokens=run.prompt_tokens,
            completion_tokens=run.completion_tokens,
        )