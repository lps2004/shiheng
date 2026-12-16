"""G12 LLM-as-judge scoring for 50 guideline answers.

Reads the ``full`` variant answers produced by ``g12_ablation`` and scores the
first 50 answered answerable cases with the versioned five-dimension rubric
(clarity / actionability / evidence_support / conciseness / no_hallucination).
Outputs per-dimension scores and rationales plus a blank human-rating packet
for the Spearman calibration script (``g12_calibrate``). Human ratings are NOT
invented here: the calibration metric stays unverified until real raters fill
``human_ratings.csv``.

Usage:
    python -m shiheng.evaluation.g12_judge --out-dir eval/reports/g12
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from shiheng.ai.contracts import JudgeDimension
from shiheng.ai.judge import JudgeService
from shiheng.ai.ollama import OllamaChatClient
from shiheng.ai.prompts import JUDGE_PROMPT_VERSION, JUDGE_RUBRIC_VERSION
from shiheng.infrastructure.ai_run_repository import SqlAlchemyAIRunRepository
from shiheng.infrastructure.db import Database
from shiheng.shared.errors import AIOutputInvalidError, AIUnavailableError

DIMENSIONS: tuple[JudgeDimension, ...] = (
    "clarity",
    "actionability",
    "evidence_support",
    "conciseness",
    "no_hallucination",
)
HUMAN_RATING_COLUMNS = [
    "sample_id",
    "rater_id",
    "clarity",
    "actionability",
    "evidence_support",
    "conciseness",
    "no_hallucination",
    "note",
]


@dataclass(frozen=True)
class JudgeSample:
    sample_id: str
    case_id: str
    question: str
    answer_text: str
    sections: list[dict[str, Any]]
    evidence: list[dict[str, str]]


def load_samples(answers_path: Path, count: int) -> list[JudgeSample]:
    records: list[dict[str, Any]] = []
    with answers_path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    candidates = [
        record
        for record in records
        if record.get("kind") == "answerable" and record.get("status") == "answered"
    ]
    selected = candidates[:count]
    samples: list[JudgeSample] = []
    for index, record in enumerate(selected, start=1):
        evidence = [
            {
                "id": str(citation["id"]),
                "title": str(citation["title"]),
                "text": str(citation["text"]),
            }
            for citation in record.get("citations", [])
        ]
        samples.append(
            JudgeSample(
                sample_id=f"judge-{index:03d}",
                case_id=str(record["case_id"]),
                question=str(record["question"]),
                answer_text=str(record.get("answer_text", "")),
                sections=list(record.get("sections", [])),
                evidence=evidence,
            )
        )
    return samples


def summarize_judge(rows: list[dict[str, Any]]) -> dict[str, Any]:
    dimensions: dict[str, Any] = {}
    for dimension in DIMENSIONS:
        scores = [
            int(row["score"]) for row in rows if row["dimension"] == dimension
        ]
        dimensions[dimension] = {
            "count": len(scores),
            "mean": round(statistics.mean(scores), 2) if scores else None,
            "min": min(scores) if scores else None,
            "max": max(scores) if scores else None,
            "distribution": {
                str(level): sum(1 for score in scores if score == level)
                for level in range(1, 6)
            },
        }
    sample_means: dict[str, list[int]] = {}
    for row in rows:
        sample_means.setdefault(str(row["sample_id"]), []).append(int(row["score"]))
    overall = [statistics.mean(values) for values in sample_means.values() if values]
    return {
        "rows": len(rows),
        "judged_samples": len(sample_means),
        "overall_mean": round(statistics.mean(overall), 2) if overall else None,
        "dimensions": dimensions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="G12 LLM judge scoring")
    parser.add_argument(
        "--answers",
        type=Path,
        default=Path("eval/reports/g12/full_answers.jsonl"),
        help="full_answers.jsonl written by g12_ablation",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("eval/reports/g12"))
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    parser.add_argument("--model", default="qwen2.5:7b")
    parser.add_argument("--timeout", type=float, default=90.0)
    args = parser.parse_args(argv)

    if not args.answers.exists():
        raise SystemExit(
            f"answers file not found: {args.answers} (run shiheng.evaluation.g12_ablation first)"
        )
    samples = load_samples(args.answers, args.count)
    if len(samples) < args.count:
        raise SystemExit(
            f"only {len(samples)} answered answerable cases available, need {args.count}"
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    temp_db = args.out_dir / ".judge-tmp.db"
    if temp_db.exists():
        temp_db.unlink()
    database = Database(f"sqlite:///{temp_db}")
    database.create_all()
    llm = OllamaChatClient(base_url=args.base_url, model=args.model, timeout_s=args.timeout)
    service = JudgeService(llm=llm, runs=SqlAlchemyAIRunRepository(database))
    rows: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    try:
        for index, sample in enumerate(samples, start=1):
            try:
                result = service.score(
                    sample_id=sample.sample_id,
                    question=sample.question,
                    sections=sample.sections,
                    evidence=sample.evidence,
                )
            except (AIUnavailableError, AIOutputInvalidError) as exc:
                failures.append(
                    {
                        "sample_id": sample.sample_id,
                        "case_id": sample.case_id,
                        "error": f"{type(exc).__name__}: {exc}",
                    }
                )
                print(
                    f"[g12-judge] skip {sample.sample_id} ({sample.case_id}): {type(exc).__name__}",
                    flush=True,
                )
                continue
            for score in result.scores:
                rows.append(
                    {
                        "sample_id": sample.sample_id,
                        "case_id": sample.case_id,
                        "dimension": score.dimension,
                        "score": score.score,
                        "rationale": score.rationale,
                        "rubric_version": score.rubric_version,
                        "model": result.meta.model,
                        "prompt_version": JUDGE_PROMPT_VERSION,
                        "source": result.meta.source,
                        "latency_ms": result.meta.latency_ms,
                        "prompt_tokens": result.meta.prompt_tokens,
                        "completion_tokens": result.meta.completion_tokens,
                    }
                )
            print(
                f"[g12-judge] {index}/{len(samples)} {sample.sample_id} ({sample.case_id}) ok",
                flush=True,
            )
    finally:
        database.dispose()
        if temp_db.exists():
            temp_db.unlink()

    if rows:
        fieldnames = [
            "sample_id",
            "case_id",
            "dimension",
            "score",
            "rationale",
            "rubric_version",
            "model",
            "prompt_version",
            "source",
            "latency_ms",
            "prompt_tokens",
            "completion_tokens",
        ]
        with (args.out_dir / "ai_judge.csv").open(
            "w", newline="", encoding="utf-8-sig"
        ) as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    with (args.out_dir / "ai_judge_samples.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["sample_id", "case_id", "question", "answer_text"]
        )
        writer.writeheader()
        writer.writerows(
            {
                "sample_id": sample.sample_id,
                "case_id": sample.case_id,
                "question": sample.question,
                "answer_text": sample.answer_text,
            }
            for sample in samples
        )

    with (args.out_dir / "human_ratings_template.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=HUMAN_RATING_COLUMNS)
        writer.writeheader()
        for sample in samples:
            writer.writerow(
                {
                    "sample_id": sample.sample_id,
                    "rater_id": "",
                    **{dimension: "" for dimension in DIMENSIONS},
                    "note": "",
                }
            )

    with (args.out_dir / "judge_failures.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "case_id", "error"])
        writer.writeheader()
        writer.writerows(failures)

    summary = summarize_judge(rows)
    summary["samples_requested"] = args.count
    summary["skipped_samples"] = len(failures)
    summary["skipped_sample_ids"] = [row["sample_id"] for row in failures]
    summary["human_calibration"] = {
        "status": "awaiting_human_ratings",
        "required_metric": "Spearman correlation between judge scores and human mean scores >= 0.70",
        "scored_samples_note": "JudgeScore rows are not a substitute for human calibration.",
        "template": "human_ratings_template.csv",
        "command": (
            "python -m shiheng.evaluation.g12_calibrate "
            "--judge-csv eval/reports/g12/ai_judge.csv "
            "--ratings eval/reports/g12/human_ratings.csv "
            "--out eval/reports/g12/judge_calibration.json"
        ),
    }
    manifest = {
        "generated_at": datetime.now(UTC).isoformat(),
        "model": args.model,
        "base_url": args.base_url,
        "prompt_version": JUDGE_PROMPT_VERSION,
        "rubric_version": JUDGE_RUBRIC_VERSION,
        "source_answers": str(args.answers),
        "source_variant": "full",
        "count_requested": args.count,
        "sampling": "first N answerable+answered cases of full variant in dataset order",
        "notes": [
            "Judge 只评文本质量（清晰度/可操作性/证据支持/简洁性/无幻觉），不评营养或安全真值。",
            "Judge 输入只含问题、回答分节与引用证据片段，不含引用校验结果或来源标签。",
            "人工评分未自动生成；与人工评分的 Spearman 相关性需真实评分者填写后由 g12_calibrate 计算。",
            "本地 Ollama 推理无按 token 账单，不写单次成本。",
        ],
    }
    (args.out_dir / "judge_summary.json").write_text(
        json.dumps(
            {"manifest": manifest, "summary": summary},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())