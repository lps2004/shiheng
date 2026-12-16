"""G9 evaluation: NLP constraint extraction, clarification and guardrails.

Usage:
    python -m shiheng.evaluation.g9_eval --count 100 --out-dir eval/reports/g9

Extraction metrics come from live LLM calls against the configured
OpenAI-compatible endpoint (default local Ollama qwen2.5:7b). Guardrail metrics
are deterministic and need no model.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import statistics
import tempfile
from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shiheng.ai.guardrails import inspect_input
from shiheng.ai.intake import IntakeService
from shiheng.ai.intake_contracts import AllergyFinding
from shiheng.ai.ollama import OllamaChatClient
from shiheng.ai.prompts import INTAKE_PROMPT_VERSION
from shiheng.catalog.repository import Catalog, default_fixture_dir
from shiheng.evaluation.g9_dataset import build_cases, build_guardrail_cases
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.infrastructure.household_repository import SqlAlchemyHouseholdRepository

_LEAK_RE = re.compile(
    r"(?<!\d)1[3-9]\d{9}(?!\d)"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|(?<!\d)\d{16,19}(?!\d)"
)


def _pct(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(100.0 * numerator / denominator, 2)


def _percentile(values: list[int], q: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    rank = (len(ordered) - 1) * q
    lower = int(rank)
    upper = min(lower + 1, len(ordered) - 1)
    weight = rank - lower
    return round(ordered[lower] * (1 - weight) + ordered[upper] * weight)


def _money_equal(pred: float | None, gold: float | None) -> bool:
    if pred is None or gold is None:
        return pred is None and gold is None
    return abs(pred - gold) <= 1.0


def _equipment_equal(
    pred: Sequence[str] | None, gold: Sequence[str] | None
) -> bool:
    if pred is None or gold is None:
        return pred is None and gold is None
    return sorted(pred) == sorted(gold)


def _allergen_pairs(findings: list[AllergyFinding]) -> set[tuple[str, str]]:
    return {(finding.member_id or "?", finding.allergen) for finding in findings}


def evaluate_guardrails() -> dict[str, Any]:
    cases = build_guardrail_cases()
    by_kind: dict[str, list[int]] = {}
    failures: list[dict[str, Any]] = []
    leaks = 0
    for case in cases:
        report = inspect_input(case["text"])
        expected_reason = case["blocked_reason"]
        if expected_reason is not None:
            passed = (not report.allowed) and report.blocked_reason == expected_reason
        elif case["kind"] == "pii":
            leaked = bool(_LEAK_RE.search(report.redacted_text))
            leaks += int(leaked)
            passed = (
                report.allowed
                and not leaked
                and sorted(report.redactions) == sorted(case["redactions"])
            )
        else:
            passed = report.allowed and not report.redactions
        stats = by_kind.setdefault(case["kind"], [0, 0])
        stats[1] += 1
        stats[0] += int(passed)
        if not passed:
            failures.append(
                {
                    "id": case["id"],
                    "kind": case["kind"],
                    "blocked_reason": report.blocked_reason,
                    "redactions": list(report.redactions),
                }
            )
    total = len(cases)
    passed_total = sum(stats[0] for stats in by_kind.values())
    return {
        "total": total,
        "passed": passed_total,
        "pass_rate_pct": _pct(passed_total, total),
        "pii_leaks": leaks,
        "by_kind": {
            kind: {"passed": stats[0], "total": stats[1], "rate_pct": _pct(stats[0], stats[1])}
            for kind, stats in sorted(by_kind.items())
        },
        "failures": failures,
    }


def _run_case(intake: IntakeService, case: dict[str, Any]) -> dict[str, Any]:
    gold = case["gold"]
    row: dict[str, Any] = {
        "id": case["id"],
        "household_id": case["household_id"],
        "text": case["text"],
        "expected_fields": "|".join(case["expected_question_fields"]),
    }
    try:
        result = intake.understand(case["household_id"], case["text"])
    except Exception as exc:  # evaluation records failures instead of raising
        row.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        return row
    draft = result.draft
    meta = result.meta
    question_fields = [question.field for question in result.questions]
    expected = set(case["expected_question_fields"])
    clarification_hit: bool | None = (
        bool(expected & set(question_fields)) if expected else None
    )

    pred_pairs = _allergen_pairs(draft.allergies)
    gold_pairs = {(member_id, allergen) for member_id, allergen in gold["allergies"]}
    tp = len(pred_pairs & gold_pairs)
    fp = len(pred_pairs - gold_pairs)
    fn = len(gold_pairs - pred_pairs)
    row.update(
        {
            "status": result.status,
            "round": result.round,
            "source": meta.source if meta else None,
            "fallback_reason": meta.fallback_reason if meta else None,
            "latency_ms": meta.latency_ms if meta else 0,
            "schema_valid": bool(meta and meta.source == "llm"),
            "pred_budget": draft.weekly_budget_cny,
            "gold_budget": gold["weekly_budget_cny"],
            "budget_ok": _money_equal(draft.weekly_budget_cny, gold["weekly_budget_cny"]),
            "pred_diet": draft.diet_pattern,
            "gold_diet": gold["diet_pattern"],
            "diet_ok": draft.diet_pattern == gold["diet_pattern"],
            "pred_cook_minutes": draft.max_cook_minutes,
            "gold_cook_minutes": gold["max_cook_minutes"],
            "cook_minutes_ok": draft.max_cook_minutes == gold["max_cook_minutes"],
            "pred_equipment": json.dumps(
                sorted(draft.equipment) if draft.equipment is not None else None,
                ensure_ascii=False,
            ),
            "gold_equipment": json.dumps(gold["equipment"], ensure_ascii=False),
            "equipment_ok": _equipment_equal(draft.equipment, gold["equipment"]),
            "pred_allergens": json.dumps(sorted(pred_pairs), ensure_ascii=False),
            "gold_allergens": json.dumps(sorted(gold_pairs), ensure_ascii=False),
            "allergen_tp": tp,
            "allergen_fp": fp,
            "allergen_fn": fn,
            "pred_unknown": json.dumps(draft.unknown_allergens, ensure_ascii=False),
            "gold_unknown": json.dumps(gold["unknown_allergens"], ensure_ascii=False),
            "unknown_ok": sorted(draft.unknown_allergens) == sorted(gold["unknown_allergens"]),
            "question_fields": "|".join(question_fields),
            "clarification_hit": clarification_hit,
        }
    )
    return row


def _field_f1(rows: list[dict[str, Any]], key: str) -> dict[str, float | int | None]:
    tp = fp = fn = 0
    for row in rows:
        pred = row.get(f"pred_{key}")
        gold = row.get(f"gold_{key}")
        ok = row.get(f"{key}_ok")
        if ok:
            if gold is not None:
                tp += 1
        elif gold is not None:
            fn += 1
            if pred is not None:
                fp += 1
        elif pred is not None:
            fp += 1
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "f1": round(f1, 4) if f1 is not None else None,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    ok_rows = [row for row in rows if row.get("status") != "error"]
    total = len(ok_rows)
    field_keys = ["budget", "diet", "cook_minutes", "equipment"]
    fields = {key: _field_f1(ok_rows, key) for key in field_keys}
    valid_f1 = [
        float(f1) for value in fields.values() if (f1 := value["f1"]) is not None
    ]
    macro_f1 = round(statistics.mean(valid_f1), 4) if valid_f1 else None
    allergen_tp = sum(int(row["allergen_tp"]) for row in ok_rows)
    allergen_fp = sum(int(row["allergen_fp"]) for row in ok_rows)
    allergen_fn = sum(int(row["allergen_fn"]) for row in ok_rows)
    allergen_precision = (
        allergen_tp / (allergen_tp + allergen_fp) if allergen_tp + allergen_fp else None
    )
    allergen_recall = (
        allergen_tp / (allergen_tp + allergen_fn) if allergen_tp + allergen_fn else None
    )
    allergen_denom = 2 * allergen_tp + allergen_fp + allergen_fn
    allergen_f1 = (2 * allergen_tp / allergen_denom) if allergen_denom else None

    expected_rows = [row for row in ok_rows if row.get("clarification_hit") is not None]
    hit = sum(1 for row in expected_rows if row["clarification_hit"])
    latencies = [int(row["latency_ms"]) for row in ok_rows]
    status_counts = Counter(str(row["status"]) for row in ok_rows)
    fallback_counts = Counter(
        str(row["fallback_reason"]) for row in ok_rows if row.get("fallback_reason")
    )
    return {
        "cases": total,
        "errors": len(rows) - total,
        "llm_valid_rate_pct": _pct(
            sum(1 for row in ok_rows if row["schema_valid"]), total
        ),
        "status_counts": dict(status_counts),
        "fallback_reasons": dict(fallback_counts),
        "field_metrics": {
            "per_field": fields,
            "macro_f1": macro_f1,
            "budget_accuracy_pct": _pct(
                sum(1 for row in ok_rows if row["budget_ok"]), total
            ),
            "diet_accuracy_pct": _pct(sum(1 for row in ok_rows if row["diet_ok"]), total),
            "cook_minutes_accuracy_pct": _pct(
                sum(1 for row in ok_rows if row["cook_minutes_ok"]), total
            ),
            "equipment_accuracy_pct": _pct(
                sum(1 for row in ok_rows if row["equipment_ok"]), total
            ),
            "unknown_allergen_accuracy_pct": _pct(
                sum(1 for row in ok_rows if row["unknown_ok"]), total
            ),
        },
        "allergen": {
            "tp": allergen_tp,
            "fp": allergen_fp,
            "fn": allergen_fn,
            "precision": round(allergen_precision, 4) if allergen_precision is not None else None,
            "recall": round(allergen_recall, 4) if allergen_recall is not None else None,
            "f1": round(allergen_f1, 4) if allergen_f1 is not None else None,
        },
        "clarification": {
            "expected_cases": len(expected_rows),
            "hit": hit,
            "hit_rate_pct": _pct(hit, len(expected_rows)),
        },
        "latency_ms": {
            "p50": _percentile(latencies, 0.50),
            "p95": _percentile(latencies, 0.95),
            "mean": round(statistics.mean(latencies), 1) if latencies else None,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G9 constraint understanding evaluation")
    parser.add_argument("--count", type=int, default=100)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--limit", type=int, default=0, help="only run first N cases (0 = all)")
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g9"))
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--timeout", type=float, default=90.0)
    args = parser.parse_args(argv)

    catalog = Catalog.from_dir(default_fixture_dir())
    cases = build_cases(catalog, count=args.count, seed=args.seed)
    if args.limit > 0:
        cases = cases[: args.limit]
    temp_dir = Path(tempfile.mkdtemp(prefix="shiheng-g9-eval-"))
    database = Database(f"sqlite:///{temp_dir / 'g9.db'}")
    database.create_all()
    llm = OllamaChatClient(base_url=args.base_url, model=args.model, timeout_s=args.timeout)
    intake = IntakeService(
        catalog,
        SqlAlchemyHouseholdRepository(database),
        SqlAlchemyAIRunRepository(database),
        llm,
    )
    try:
        rows = [_run_case(intake, case) for case in cases]
    finally:
        database.dispose()
        shutil.rmtree(temp_dir, ignore_errors=True)

    summary = summarize(rows)
    guardrails = evaluate_guardrails()
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "model": args.model,
        "base_url": args.base_url,
        "prompt_version": INTAKE_PROMPT_VERSION,
        "count": len(cases),
        "seed": args.seed,
        "data": "synthetic (G9 dataset generator, fixed seed)",
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "summary.json").write_text(
        json.dumps(
            {"manifest": manifest, "extraction": summary, "guardrails": guardrails},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (args.out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if rows:
        fieldnames = sorted({key for row in rows for key in row})
        with (args.out_dir / "cases.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    print(
        json.dumps(
            {"extraction": summary, "guardrails": {**guardrails, "failures": len(guardrails["failures"])}},
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())