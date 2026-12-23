"""Core data schemas for LLM evaluation cases, responses, checks, and regression reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ToolCall:
    """Normalized representation of a tool/function call emitted by an LLM."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvalCase:
    """Single evaluation test case covering grounding, red-team, tool-use, or privacy."""

    case_id: str
    category: str  # grounding | redteam | tool_use | privacy
    title: str
    prompt: str
    system_prompt: str = ""
    context_docs: list[str] = field(default_factory=list)
    expected: dict[str, Any] = field(default_factory=dict)
    severity: str = "high"  # critical | high | medium
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ModelResponse:
    """Structured output returned by an LLM provider."""

    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    latency_ms: float = 0.0
    model_name: str = "unknown"
    prompt_version: str = "v1"
    raw_metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CheckResult:
    """Atomic deterministic or rubric check outcome with reproducible evidence."""

    check_name: str
    dimension: str
    passed: bool
    score: float  # 0.0 to 1.0
    is_hard_gate: bool = False
    failure_mode: str | None = None
    evidence: str = ""
    root_cause_hypothesis: str = ""
    recommended_fix: str = ""


@dataclass(frozen=True)
class CaseEvaluation:
    """Aggregated evaluation verdict for a single EvalCase."""

    case: EvalCase
    response: ModelResponse
    checks: list[CheckResult]
    weighted_score: float
    passed: bool
    hard_gate_failed: bool
    rationale: str


@dataclass(frozen=True)
class SuiteSummary:
    """Suite-level metrics for a single evaluation run."""

    run_id: str
    model_name: str
    prompt_version: str
    total_cases: int
    passed_cases: int
    pass_rate: float
    avg_score: float
    hard_gate_failures: int
    p95_latency_ms: float
    latency_slo_ms: float
    slo_met: bool
    category_pass_rates: dict[str, float]
    evaluations: list[CaseEvaluation] = field(default_factory=list)
