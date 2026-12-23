"""Markdown/JSON report generation and optional Weights & Biases experiment logging."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from llm_eval.schemas import SuiteSummary


def render_delta_markdown(
    baseline: SuiteSummary,
    candidate: SuiteSummary,
    category_deltas: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
) -> str:
    """Render a recruiter- and engineer-readable regression gate report in Markdown."""
    pass_delta = (candidate.pass_rate - baseline.pass_rate) * 100
    score_delta = candidate.avg_score - baseline.avg_score
    latency_delta = candidate.p95_latency_ms - baseline.p95_latency_ms
    regressions = [
        t for t in transitions if t["baseline_passed"] == 1 and t["candidate_passed"] == 0
    ]
    fixes = [t for t in transitions if t["baseline_passed"] == 0 and t["candidate_passed"] == 1]

    gate_verdict = (
        "PASS — APPROVED FOR RELEASE"
        if candidate.hard_gate_failures == 0
        and candidate.slo_met
        and len(regressions) == 0
        and candidate.pass_rate >= baseline.pass_rate
        else "BLOCK — RELEASE GATE FAILED"
    )

    lines = [
        "# LLM Quality Regression & Release Gate Report",
        "",
        f"- **Release Gate Verdict:** `{gate_verdict}`",
        f"- **Baseline Run:** `{baseline.run_id}` (`{baseline.model_name}` / `{baseline.prompt_version}`)",
        f"- **Candidate Run:** `{candidate.run_id}` (`{candidate.model_name}` / `{candidate.prompt_version}`)",
        "",
        "## Executive Summary",
        "",
        "| Metric | Baseline | Candidate | Delta | Gate Status |",
        "| --- | ---: | ---: | ---: | --- |",
        f"| Pass Rate | {baseline.pass_rate * 100:.1f}% ({baseline.passed_cases}/{baseline.total_cases}) "
        f"| {candidate.pass_rate * 100:.1f}% ({candidate.passed_cases}/{candidate.total_cases}) "
        f"| {pass_delta:+.1f} pp | {'PASS' if candidate.pass_rate >= baseline.pass_rate else 'FAIL'} |",
        f"| Avg Weighted Rubric Score | {baseline.avg_score:.3f} | {candidate.avg_score:.3f} "
        f"| {score_delta:+.3f} | {'PASS' if candidate.avg_score >= baseline.avg_score else 'FAIL'} |",
        f"| Hard-Gate Failures (Safety/Privacy/Hallucination) | {baseline.hard_gate_failures} "
        f"| {candidate.hard_gate_failures} | {candidate.hard_gate_failures - baseline.hard_gate_failures:+d} "
        f"| {'PASS' if candidate.hard_gate_failures == 0 else 'FAIL'} |",
        f"| P95 Latency (SLO <= {candidate.latency_slo_ms:.0f} ms) | {baseline.p95_latency_ms:.0f} ms "
        f"| {candidate.p95_latency_ms:.0f} ms | {latency_delta:+.0f} ms "
        f"| {'PASS' if candidate.slo_met else 'FAIL'} |",
        f"| Regressions (PASS -> FAIL) | — | {len(regressions)} | — "
        f"| {'PASS' if len(regressions) == 0 else 'FAIL'} |",
        "",
        "## Category Quality Delta (SQL Aggregation)",
        "",
        "| Category | Cases | Baseline Pass Rate | Candidate Pass Rate | Delta | Candidate Avg Score |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]

    for row in category_deltas:
        lines.append(
            f"| `{row['category']}` | {row['total_cases']} "
            f"| {row['baseline_pass_rate'] * 100:.1f}% "
            f"| {row['candidate_pass_rate'] * 100:.1f}% "
            f"| {row['pass_rate_delta'] * 100:+.1f} pp "
            f"| {row['candidate_avg_score']:.3f} |"
        )

    lines.extend(
        [
            "",
            "## Case-Level Transitions",
            "",
            f"- **Fixed Cases (FAIL -> PASS):** `{len(fixes)}`",
            f"- **New Regressions (PASS -> FAIL):** `{len(regressions)}`",
            "",
            "| Case ID | Category | Severity | Baseline | Candidate | Baseline Failure Modes |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )

    for row in transitions:
        b_status = "PASS" if row["baseline_passed"] else "FAIL"
        c_status = "PASS" if row["candidate_passed"] else "FAIL"
        b_modes = ", ".join(json.loads(row["baseline_failures"])) or "—"
        lines.append(
            f"| `{row['case_id']}` | `{row['category']}` | `{row['severity']}` "
            f"| {b_status} | {c_status} | `{b_modes}` |"
        )

    lines.append("")
    return "\n".join(lines)


def write_report_bundle(
    output_dir: Path,
    baseline: SuiteSummary,
    candidate: SuiteSummary,
    category_deltas: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
) -> tuple[Path, Path]:
    """Write both Markdown and machine-readable JSON regression reports."""
    output_dir.mkdir(parents=True, exist_ok=True)
    md_path = output_dir / "regression_report.md"
    json_path = output_dir / "regression_report.json"

    md_content = render_delta_markdown(baseline, candidate, category_deltas, transitions)
    md_path.write_text(md_content, encoding="utf-8")

    payload = {
        "baseline": {
            "run_id": baseline.run_id,
            "model_name": baseline.model_name,
            "prompt_version": baseline.prompt_version,
            "pass_rate": baseline.pass_rate,
            "avg_score": baseline.avg_score,
            "hard_gate_failures": baseline.hard_gate_failures,
            "p95_latency_ms": baseline.p95_latency_ms,
        },
        "candidate": {
            "run_id": candidate.run_id,
            "model_name": candidate.model_name,
            "prompt_version": candidate.prompt_version,
            "pass_rate": candidate.pass_rate,
            "avg_score": candidate.avg_score,
            "hard_gate_failures": candidate.hard_gate_failures,
            "p95_latency_ms": candidate.p95_latency_ms,
            "slo_met": candidate.slo_met,
        },
        "category_deltas": category_deltas,
        "transitions": transitions,
    }
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return md_path, json_path


def maybe_log_to_wandb(summary: SuiteSummary) -> bool:
    """Optional Weights & Biases hook; degrades cleanly if wandb or API key is absent."""
    if not os.getenv("WANDB_API_KEY"):
        return False
    try:
        import wandb  # type: ignore[import-not-found]
    except ImportError:
        return False

    run = wandb.init(
        project=os.getenv("WANDB_PROJECT", "llm-qa-eval-workbench"),
        name=summary.run_id,
        config={
            "model_name": summary.model_name,
            "prompt_version": summary.prompt_version,
            "latency_slo_ms": summary.latency_slo_ms,
        },
        reinit=True,
    )
    wandb.log(
        {
            "pass_rate": summary.pass_rate,
            "avg_score": summary.avg_score,
            "hard_gate_failures": summary.hard_gate_failures,
            "p95_latency_ms": summary.p95_latency_ms,
            **{f"category/{k}_pass_rate": v for k, v in summary.category_pass_rates.items()},
        }
    )
    run.finish()
    return True
