"""Prompt builders. Every prompt has an explicit version for traceability."""

from __future__ import annotations

import json
from typing import Any

from shiheng.ai.contracts import Critique
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan

PROMPT_VERSION = "p0-v1"

CRITIC_SYSTEM = """你是家庭膳食计划的评审员。只评审批次多样性、重复、餐次顺序、可执行性和口味搭配。
禁止计算或声称任何营养数字；禁止编造菜名或食材；只使用用户给出的菜谱 ID 和名称。
code 字段只能从 DIVERSITY、REPETITION、SEQUENCE、PREFERENCE、PRACTICALITY、BALANCE 中选一个，不能把多个值拼在一起。
只输出一个 JSON 对象，不要输出 Markdown 或解释文字。格式示例：
{"summary":"一句话总结","issues":[{"code":"DIVERSITY","severity":"medium","day":1,"message":"问题","suggestion":"建议"}],"confidence":0.0}
issues 最多 5 条；没有明显问题时返回空数组。"""

EXPLANATION_SYSTEM = """你是膳食计划的解释员。只使用给定事实，不添加新数字，不声称临床或健康疗效。
用 3-4 句中文解释：预算、过敏原、库存利用、菜品多样性、版本变化。
只输出一个 JSON 对象：{"text":"解释文本"}。不要输出 Markdown。"""

IMPROVEMENT_SYSTEM = """你是膳食计划的改进提议器。根据计划事实和评审意见，提出最多 3 个要排除的菜谱 ID。
只能从 allowed_recipe_ids 中选择；不能新增菜谱；不能修改预算、过敏原或营养约束。
只输出一个 JSON 对象：{"exclude_recipe_ids":["id"],"reason":"一句话理由"}。"""


def _recipe_name(catalog: Catalog, recipe_id: str) -> str:
    return catalog.recipe(recipe_id).name


def plan_facts(catalog: Catalog, plan: Plan) -> dict[str, Any]:
    days: list[dict[str, Any]] = []
    used: list[str] = []
    for day in plan.days:
        meals: dict[str, dict[str, str]] = {}
        for item in day.items:
            meals.setdefault(item.meal, {})[item.slot] = _recipe_name(catalog, item.recipe_id)
            used.append(item.recipe_id)
        days.append({"day": day.day, "meals": meals})
    return {
        "household_id": plan.household_id,
        "version": plan.version,
        "status": plan.status,
        "total_cost_cny": plan.total_cost_cny,
        "days": days,
        "unique_recipe_count": len(set(used)),
        "total_recipe_slots": len(used),
        "allowed_recipe_ids": sorted(set(used)),
    }


def build_critic_prompt(catalog: Catalog, plan: Plan) -> str:
    return json.dumps(
        {
            "task": "review_plan",
            "prompt_version": PROMPT_VERSION,
            "plan": plan_facts(catalog, plan),
        },
        ensure_ascii=False,
    )


def build_explanation_prompt(
    catalog: Catalog,
    plan: Plan,
    *,
    verifier_passed: bool,
    budget_cny: float,
) -> str:
    facts = plan_facts(catalog, plan)
    facts["verifier_passed"] = verifier_passed
    facts["weekly_budget_cny"] = budget_cny
    return json.dumps(
        {"task": "explain_plan", "prompt_version": PROMPT_VERSION, "facts": facts},
        ensure_ascii=False,
    )


def build_improvement_prompt(catalog: Catalog, plan: Plan, critique: Critique) -> str:
    facts = plan_facts(catalog, plan)
    return json.dumps(
        {
            "task": "propose_exclusions",
            "prompt_version": PROMPT_VERSION,
            "plan": facts,
            "critique": critique.model_dump(mode="json"),
            "allowed_recipe_ids": facts["allowed_recipe_ids"],
        },
        ensure_ascii=False,
    )