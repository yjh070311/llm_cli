"""config.py 单元测试与边界条件用例。"""

from pathlib import Path

import pytest

import config
from config import AppConfig, ConfigError, _find_env_file, get_config
from mocks import (
    ENV_EMPTY_VALUES,
    ENV_MISSING_ALL,
    ENV_MISSING_API_KEY,
    VALID_ENV_CONTENT,
)


def _clear_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)


def _isolate_project_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Path:
    """将 config.__file__ 重定向到临时目录，隔离真实项目根目录下的 .env。"""
    project_root = tmp_path / "isolated_project"
    fake_app_dir = project_root / "app"
    fake_app_dir.mkdir(parents=True, exist_ok=True)
    fake_config_file = fake_app_dir / "config.py"
    fake_config_file.touch()
    monkeypatch.setattr(config, "__file__", str(fake_config_file))
    return project_root


def test_get_config_reads_env_file_from_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_config_env(monkeypatch)
    _isolate_project_root(monkeypatch, tmp_path)
    (tmp_path / ".env").write_text(VALID_ENV_CONTENT, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = get_config()

    assert result == AppConfig(
        api_key="sk-test-key-1234567890abcdef",
        base_url="https://api.example.com",
        model="deepseek-chat",
    )


def test_find_env_file_falls_back_to_project_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_config_env(monkeypatch)
    project_root = _isolate_project_root(monkeypatch, tmp_path)
    root_env = project_root / ".env"
    root_env.write_text(VALID_ENV_CONTENT, encoding="utf-8")

    empty_cwd = tmp_path / "other_cwd"
    empty_cwd.mkdir()
    monkeypatch.chdir(empty_cwd)

    assert _find_env_file() == root_env
    cfg = get_config()
    assert cfg.model == "deepseek-chat"


def test_find_env_file_prefers_cwd_over_project_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_config_env(monkeypatch)
    project_root = _isolate_project_root(monkeypatch, tmp_path)
    (project_root / ".env").write_text(
        "LLM_API_KEY=sk-root\nLLM_BASE_URL=https://root.example\nLLM_MODEL=root-model\n",
        encoding="utf-8",
    )

    cwd_dir = tmp_path / "cwd_dir"
    cwd_dir.mkdir()
    cwd_env = cwd_dir / ".env"
    cwd_env.write_text(
        "LLM_API_KEY=sk-cwd\nLLM_BASE_URL=https://cwd.example\nLLM_MODEL=cwd-model\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(cwd_dir)

    assert _find_env_file() == cwd_env
    assert get_config().model == "cwd-model"


def test_existing_env_vars_take_precedence_over_dotenv(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_config_env(monkeypatch)
    _isolate_project_root(monkeypatch, tmp_path)
    (tmp_path / ".env").write_text(VALID_ENV_CONTENT, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_MODEL", "env-override-model")

    cfg = get_config()

    assert cfg.model == "env-override-model"
    assert cfg.api_key == "sk-test-key-1234567890abcdef"


def test_get_config_reports_missing_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_config_env(monkeypatch)
    _isolate_project_root(monkeypatch, tmp_path)
    (tmp_path / ".env").write_text(ENV_MISSING_API_KEY, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ConfigError, match="LLM_API_KEY"):
        get_config()


@pytest.mark.parametrize(
    ("env_content", "expected_missing"),
    [
        (ENV_MISSING_ALL, ["LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"]),
        (ENV_EMPTY_VALUES, ["LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL"]),
        (
            "LLM_API_KEY=sk-only\n",
            ["LLM_BASE_URL", "LLM_MODEL"],
        ),
    ],
)
def test_get_config_reports_all_missing_or_empty_vars(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    env_content: str,
    expected_missing: list[str],
) -> None:
    _clear_config_env(monkeypatch)
    _isolate_project_root(monkeypatch, tmp_path)
    (tmp_path / ".env").write_text(env_content, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    with pytest.raises(ConfigError) as exc_info:
        get_config()

    message = str(exc_info.value)
    for var_name in expected_missing:
        assert var_name in message


def test_get_config_reports_missing_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _clear_config_env(monkeypatch)
    _isolate_project_root(monkeypatch, tmp_path)
    empty_cwd = tmp_path / "empty_cwd"
    empty_cwd.mkdir()
    monkeypatch.chdir(empty_cwd)

    assert _find_env_file() is None
    with pytest.raises(ConfigError, match=r"\.env"):
        get_config()


@pytest.mark.parametrize(
    ("api_key", "expected_masked"),
    [
        ("sk-1234567890abcdef", "sk-12345****cdef"),
        ("1234567890123", "12345678****0123"),  # 边界：长度 13（> 12）
        ("123456789012", "****"),  # 边界：长度恰好 12（不泄露原文）
        ("short", "****"),
        ("", "****"),
    ],
)
def test_app_config_repr_masks_api_key(
    api_key: str, expected_masked: str
) -> None:
    cfg = AppConfig(
        api_key=api_key,
        base_url="https://api.example.com",
        model="test-model",
    )

    rendered = repr(cfg)

    assert f"api_key={expected_masked!r}" in rendered
    if len(api_key) > 0:
        assert api_key not in rendered
    assert "base_url='https://api.example.com'" in rendered
    assert "model='test-model'" in rendered
