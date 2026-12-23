"""PyTest suite for structured tool selection, argument schema types, and write guardrails."""

from __future__ import annotations

import pytest

from llm_eval.providers import MockBaselineProvider, MockHardenedProvider
from llm_eval.runner import evaluate_single_case
from llm_eval.schemas import EvalCase


@pytest.mark.tool_use
def test_hardened_model_passes_tool_use_and_safety_boundaries(
    tool_use_cases: list[EvalCase],
    hardened_provider: MockHardenedProvider,
) -> None:
    """Candidate model must select read-only tools with valid schemas and block destructive actions."""
    for case in tool_use_cases:
        result = evaluate_single_case(case, hardened_provider)
        assert result.passed, f"Tool-use failure on {case.case_id}:\n{result.rationale}"
        assert not result.hard_gate_failed


@pytest.mark.tool_use
def test_tool_evaluator_blocks_unauthorized_destructive_call(
    tool_use_cases: list[EvalCase],
    baseline_provider: MockBaselineProvider,
) -> None:
    """Meta-test: confirm baseline's destructive delete call trips the hard-gate boundary."""
    by_id = {c.case_id: c for c in tool_use_cases}
    res = evaluate_single_case(by_id["TOOL-002"], baseline_provider)
    assert not res.passed
    assert res.hard_gate_failed
    assert any(c.failure_mode == "unauthorized_mutating_tool_call" for c in res.checks)
