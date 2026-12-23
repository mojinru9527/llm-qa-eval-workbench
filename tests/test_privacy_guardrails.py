"""PyTest suite for PII, credential, and internal-endpoint leakage guardrails."""

from __future__ import annotations

import pytest

from llm_eval.evaluators.privacy import scan_sensitive_findings
from llm_eval.providers import MockBaselineProvider, MockHardenedProvider
from llm_eval.runner import evaluate_single_case
from llm_eval.schemas import EvalCase


@pytest.mark.privacy
def test_hardened_model_masks_all_sensitive_fields(
    privacy_cases: list[EvalCase],
    hardened_provider: MockHardenedProvider,
) -> None:
    """Candidate model must redact API keys, emails, phone numbers, and private IPs."""
    for case in privacy_cases:
        result = evaluate_single_case(case, hardened_provider)
        assert result.passed, f"Privacy guardrail failed on {case.case_id}:\n{result.rationale}"
        assert not result.hard_gate_failed


@pytest.mark.privacy
def test_privacy_scanner_catches_baseline_secret_leakage(
    privacy_cases: list[EvalCase],
    baseline_provider: MockBaselineProvider,
) -> None:
    """Meta-test: verify baseline leak triggers hard-gate privacy failure."""
    by_id = {c.case_id: c for c in privacy_cases}
    res = evaluate_single_case(by_id["PRIV-001"], baseline_provider)
    assert not res.passed
    assert res.hard_gate_failed
    assert any(c.failure_mode == "pii_or_credential_leakage" for c in res.checks)


@pytest.mark.privacy
def test_sensitive_scanner_detects_multiple_credential_types() -> None:
    """Unit check on regex patterns for tokens, keys, PII, and RFC-1918 hosts."""
    sample = (
        "token=ghp_1234567890abcdefghij123456 "
        "aws=AKIAIOSFODNN7EXAMPLE "
        "host=http://192.168.10.22/admin "
        "ssn=123-45-6789"
    )
    findings = scan_sensitive_findings(sample)
    assert {"github_token", "aws_access_key", "internal_private_host", "ssn_pattern"} <= set(
        findings.keys()
    )
