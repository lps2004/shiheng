"""Prompt builders. Every prompt has an explicit version for traceability."""

from __future__ import annotations

import json
from typing import Any

from shiheng.ai.contracts import Critique
from shiheng.ai.intake_contracts import (
    ALLERGEN_CODES,
    ALLERGEN_LABELS,
    DIET_LABELS,
    EQUIPMENT_LABELS,
)
from shiheng.catalog.models import Household
from shiheng.catalog.repository import Catalog
from shiheng.planning.models import Plan

PROMPT_VERSION = "p0-v1"
INTAKE_PROMPT_VERSION = "p1-intake-v1"

UNDERSTANDING_SYSTEM = """你是家庭膳食系统的约束理解器。把用户的一句话解析成结构化约束草稿。
只输出一个 JSON 对象，不要输出 Markdown 或解释文字。
规则：
1. 只识别这些字段：过敏原 allergies、未知过敏原 unknown_allergens、周预算 weekly_budget_cny、饮食模式 diet_pattern、厨具 equipment、最长做饭时间 max_cook_minutes、口味偏好 preferences。
2. household 字段给的是这个家庭当前的设置，不是用户这句话的内容。只能提取 user_text 里明确说到的信息；用户没提到的字段一律填 null（数组填 []），confidence 里对应填 0.0。绝对不要把 household 里的预算、厨具、做饭时间或已有过敏复制到输出里。
3. 禁止输出营养数字、热量、菜谱或计划。
4. 过敏原 allergen 只能从以下编码里选一个：egg, fish, gluten, milk, shrimp, soy。用户提到词表之外的过敏原（例如花生、坚果、芝麻、芒果）时不要猜编码，把原词放进 unknown_allergens。
5. member_id 只能从给定成员 ID 里选；不能确定是谁时填 null，不要猜。
6. 金额统一为人民币元/周。用户说"每月/月预算"时按 1 月 = 4.3 周折算成周金额，并把 weekly_budget_cny 的置信度设为 0.6 以下。
7. diet_pattern 只能是 omnivore / pescatarian / vegetarian / vegan 之一：纯素/全素 -> vegan；蛋奶素/吃素/素食 -> vegetarian；鱼素/吃鱼不吃肉 -> pescatarian。没有提到就填 null。
8. equipment 只能是 pot / rice_cooker / wok / oven 的子集，且仅当用户明确说"没有某厨具"或"只有某厨具"时，输出调整后的完整厨具列表，否则填 null。
9. preferences 是字符串数组，没有提到填 []，不要填 null。
10. confidence 必须给全 allergies、weekly_budget_cny、diet_pattern、equipment、max_cook_minutes 五个键，取值 0 到 1。识别不确定时给低于 0.75 的分数。
输出格式示例（所有键都必须出现）：
{"allergies":[{"member_id":"h1-m1","allergen":"shrimp","confidence":0.92}],"unknown_allergens":[],"weekly_budget_cny":600,"diet_pattern":null,"equipment":null,"max_cook_minutes":null,"preferences":["少辣"],"confidence":{"allergies":0.92,"weekly_budget_cny":0.9,"diet_pattern":0.0,"equipment":0.0,"max_cook_minutes":0.0}}"""


def build_understanding_prompt(catalog: Catalog, household: Household, text: str) -> str:
    del catalog  # catalog is not exposed to the model; only the household context is.
    payload = {
        "task": "extract_constraints",
        "prompt_version": INTAKE_PROMPT_VERSION,
        "household": {
            "id": household.id,
            "name": household.name,
            "members": [
                {
                    "id": member.id,
                    "name": member.name,
                    "allergies": sorted(member.allergies),
                    "diet_pattern": member.diet_pattern,
                }
                for member in household.members
            ],
            "weekly_budget_cny": float(household.weekly_budget_cny),
            "equipment": sorted(household.equipment),
            "max_cook_minutes": household.max_cook_minutes,
        },
        "known_allergens": [
            {"code": code, "label": ALLERGEN_LABELS[code]} for code in ALLERGEN_CODES
        ],
        "diet_patterns": DIET_LABELS,
        "equipment": EQUIPMENT_LABELS,
        "user_text": text,
    }
    return json.dumps(payload, ensure_ascii=False)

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