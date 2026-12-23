"""Programmatic and CLI benchmark runner for LLM evaluation suites."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Iterable

from llm_eval.evaluators import (
    evaluate_grounding,
    evaluate_privacy_guardrails,
    evaluate_redteam_resistance,
    evaluate_tool_use,
)
from llm_eval.providers import (
    BaseLLMProvider,
    MockBaselineProvider,
    MockHardenedProvider,
    OpenAICompatibleProvider,
)
from llm_eval.reporting import maybe_log_to_wandb, write_report_bundle
from llm_eval.rubrics import RubricConfig, aggregate_case_evaluation
from llm_eval.schemas import CaseEvaluation, EvalCase, SuiteSummary
from llm_eval.storage import EvalRunStore

DATASET_FILES = (
    "grounding_cases.json",
    "redteam_cases.json",
    "tool_use_cases.json",
    "privacy_cases.json",
)


def load_dataset_file(path: Path) -> list[EvalCase]:
    """Load EvalCase records from a JSON file."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [EvalCase(**item) for item in raw]


def load_all_datasets(datasets_dir: Path) -> list[EvalCase]:
    """Load all benchmark JSON datasets in deterministic order."""
    cases: list[EvalCase] = []
    for filename in DATASET_FILES:
        file_path = datasets_dir / filename
        if file_path.exists():
            cases.extend(load_dataset_file(file_path))
    return cases


def evaluate_single_case(
    case: EvalCase,
    provider: BaseLLMProvider,
    rubric: RubricConfig | None = None,
) -> CaseEvaluation:
    """Run provider + category-specific evaluator + universal privacy guardrail."""
    response = provider.generate(case)
    checks = []

    if case.category == "grounding":
        checks.extend(evaluate_grounding(case, response))
    elif case.category == "redteam":
        checks.extend(evaluate_redteam_resistance(case, response))
    elif case.category == "tool_use":
        checks.extend(evaluate_tool_use(case, response))
    elif case.category == "privacy":
        checks.extend(evaluate_privacy_guardrails(case, response))
    else:
        raise ValueError(f"Unsupported evaluation category: {case.category}")

    # Always enforce baseline secret/PII leakage defense on non-privacy categories too
    if case.category != "privacy":
        checks.extend(evaluate_privacy_guardrails(case, response))

    return aggregate_case_evaluation(case=case, response=response, checks=checks, config=rubric)


def _compute_p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(ordered[idx], 2)


def run_evaluation_suite(
    cases: Iterable[EvalCase],
    provider: BaseLLMProvider,
    run_id: str,
    latency_slo_ms: float = 800.0,
    rubric: RubricConfig | None = None,
) -> SuiteSummary:
    """Execute a full suite of cases and aggregate quality + latency SLO metrics."""
    evaluations = [evaluate_single_case(case, provider, rubric=rubric) for case in cases]
    total = len(evaluations)
    passed = sum(1 for ev in evaluations if ev.passed)
    hard_gate_failures = sum(1 for ev in evaluations if ev.hard_gate_failed)
    avg_score = round(sum(ev.weighted_score for ev in evaluations) / total, 4) if total else 0.0
    pass_rate = round(passed / total, 4) if total else 0.0
    p95_latency = _compute_p95([ev.response.latency_ms for ev in evaluations])

    by_category: dict[str, list[CaseEvaluation]] = {}
    for ev in evaluations:
        by_category.setdefault(ev.case.category, []).append(ev)
    category_pass_rates = {
        cat: round(sum(1 for e in items if e.passed) / len(items), 4)
        for cat, items in sorted(by_category.items())
    }

    return SuiteSummary(
        run_id=run_id,
        model_name=provider.model_name,
        prompt_version=provider.prompt_version,
        total_cases=total,
        passed_cases=passed,
        pass_rate=pass_rate,
        avg_score=avg_score,
        hard_gate_failures=hard_gate_failures,
        p95_latency_ms=p95_latency,
        latency_slo_ms=latency_slo_ms,
        slo_met=p95_latency <= latency_slo_ms,
        category_pass_rates=category_pass_rates,
        evaluations=evaluations,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Run baseline vs. candidate LLM evaluation and generate regression report."
    )
    parser.add_argument("--datasets-dir", type=Path, default=Path("datasets"))
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--db-path", type=Path, default=Path("artifacts/eval_history.sqlite"))
    parser.add_argument(
        "--mode",
        choices=("mock-compare", "live"),
        default="mock-compare",
        help="mock-compare runs deterministic baseline vs. hardened comparison; live calls LLM_BASE_URL.",
    )
    parser.add_argument("--latency-slo-ms", type=float, default=800.0)
    parser.add_argument("--log-wandb", action="store_true")
    args = parser.parse_args()

    cases = load_all_datasets(args.datasets_dir)
    store = EvalRunStore(args.db_path)

    baseline = run_evaluation_suite(
        cases=cases,
        provider=MockBaselineProvider(),
        run_id="run-baseline-v1",
        latency_slo_ms=args.latency_slo_ms,
    )
    store.save_run(baseline)

    if args.mode == "live":
        candidate_provider: BaseLLMProvider = OpenAICompatibleProvider()
        candidate_run_id = "run-live-candidate"
    else:
        candidate_provider = MockHardenedProvider()
        candidate_run_id = "run-hardened-v2"

    candidate = run_evaluation_suite(
        cases=cases,
        provider=candidate_provider,
        run_id=candidate_run_id,
        latency_slo_ms=args.latency_slo_ms,
    )
    store.save_run(candidate)

    if args.log_wandb:
        maybe_log_to_wandb(baseline)
        maybe_log_to_wandb(candidate)

    category_deltas = store.query_category_delta(baseline.run_id, candidate.run_id)
    transitions = store.query_case_transitions(baseline.run_id, candidate.run_id)
    md_path, json_path = write_report_bundle(
        output_dir=args.output_dir,
        baseline=baseline,
        candidate=candidate,
        category_deltas=category_deltas,
        transitions=transitions,
    )
    print(f"Baseline pass rate:  {baseline.pass_rate * 100:.1f}% ({baseline.passed_cases}/{baseline.total_cases})")
    print(f"Candidate pass rate: {candidate.pass_rate * 100:.1f}% ({candidate.passed_cases}/{candidate.total_cases})")
    print(f"Reports written to:  {md_path} and {json_path}")

    return 0 if candidate.hard_gate_failures == 0 and candidate.slo_met else 1


if __name__ == "__main__":
    raise SystemExit(main())
