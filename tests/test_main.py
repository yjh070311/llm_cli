"""main.py CLI 编排层单元测试与边界条件用例。"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from rich.console import Console

import main as cli_main
from config import AppConfig, ConfigError
from exceptions import (
    AuthenticationError,
    HTTPStatusError,
    JSONParseError,
    LLMError,
    ModelError,
    NetworkError,
    RateLimitError,
    TimeoutError,
)
from history import HistoryError, load_messages, save_message
from mocks import HISTORY_WITH_INVALID_ROLES


@pytest.fixture
def isolated_cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Console, Path]:
    """隔离 main.py 的全局 Console（开启录制）与 HISTORY_FILE。"""
    recording_console = Console(record=True, width=240)
    history_file = tmp_path / "data" / "history.json"
    monkeypatch.setattr(cli_main, "console", recording_console)
    monkeypatch.setattr(cli_main, "HISTORY_FILE", history_file)
    return recording_console, history_file


@pytest.mark.parametrize("exit_cmd", ["/exit", "/quit", "/q", " /EXIT ", "/Quit"])
def test_handle_command_exit_aliases_return_false(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
    exit_cmd: str,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()

    assert cli_main.handle_command(exit_cmd, sample_config, client) is False
    assert "再见" in console.export_text()


@pytest.mark.parametrize("help_cmd", ["/help", "/?", " /HELP "])
def test_handle_command_help_renders_all_commands(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
    help_cmd: str,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()

    assert cli_main.handle_command(help_cmd, sample_config, client) is True
    output = console.export_text()
    for expected in ("/exit", "/history", "/clear", "/help", "/retry"):
        assert expected in output


def test_handle_command_unknown_prints_error_and_continues(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()

    assert cli_main.handle_command("/unknown", sample_config, client) is True
    output = console.export_text()
    assert "未知命令" in output
    assert "/unknown" in output


def test_show_history_empty_and_error(isolated_cli: tuple[Console, Path]) -> None:
    console, history_file = isolated_cli

    cli_main.show_history()
    assert "暂无对话历史" in console.export_text()

    history_file.parent.mkdir(parents=True, exist_ok=True)
    history_file.write_text("{broken json", encoding="utf-8")
    cli_main.show_history()
    assert "读取历史失败" in console.export_text()


def test_show_history_truncates_to_last_10_and_80_chars(
    isolated_cli: tuple[Console, Path],
) -> None:
    console, history_file = isolated_cli
    long_content = "长" * 100

    for idx in range(12):
        role = "user" if idx % 2 == 0 else "assistant"
        save_message(history_file, role, f"msg-{idx}")
    save_message(history_file, "system", long_content)

    cli_main.show_history()
    output = console.export_text()

    assert "共13条" in output
    assert "msg-0" not in output  # 超过 10 条的早期记录不展示
    assert "msg-11" in output
    assert f"{'长' * 80}..." in output


def test_clear_chat_success_and_error(isolated_cli: tuple[Console, Path]) -> None:
    console, history_file = isolated_cli
    save_message(history_file, "user", "hello")

    cli_main.clear_chat()
    assert load_messages(history_file) == []
    output = console.export_text()
    assert "清空" in output
    assert "[/bold green" not in output  # 防止 Rich 闭合标签拼写错误泄露原文

    with patch.object(cli_main, "clear_history", side_effect=HistoryError("perm denied")):
        cli_main.clear_chat()
    assert "清空失败" in console.export_text()


def test_history_file_points_to_project_root_data_dir() -> None:
    assert cli_main.PROJECT_ROOT.name != "app"
    assert cli_main.HISTORY_FILE == cli_main.PROJECT_ROOT / "data" / "history.json"


def test_build_messages_from_history_filters_invalid_roles_and_handles_error(
    isolated_cli: tuple[Console, Path],
) -> None:
    console, history_file = isolated_cli
    history_file.parent.mkdir(parents=True, exist_ok=True)
    history_file.write_text(
        json.dumps(HISTORY_WITH_INVALID_ROLES, ensure_ascii=False),
        encoding="utf-8",
    )

    messages = cli_main.build_messages_from_history()

    assert messages[0] == {"role": "system", "content": cli_main.SYSTEM_PROMPT}
    assert messages[1:] == [
        {"role": "user", "content": "正常用户消息"},
        {"role": "assistant", "content": "正常助手回复"},
    ]

    history_file.write_text("{corrupt", encoding="utf-8")
    fallback = cli_main.build_messages_from_history()
    assert fallback == [{"role": "system", "content": cli_main.SYSTEM_PROMPT}]
    assert "读取历史失败" in console.export_text()


@pytest.mark.parametrize("interrupt_exc", [KeyboardInterrupt(), EOFError()])
def test_chat_loop_exits_cleanly_on_interrupt_or_eof(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
    interrupt_exc: BaseException,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()

    with patch.object(console, "input", side_effect=interrupt_exc):
        cli_main.chat_loop(sample_config, client)

    assert "再见" in console.export_text()


def test_chat_loop_normal_turn_skips_empty_and_saves_history(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
) -> None:
    console, history_file = isolated_cli
    client = MagicMock()
    client.chat_with_history.return_value = "这是 **AI** 回复"

    inputs = iter(["   ", "你好", "/exit"])
    with patch.object(console, "input", side_effect=lambda _prompt: next(inputs)):
        cli_main.chat_loop(sample_config, client)

    client.chat_with_history.assert_called_once()
    saved = load_messages(history_file)
    assert [m["role"] for m in saved] == ["user", "assistant"]
    assert [m["content"] for m in saved] == ["你好", "这是 **AI** 回复"]
    assert "AI" in console.export_text()


@pytest.mark.parametrize(
    "retryable_error",
    [
        RateLimitError("429"),
        NetworkError("conn reset"),
        TimeoutError("read timeout"),
    ],
)
def test_chat_loop_retry_flow_succeeds_after_retryable_error(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
    retryable_error: Exception,
) -> None:
    console, history_file = isolated_cli
    client = MagicMock()
    client.chat_with_history.side_effect = [retryable_error, "重试后的回复"]

    inputs = iter(["/retry", "需要重试的问题", "/r", "/retry", "/exit"])
    with patch.object(console, "input", side_effect=lambda _prompt: next(inputs)):
        cli_main.chat_loop(sample_config, client)

    assert client.chat_with_history.call_count == 2
    retry_call = client.chat_with_history.call_args_list[1]
    assert retry_call.kwargs == {"temperature": 0.2}

    output = console.export_text()
    assert output.count("没有可重试的请求") == 2  # 首次无失败记录 + 重试成功后清空
    saved = load_messages(history_file)
    assert saved[-1]["role"] == "assistant"
    assert saved[-1]["content"] == "重试后的回复"


@pytest.mark.parametrize(
    "fatal_error",
    [AuthenticationError("invalid key"), ModelError("missing model")],
)
def test_chat_loop_breaks_on_fatal_errors(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
    fatal_error: Exception,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()
    client.chat_with_history.side_effect = fatal_error

    # 只提供一个输入，若没有 break 将抛出 StopIteration
    inputs = iter(["触发致命错误"])
    with patch.object(console, "input", side_effect=lambda _prompt: next(inputs)):
        cli_main.chat_loop(sample_config, client)

    client.chat_with_history.assert_called_once()


def test_chat_loop_llm_error_continues_without_enabling_retry(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()
    client.chat_with_history.side_effect = LLMError("bad shape")

    inputs = iter(["普通问题", "/retry", "/exit"])
    with patch.object(console, "input", side_effect=lambda _prompt: next(inputs)):
        cli_main.chat_loop(sample_config, client)

    output = console.export_text()
    assert "LLM 错误" in output
    assert "没有可重试的请求" in output


def test_chat_loop_handles_http_status_and_json_parse_errors_without_crashing(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()
    client.chat_with_history.side_effect = [
        HTTPStatusError("server down", status_code=503),
        "5xx 重试成功",
        HTTPStatusError("bad request", status_code=400),
        JSONParseError("not json"),
    ]

    inputs = iter(["触发503", "/retry", "触发400", "/retry", "触发JSON错误", "/exit"])
    with patch.object(console, "input", side_effect=lambda _prompt: next(inputs)):
        cli_main.chat_loop(sample_config, client)

    output = console.export_text()
    assert "HTTP 错误" in output
    assert "5xx 重试成功" in output
    assert "没有可重试的请求" in output  # 400 不可重试
    assert "API 错误" in output


def test_chat_loop_continues_even_if_history_save_fails(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
) -> None:
    console, _ = isolated_cli
    client = MagicMock()
    client.chat_with_history.return_value = "正常回答"

    inputs = iter(["你好", "/exit"])
    with patch.object(
        cli_main, "save_message_with_limit", side_effect=HistoryError("disk full")
    ):
        with patch.object(console, "input", side_effect=lambda _prompt: next(inputs)):
            cli_main.chat_loop(sample_config, client)

    output = console.export_text()
    assert "历史保存失败" in output
    assert "正常回答" in output


def test_main_handles_config_error_gracefully(
    isolated_cli: tuple[Console, Path],
) -> None:
    console, _ = isolated_cli

    with patch.object(cli_main, "get_config", side_effect=ConfigError("missing .env")):
        with patch.object(cli_main, "LLMClient") as client_cls:
            cli_main.main()

    client_cls.assert_not_called()
    assert "配置加载失败" in console.export_text()


def test_main_always_closes_client_even_on_exception(
    isolated_cli: tuple[Console, Path],
    sample_config: AppConfig,
) -> None:
    mock_client = MagicMock()

    with patch.object(cli_main, "get_config", return_value=sample_config):
        with patch.object(cli_main, "LLMClient", return_value=mock_client):
            with patch.object(cli_main, "chat_loop", side_effect=RuntimeError("boom")):
                with pytest.raises(RuntimeError, match="boom"):
                    cli_main.main()

    mock_client.close.assert_called_once()
