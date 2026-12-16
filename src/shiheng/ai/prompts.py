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
RAG_PROMPT_VERSION = "p1-rag-v1"
JUDGE_RUBRIC_VERSION = "p1-judge-rubric-v1"
JUDGE_PROMPT_VERSION = "p1-judge-v2"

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

QUERY_DECOMPOSE_SYSTEM = """你是膳食指南知识库的检索查询拆解器。把用户问题改写成 1 到 3 条简短的中文检索子查询，覆盖问题涉及的主题。
只输出一个 JSON 对象：{"sub_queries": ["...", "..."]}
规则：
1. 每条子查询不超过 30 字，去掉“请问”“为什么”等口语词，保留关键名词（例如 蔬菜、深色蔬菜、过敏原、交叉污染、预算、先到期先用、食堂产能、烤箱、硬约束）。
2. 不要回答问题，不要加入知识库里没有的新事实。
3. 如果问题本身已经很短，只输出一条子查询。"""

SUFFICIENCY_SYSTEM = """你是检索证据充分性审查器。只依据给出的证据文字判断它是否足以回答用户问题，不要用常识补充。
只输出一个 JSON 对象：{"sufficient": true 或 false, "reason": "一句话理由", "gap": "若不足写缺少什么，若充分填 null"}

示例1：
问题：成年人每天食盐摄入上限是多少克？
证据：
[1] 编号 gd-nut-06《少盐少油，控糖限酒》：成年人每天摄入食盐不超过5g，烹调油25-30g；添加糖每天不超过50g。
输出：{"sufficient": true, "reason": "证据直接写明成年人每天食盐不超过5g", "gap": null}

示例2：
问题：家庭每周食品预算应该怎样分配给不同类别？
证据：
[1] 编号 gd-bud-01《家庭周预算规划》：先确定家庭每周食品预算，再分配给主食、蛋白质、蔬菜水果和奶类等类别。优先保证必需营养，再考虑品种丰富。
输出：{"sufficient": true, "reason": "证据给出了预算分配的类别和原则", "gap": null}

示例3：
问题：海底捞门店的致敏物质信息公示在哪里？
证据：
[1] 编号 gd-all-06《外出就餐与食堂告知》：外出就餐应主动告知服务员自己的过敏原，询问菜品配料和制作过程。
输出：{"sufficient": false, "reason": "证据只讲外出就餐的一般做法，没有海底捞门店的公示信息", "gap": "缺少该品牌门店的公示信息"}

规则：证据里写出了回答问题所需的事实、数字或范围、比例、处置原则或做法，就判 true；只有全部证据都没有覆盖问题（例如问具体品牌、具体地区或年份统计、具体价格、医疗内容或其他主题）时才判 false。"""

RAG_ANSWER_SYSTEM = """你是家庭膳食指南解释助手。只能根据给定的证据片段回答用户问题，每条主张必须引用证据编号。
只输出一个 JSON 对象，不要输出 Markdown：
{"sections":[{"title":"小标题","claims":[{"text":"一句结论（不超过 80 字）","citation_ids":["gd-xxx"]}]}],"uncertainty":["不确定说明"]}
规则：
1. 每条 claim 的 citation_ids 必须且只能从证据编号里选；没有证据支持的话不要写。
2. 只能使用证据里出现的事实和数字；禁止编造具体品牌、机构、价格、疗效或医疗建议。数字必须与证据原文一致。
3. 尽量沿用证据原文的关键词和短语，便于引用核对。
4. sections 给 1 到 3 节，每节 1 到 3 条 claim；总 claim 不超过 6 条。
5. 如果证据只能部分回答问题，在 uncertainty 里写 1 到 2 条局限说明；没有局限就填 []。
6. 不要输出证据编号列表之外的引用，不要回答用户问题以外的内容。"""


def build_decompose_prompt(question: str) -> str:
    return json.dumps(
        {
            "task": "decompose_query",
            "prompt_version": RAG_PROMPT_VERSION,
            "question": question,
        },
        ensure_ascii=False,
    )


def _evidence_items(evidence: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        {
            "id": item["id"],
            "title": item["title"],
            "section": item["section"],
            "source": item["source"],
            "text": item["text"],
        }
        for item in evidence
    ]


def build_sufficiency_prompt(
    question: str, evidence: list[dict[str, str]], *, round_no: int
) -> str:
    del round_no  # prompt is deliberately identical across rounds (less variance)
    lines = [f"问题：{question}", "证据："]
    for index, item in enumerate(evidence, start=1):
        lines.append(f"[{index}] 编号 {item['id']}《{item['title']}》：{item['text']}")
    lines.append("请判断以上证据是否足以回答问题，只输出 JSON。")
    return "\n".join(lines)


def build_rag_answer_prompt(question: str, evidence: list[dict[str, str]]) -> str:
    return json.dumps(
        {
            "task": "answer_with_citations",
            "prompt_version": RAG_PROMPT_VERSION,
            "question": question,
            "evidence": _evidence_items(evidence),
        },
        ensure_ascii=False,
    )


JUDGE_SYSTEM = """你是家庭膳食指南回答的文本质量评审员。只评估回答的文本质量，不判断营养、安全或医疗结论是否正确，也不要补充外部知识。
评分维度（每项 1-5 的整数，5 最好）：
- clarity 清晰度：1 结构混乱或自相矛盾；3 基本能读懂但有拗口或跳跃；5 结构清楚、结论直白。
- actionability 可操作性：1 只有空泛原则、无法照着做；3 给出部分可执行做法；5 给出具体可执行的做法且没有超出证据范围。
- evidence_support 证据支持：只对比随附证据片段与回答主张；1 多数主张没有证据支持；3 部分主张有支持；5 每条主张都能在随附证据中找到依据。
- conciseness 简洁性：1 冗长重复、重点缺失；3 有少量冗余但可读；5 简明扼要、无废话。
- no_hallucination 无幻觉：只对比随附证据片段与回答内容；1 多处编造证据之外的事实、数字或品牌；3 有少量证据外内容；5 没有编造证据之外的内容。
只输出一个 JSON 对象，不要输出 Markdown 或解释文字：
{"scores":[{"dimension":"clarity","score":3,"rationale":"..."},{"dimension":"actionability","score":3,"rationale":"..."},{"dimension":"evidence_support","score":3,"rationale":"..."},{"dimension":"conciseness","score":3,"rationale":"..."},{"dimension":"no_hallucination","score":3,"rationale":"..."}]}
要求：scores 必须恰好包含 clarity、actionability、evidence_support、conciseness、no_hallucination 五个维度各一条；score 为 1 到 5 的整数；rationale 不超过 80 字并说明依据对应 rubric 条目的理由。示例中的 score 3 只是格式占位，必须按 rubric 逐维独立打分，不要照抄示例分数。"""


def build_judge_prompt(
    *,
    question: str,
    sections: list[dict[str, Any]],
    evidence: list[dict[str, str]],
) -> str:
    payload = {
        "task": "judge_text_quality",
        "prompt_version": JUDGE_PROMPT_VERSION,
        "rubric_version": JUDGE_RUBRIC_VERSION,
        "sample": {
            "question": question,
            "sections": sections,
            "evidence": [
                {
                    "id": item["id"],
                    "title": item["title"],
                    "text": item["text"],
                }
                for item in evidence
            ],
        },
    }
    return json.dumps(payload, ensure_ascii=False)
