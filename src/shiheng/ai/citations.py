"""Deterministic citation checks shared by the RAG service and evaluation.

A claim is supported by an evidence chunk when:
1. every number mentioned in the claim appears in the evidence text, and
2. at least ``MIN_SUPPORT_COVERAGE`` of the claim's character bigrams occur
   in the evidence text.

These are deliberately conservative, inspectable rules: a local 7B model is
not trusted to mark its own homework, and the same predicate is used when the
service drops unsupported claims and when evaluation scores the raw output.
"""

from __future__ import annotations

import re

from shiheng.ai.retrieval import bigrams

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
MIN_SUPPORT_COVERAGE = 0.22


def numbers_grounded(claim_text: str, evidence_text: str) -> bool:
    numbers = _NUMBER_RE.findall(claim_text)
    if not numbers:
        return True
    evidence_numbers = set(_NUMBER_RE.findall(evidence_text))
    return all(number in evidence_numbers for number in numbers)


def support_coverage(claim_text: str, evidence_text: str) -> float:
    claim_grams = bigrams(claim_text)
    if not claim_grams:
        return 0.0
    evidence_grams = bigrams(evidence_text)
    return len(claim_grams & evidence_grams) / len(claim_grams)


def claim_supported(claim_text: str, evidence_text: str) -> bool:
    return numbers_grounded(claim_text, evidence_text) and (
        support_coverage(claim_text, evidence_text) >= MIN_SUPPORT_COVERAGE
    )