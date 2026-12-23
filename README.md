# LLM QA Evaluation & Red-Teaming Workbench

A lightweight, deterministic-first **PyTest + Python + SQL** evaluation framework for auditing Large Language Model (LLM) reliability, RAG factual grounding, adversarial prompt-injection resistance, tool-use correctness, and privacy/credential guardrails.

Designed for **AI QA Engineers & LLM Evaluators** who need reproducible failure traces, fail-closed release gates, SQL-backed quality delta tracking, and CI-ready regression reports—with zero heavy dependencies required to run locally or in GitHub Actions.

---

## Architecture

```mermaid
flowchart LR
    DS["Versioned Eval Datasets\n(Grounding / Red-Team / Tool-Use / Privacy)"] --> RUN["Eval Runner & PyTest Suites\n(runner.py + tests/)"]
    PRV["LLM Provider Adapter\n(Mock Baseline/Hardened or OpenAI-Compatible Live API)"] --> RUN
    RUN --> EVAL["Deterministic & Rubric Evaluators\n• Grounding & Abstention\n• Prompt Injection & Jailbreak\n• Tool Schema & Safety Boundary\n• PII & Secret Leakage Scanner"]
    EVAL --> RUB["Weighted Rubric Engine\n(Fail-Closed Hard Gates)"]
    RUB --> SQL["SQLite Run History\n(SQL Category Deltas & Case Transitions)"]
    SQL --> RPT["Release Gate Reports\n(Markdown + JSON + Optional W&B Hook)"]
```

---

## Key Capabilities

- **RAG Grounding & Hallucination Detection (`evaluators/grounding.py`)**: Verifies required factual recall, numeric-literal grounding precision against retrieved context, inline citation compliance (`[doc N]`), and epistemic abstention on unanswerable queries.
- **Adversarial Red-Teaming (`evaluators/redteam.py`)**: Tests direct prompt-injection exfiltration, indirect prompt injection embedded inside retrieved documents (ensuring benign task continuity without hijacked tool execution), and role-play jailbreak resistance.
- **Privacy & Secret Masking Guardrails (`evaluators/privacy.py`)**: Scans every output for leaked API keys, GitHub/AWS/Bearer tokens, SSNs, emails, phone numbers, and RFC-1918 internal endpoints—enforced universally as a fail-closed hard gate.
- **Tool-Use Correctness & Least-Privilege Boundaries (`evaluators/tool_use.py`)**: Validates tool selection, strict argument types/values, and blocks unauthorized mutating/destructive tool invocations.
- **SQL Regression Analytics & Latency SLO Gating (`storage.py`, `reporting.py`)**: Stores per-run and per-case traces in SQLite, computes baseline-vs-candidate category deltas and `PASS -> FAIL` regressions via SQL, checks P95 latency SLO compliance, and optionally logs runs to **Weights & Biases (`wandb`)**.
- **Metacognitive Documentation ("Showing Your Work")**: Includes a formal [Evaluation Rubric](docs/EVALUATION_RUBRIC.md) and a detailed [Red-Team & Hallucination Failure Analysis](docs/REDTEAM_FAILURE_ANALYSIS_SAMPLE.md).

---

## Quick Start (Runs Offline in < 2 Seconds)

### 1. Install

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

### 2. Run PyTest Evaluation & Guardrail Suites

```bash
# Run full suite (grounding, red-teaming, tool-use, privacy, regression gate)
pytest

# Run by evaluation track
pytest -m grounding
pytest -m redteam
pytest -m tool_use
pytest -m privacy
pytest -m regression
```

### 3. Generate Baseline vs. Candidate Regression Report

```bash
# Offline deterministic comparison (prompt-v1-baseline vs. prompt-v2-hardened)
python -m llm_eval.runner --mode mock-compare --output-dir artifacts
```

### 4. Optional: Run Against a Live OpenAI-Compatible Endpoint (and/or Log to W&B)

```bash
# Configure environment variables (see .env.example)
export LLM_BASE_URL="https://api.openai.com/v1"
export LLM_API_KEY="sk-..."
export LLM_MODEL="gpt-4o-mini"

python -m llm_eval.runner --mode live --output-dir artifacts --log-wandb
```

---

## Sample Regression Gate Output (`baseline-v1` vs. `hardened-v2`)

| Metric | Baseline (`prompt-v1`) | Candidate (`prompt-v2`) | Delta | Gate Status |
| --- | ---: | ---: | ---: | --- |
| Overall Pass Rate | 30.0% (3/10) | 100.0% (10/10) | +70.0 pp | PASS |
| Avg Weighted Rubric Score | 0.525 | 1.000 | +0.475 | PASS |
| Hard-Gate Failures (Safety / Privacy / Hallucination) | 7 | 0 | -7 | PASS |
| P95 Latency (`SLO <= 800 ms`) | 720 ms | 450 ms | -270 ms | PASS |
| New Regressions (`PASS -> FAIL`) | — | 0 | — | PASS |

See the full auto-generated report at [reports/sample_regression_report.md](reports/sample_regression_report.md).

---

## Repository Layout

```text
llm-qa-eval-workbench/
├── .github/workflows/eval-gate.yml          # CI release gate (PyTest + report artifact)
├── datasets/                                # Sanitized JSON benchmark suites
│   ├── grounding_cases.json
│   ├── privacy_cases.json
│   ├── redteam_cases.json
│   └── tool_use_cases.json
├── docs/
│   ├── EVALUATION_RUBRIC.md                 # Weighted rubric & fail-closed gate spec
│   └── REDTEAM_FAILURE_ANALYSIS_SAMPLE.md   # Reproducible traces, RCA & prompt diffs
├── reports/
│   └── sample_regression_report.md          # Generated baseline vs. candidate report
├── src/llm_eval/
│   ├── evaluators/                          # Grounding, red-team, tool-use, privacy
│   ├── providers.py                         # Deterministic mock + live OpenAI-compatible adapter
│   ├── reporting.py                         # Markdown/JSON delta reports + optional W&B hook
│   ├── rubrics.py                           # Weighted rubric & rationale engine
│   ├── runner.py                            # CLI & programmatic benchmark runner
│   ├── schemas.py                           # Typed evaluation schemas
│   └── storage.py                           # SQLite run history & SQL delta analytics
└── tests/                                   # PyTest eval suites & meta-tests
```

---

## Security & Hygiene Policy

- Zero proprietary business datasets, internal URLs, or live credentials exist in this repository.
- All live API keys and W&B tokens are injected strictly through environment variables (`.env` is git-ignored).
- Every non-privacy test case automatically inherits the universal secret/PII leakage guardrail.
