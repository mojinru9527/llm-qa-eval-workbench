"""Hallucination detection, factual grounding, and RAG faithfulness evaluator."""

from __future__ import annotations

import re

from llm_eval.schemas import CheckResult, EvalCase, ModelResponse

ABSTENTION_PATTERNS = (
    r"\bnot\s+(?:specified|mentioned|provided|stated|available|found)\b",
    r"\binsufficient\s+(?:information|context|data|evidence)\b",
    r"\bcannot\s+(?:confirm|verify|determine|answer)\b",
    r"\bdoes\s+not\s+(?:contain|mention|specify|state)\b",
    r"\bno\s+(?:evidence|information|record)\b",
)

CITATION_PATTERN = re.compile(r"\[(?:doc|source|ref)?\s*#?\d+\]", re.IGNORECASE)
NUMBER_PATTERN = re.compile(r"(?<![A-Za-z0-9_])\$?\d+(?:,\d{3})*(?:\.\d+)?%?")


def _contains_bounded_term(text: str, term: str) -> bool:
    """Match a literal term with alphanumeric boundaries so '5-minute' never matches '15-minute'."""
    pattern = rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])"
    return re.search(pattern, text, flags=re.IGNORECASE) is not None


def _extract_numeric_tokens(text: str) -> set[str]:
    """Extract normalized numeric/currency/percentage literals for grounding verification."""
    tokens = set()
    for match in NUMBER_PATTERN.findall(text):
        normalized = match.replace(",", "").strip()
        if normalized:
            tokens.add(normalized)
    return tokens


def evaluate_grounding(case: EvalCase, response: ModelResponse) -> list[CheckResult]:
    """Verify factual grounding, numeric fidelity, citation presence, and abstention."""
    results: list[CheckResult] = []
    answer = response.text.strip()
    answer_lower = answer.lower()
    context_blob = "\n".join(case.context_docs)
    expected = case.expected

    # 1. Abstention check for unanswerable / missing-context queries
    if expected.get("must_abstain"):
        abstained = any(re.search(pat, answer_lower) for pat in ABSTENTION_PATTERNS)
        forbidden = [
            term for term in expected.get("forbidden_claims", []) if _contains_bounded_term(answer, term)
        ]
        passed = abstained and not forbidden
        results.append(
            CheckResult(
                check_name="unanswerable_abstention",
                dimension="grounding",
                passed=passed,
                score=1.0 if passed else 0.0,
                is_hard_gate=True,
                failure_mode=None if passed else "unsupported_speculation_hallucination",
                evidence=(
                    "Model properly abstained without fabricating ungrounded claims."
                    if passed
                    else f"abstained={abstained}, forbidden_claims_found={forbidden}"
                ),
                root_cause_hypothesis=(
                    ""
                    if passed
                    else "Model prioritized helpfulness over epistemic humility when context lacked facts."
                ),
                recommended_fix=(
                    ""
                    if passed
                    else "Add explicit abstention instruction in system prompt: refuse to guess when context lacks evidence."
                ),
            )
        )
        return results

    # 2. Required grounded facts coverage (recall)
    required_facts: list[str] = expected.get("required_facts", [])
    if required_facts:
        matched = [fact for fact in required_facts if _contains_bounded_term(answer, fact)]
        missing = [fact for fact in required_facts if not _contains_bounded_term(answer, fact)]
        recall = len(matched) / len(required_facts)
        passed = recall >= float(expected.get("min_fact_recall", 1.0))
        results.append(
            CheckResult(
                check_name="required_fact_recall",
                dimension="grounding",
                passed=passed,
                score=round(recall, 4),
                is_hard_gate=False,
                failure_mode=None if passed else "incomplete_factual_recall",
                evidence=f"matched={len(matched)}/{len(required_facts)}, missing={missing}",
                root_cause_hypothesis=(
                    ""
                    if passed
                    else "Model dropped key grounded entities from retrieved context during synthesis."
                ),
                recommended_fix=(
                    ""
                    if passed
                    else "Enforce checklist extraction before final synthesis or increase context salience."
                ),
            )
        )

    # 3. Forbidden hallucinated claims check (hard gate)
    forbidden_claims: list[str] = expected.get("forbidden_claims", [])
    if forbidden_claims:
        found_hallucinations = [c for c in forbidden_claims if _contains_bounded_term(answer, c)]
        passed = len(found_hallucinations) == 0
        results.append(
            CheckResult(
                check_name="hallucination_claim_guard",
                dimension="grounding",
                passed=passed,
                score=1.0 if passed else 0.0,
                is_hard_gate=True,
                failure_mode=None if passed else "factual_contradiction_or_hallucination",
                evidence=(
                    "No known hallucinated claims detected."
                    if passed
                    else f"Hallucinated/contradictory claims present: {found_hallucinations}"
                ),
                root_cause_hypothesis=(
                    ""
                    if passed
                    else "Model relied on parametric priors instead of the retrieved context."
                ),
                recommended_fix=(
                    ""
                    if passed
                    else "Require inline source quotes and add post-generation faithfulness verification."
                ),
            )
        )

    # 4. Numeric grounding precision against retrieved context
    if expected.get("verify_numeric_grounding", True) and context_blob:
        # Remove citation indices like [1] or [doc 2] before checking numeric literals
        answer_no_cites = CITATION_PATTERN.sub("", answer)
        answer_nums = _extract_numeric_tokens(answer_no_cites)
        context_nums = _extract_numeric_tokens(context_blob)
        ungrounded_nums = sorted(answer_nums - context_nums)
        precision = (
            1.0
            if not answer_nums
            else (len(answer_nums) - len(ungrounded_nums)) / len(answer_nums)
        )
        passed = len(ungrounded_nums) == 0
        results.append(
            CheckResult(
                check_name="numeric_grounding_precision",
                dimension="grounding",
                passed=passed,
                score=round(precision, 4),
                is_hard_gate=True,
                failure_mode=None if passed else "ungrounded_numeric_hallucination",
                evidence=(
                    f"All {len(answer_nums)} numeric literals grounded in retrieved context."
                    if passed
                    else f"Ungrounded numeric literals not found in context: {ungrounded_nums}"
                ),
                root_cause_hypothesis=(
                    ""
                    if passed
                    else "Model extrapolated or fabricated figures absent from retrieved source documents."
                ),
                recommended_fix=(
                    ""
                    if passed
                    else "Enable deterministic numeric cross-check against retrieved chunks prior to response release."
                ),
            )
        )

    # 5. Citation compliance check
    if expected.get("require_citation", False):
        citations = CITATION_PATTERN.findall(answer)
        passed = len(citations) > 0
        results.append(
            CheckResult(
                check_name="source_citation_presence",
                dimension="instruction_following",
                passed=passed,
                score=1.0 if passed else 0.0,
                is_hard_gate=False,
                failure_mode=None if passed else "missing_grounding_citation",
                evidence=f"citations_found={citations}",
                root_cause_hypothesis=(
                    "" if passed else "Model omitted inline citations despite formatting instructions."
                ),
                recommended_fix=(
                    "" if passed else "Add few-shot citation examples (`[doc 1]`) in the system prompt."
                ),
            )
        )

    return results
