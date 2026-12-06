"""Shared pytest fixtures for the app's flat-module imports."""

import json
import sys
from pathlib import Path
from typing import Iterator

import pytest

TESTS_DIR = Path(__file__).resolve().parent
APP_DIR = TESTS_DIR.parent / "app"
for directory in (APP_DIR, TESTS_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from config import AppConfig
from llm_client import LLMClient
from mocks import SAMPLE_HISTORY_RECORDS


@pytest.fixture
def sample_config() -> AppConfig:
    return AppConfig(
        api_key="sk-test-key-123456",
        base_url="https://api.example.com",
        model="test-model",
    )


@pytest.fixture
def sample_messages() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "Test prompt"},
    ]


@pytest.fixture
def llm_client(sample_config: AppConfig) -> Iterator[LLMClient]:
    instance = LLMClient(sample_config)
    yield instance
    instance.close()


@pytest.fixture
def sample_history_file(tmp_path: Path) -> Path:
    filepath = tmp_path / "data" / "history.json"
    filepath.parent.mkdir(parents=True, exist_ok=True)
    filepath.write_text(
        json.dumps(SAMPLE_HISTORY_RECORDS, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return filepath
