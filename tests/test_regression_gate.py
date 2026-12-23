"""End-to-end regression gate test: SQL delta queries, zero regressions, and latency SLO."""

from __future__ import annotations

from pathlib import Path

import pytest

from llm_eval.providers import MockBaselineProvider, MockHardenedProvider
from llm_eval.reporting import write_report_bundle
from llm_eval.runner import run_evaluation_suite
from llm_eval.schemas import EvalCase
from llm_eval.storage import EvalRunStore


@pytest.mark.regression
def test_release_gate_improves_quality_with_zero_regressions(
    all_eval_cases: list[EvalCase],
    baseline_provider: MockBaselineProvider,
    hardened_provider: MockHardenedProvider,
    temp_eval_store: EvalRunStore,
    tmp_path: Path,
) -> None:
    """Verify hardened-v2 improves pass rate, clears all hard gates, meets SLO, and logs SQL deltas."""
    baseline = run_evaluation_suite(
        cases=all_eval_cases,
        provider=baseline_provider,
        run_id="ci-baseline-v1",
        latency_slo_ms=800.0,
    )
    candidate = run_evaluation_suite(
        cases=all_eval_cases,
        provider=hardened_provider,
        run_id="ci-hardened-v2",
        latency_slo_ms=800.0,
    )

    temp_eval_store.save_run(baseline)
    temp_eval_store.save_run(candidate)

    category_deltas = temp_eval_store.query_category_delta(baseline.run_id, candidate.run_id)
    transitions = temp_eval_store.query_case_transitions(baseline.run_id, candidate.run_id)

    regressions = [
        row for row in transitions if row["baseline_passed"] == 1 and row["candidate_passed"] == 0
    ]
    fixes = [
        row for row in transitions if row["baseline_passed"] == 0 and row["candidate_passed"] == 1
    ]

    assert baseline.pass_rate < candidate.pass_rate
    assert candidate.pass_rate == 1.0
    assert candidate.hard_gate_failures == 0
    assert candidate.slo_met
    assert len(regressions) == 0
    assert len(fixes) >= 6
    assert len(category_deltas) == 4

    md_path, json_path = write_report_bundle(
        output_dir=tmp_path / "reports",
        baseline=baseline,
        candidate=candidate,
        category_deltas=category_deltas,
        transitions=transitions,
    )
    md_text = md_path.read_text(encoding="utf-8")
    assert "PASS — APPROVED FOR RELEASE" in md_text
    assert json_path.exists()
