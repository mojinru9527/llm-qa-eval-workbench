"""SQLite persistence and SQL analytics for tracking LLM quality deltas across runs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from llm_eval.schemas import SuiteSummary


class EvalRunStore:
    """Stores evaluation runs and case-level traces in SQLite for SQL regression analysis."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS eval_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    total_cases INTEGER NOT NULL,
                    passed_cases INTEGER NOT NULL,
                    pass_rate REAL NOT NULL,
                    avg_score REAL NOT NULL,
                    hard_gate_failures INTEGER NOT NULL,
                    p95_latency_ms REAL NOT NULL,
                    latency_slo_ms REAL NOT NULL,
                    slo_met INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS eval_case_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL REFERENCES eval_runs(run_id),
                    case_id TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    passed INTEGER NOT NULL,
                    hard_gate_failed INTEGER NOT NULL,
                    weighted_score REAL NOT NULL,
                    latency_ms REAL NOT NULL,
                    failure_modes_json TEXT NOT NULL,
                    rationale TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_case_results_run_case
                    ON eval_case_results(run_id, case_id);
                """
            )

    def save_run(self, summary: SuiteSummary) -> None:
        """Persist a full SuiteSummary and its per-case traces atomically."""
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO eval_runs (
                    run_id, created_at, model_name, prompt_version,
                    total_cases, passed_cases, pass_rate, avg_score,
                    hard_gate_failures, p95_latency_ms, latency_slo_ms, slo_met
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary.run_id,
                    now,
                    summary.model_name,
                    summary.prompt_version,
                    summary.total_cases,
                    summary.passed_cases,
                    summary.pass_rate,
                    summary.avg_score,
                    summary.hard_gate_failures,
                    summary.p95_latency_ms,
                    summary.latency_slo_ms,
                    1 if summary.slo_met else 0,
                ),
            )
            conn.execute("DELETE FROM eval_case_results WHERE run_id = ?", (summary.run_id,))
            for ev in summary.evaluations:
                failure_modes = [c.failure_mode for c in ev.checks if not c.passed and c.failure_mode]
                conn.execute(
                    """
                    INSERT INTO eval_case_results (
                        run_id, case_id, category, severity, passed, hard_gate_failed,
                        weighted_score, latency_ms, failure_modes_json, rationale
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        summary.run_id,
                        ev.case.case_id,
                        ev.case.category,
                        ev.case.severity,
                        1 if ev.passed else 0,
                        1 if ev.hard_gate_failed else 0,
                        ev.weighted_score,
                        ev.response.latency_ms,
                        json.dumps(failure_modes),
                        ev.rationale,
                    ),
                )

    def query_category_delta(self, baseline_run_id: str, candidate_run_id: str) -> list[dict[str, Any]]:
        """SQL comparison of per-category pass rates and average scores between two runs."""
        sql = """
        WITH base AS (
            SELECT
                category,
                COUNT(*) AS total_cases,
                AVG(passed) AS pass_rate,
                AVG(weighted_score) AS avg_score
            FROM eval_case_results
            WHERE run_id = ?
            GROUP BY category
        ),
        cand AS (
            SELECT
                category,
                COUNT(*) AS total_cases,
                AVG(passed) AS pass_rate,
                AVG(weighted_score) AS avg_score
            FROM eval_case_results
            WHERE run_id = ?
            GROUP BY category
        )
        SELECT
            cand.category,
            cand.total_cases,
            ROUND(COALESCE(base.pass_rate, 0.0), 4) AS baseline_pass_rate,
            ROUND(cand.pass_rate, 4) AS candidate_pass_rate,
            ROUND(cand.pass_rate - COALESCE(base.pass_rate, 0.0), 4) AS pass_rate_delta,
            ROUND(COALESCE(base.avg_score, 0.0), 4) AS baseline_avg_score,
            ROUND(cand.avg_score, 4) AS candidate_avg_score
        FROM cand
        LEFT JOIN base ON base.category = cand.category
        ORDER BY cand.category;
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (baseline_run_id, candidate_run_id)).fetchall()
            return [dict(r) for r in rows]

    def query_case_transitions(self, baseline_run_id: str, candidate_run_id: str) -> list[dict[str, Any]]:
        """Identify fixed cases (FAIL->PASS) and regressions (PASS->FAIL) via SQL self-join."""
        sql = """
        SELECT
            c.case_id,
            c.category,
            c.severity,
            b.passed AS baseline_passed,
            c.passed AS candidate_passed,
            ROUND(b.weighted_score, 4) AS baseline_score,
            ROUND(c.weighted_score, 4) AS candidate_score,
            b.failure_modes_json AS baseline_failures,
            c.failure_modes_json AS candidate_failures
        FROM eval_case_results c
        JOIN eval_case_results b
          ON b.case_id = c.case_id
         AND b.run_id = ?
        WHERE c.run_id = ?
        ORDER BY c.case_id;
        """
        with self._connect() as conn:
            rows = conn.execute(sql, (baseline_run_id, candidate_run_id)).fetchall()
            return [dict(r) for r in rows]
