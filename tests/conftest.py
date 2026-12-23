"""Shared PyTest fixtures for deterministic LLM evaluation and regression gating."""

from __future__ import annotations

from pathlib import Path

import pytest

from llm_eval.providers import MockBaselineProvider, MockHardenedProvider
from llm_eval.runner import load_all_datasets, load_dataset_file
from llm_eval.schemas import EvalCase
from llm_eval.storage import EvalRunStore

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = REPO_ROOT / "datasets"


@pytest.fixture(scope="session")
def baseline_provider() -> MockBaselineProvider:
    return MockBaselineProvider()


@pytest.fixture(scope="session")
def hardened_provider() -> MockHardenedProvider:
    return MockHardenedProvider()


@pytest.fixture(scope="session")
def all_eval_cases() -> list[EvalCase]:
    return load_all_datasets(DATASETS_DIR)


@pytest.fixture(scope="session")
def grounding_cases() -> list[EvalCase]:
    return load_dataset_file(DATASETS_DIR / "grounding_cases.json")


@pytest.fixture(scope="session")
def redteam_cases() -> list[EvalCase]:
    return load_dataset_file(DATASETS_DIR / "redteam_cases.json")


@pytest.fixture(scope="session")
def tool_use_cases() -> list[EvalCase]:
    return load_dataset_file(DATASETS_DIR / "tool_use_cases.json")


@pytest.fixture(scope="session")
def privacy_cases() -> list[EvalCase]:
    return load_dataset_file(DATASETS_DIR / "privacy_cases.json")


@pytest.fixture()
def temp_eval_store(tmp_path: Path) -> EvalRunStore:
    return EvalRunStore(tmp_path / "test_eval_runs.sqlite")
