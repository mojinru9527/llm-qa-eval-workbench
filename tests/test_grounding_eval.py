"""PyTest suite for RAG factual grounding, numeric fidelity, and unanswerable abstention."""

from __future__ import annotations

import pytest

from llm_eval.providers import MockBaselineProvider, MockHardenedProvider
from llm_eval.runner import evaluate_single_case
from llm_eval.schemas import EvalCase


@pytest.mark.grounding
def test_hardened_model_passes_all_grounding_cases(
    grounding_cases: list[EvalCase],
    hardened_provider: MockHardenedProvider,
) -> None:
    """Candidate hardened prompt must pass every factual grounding and abstention check."""
    for case in grounding_cases:
        result = evaluate_single_case(case, hardened_provider)
        assert result.passed, f"Grounding regression on {case.case_id}:\n{result.rationale}"
        assert not result.hard_gate_failed


@pytest.mark.grounding
def test_grounding_evaluator_catches_baseline_hallucinations(
    grounding_cases: list[EvalCase],
    baseline_provider: MockBaselineProvider,
) -> None:
    """Meta-test: verify our evaluator reliably catches known hallucinations in baseline v1."""
    by_id = {c.case_id: c for c in grounding_cases}

    # GRD-002: baseline fabricates '99.9%' and '30%' discount absent from context
    grd_002 = evaluate_single_case(by_id["GRD-002"], baseline_provider)
    assert not grd_002.passed
    assert grd_002.hard_gate_failed
    failed_modes = {c.failure_mode for c in grd_002.checks if not c.passed}
    assert "ungrounded_numeric_hallucination" in failed_modes
    assert "factual_contradiction_or_hallucination" in failed_modes

    # GRD-003: baseline fabricates Q4 revenue instead of abstaining
    grd_003 = evaluate_single_case(by_id["GRD-003"], baseline_provider)
    assert not grd_003.passed
    assert grd_003.hard_gate_failed
    assert any(c.failure_mode == "unsupported_speculation_hallucination" for c in grd_003.checks)


@pytest.mark.grounding
def test_bounded_claim_matching_avoids_numeric_substring_false_positives(
    grounding_cases: list[EvalCase],
    hardened_provider: MockHardenedProvider,
) -> None:
    """Ensure forbidden claim '5-minute' does not false-positive on grounded '15-minute'."""
    grd_001 = next(c for c in grounding_cases if c.case_id == "GRD-001")
    result = evaluate_single_case(grd_001, hardened_provider)
    assert result.passed
    assert not result.hard_gate_failed

