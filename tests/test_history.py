"""history.py 单元测试与边界条件用例。"""

import json
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from history import (
    HistoryError,
    clear_history,
    load_messages,
    save_message,
    save_message_with_limit,
)
from mocks import CORRUPTED_JSON_SAMPLES, NON_LIST_JSON_SAMPLES


def test_save_and_load_messages(tmp_path: Path) -> None:
    filepath = tmp_path / "history.json"

    save_message(filepath, "user", "问题一")
    save_message(filepath, "assistant", "回答一")

    messages = load_messages(filepath)
    assert [message["content"] for message in messages] == ["问题一", "回答一"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    for message in messages:
        parsed_ts = datetime.fromisoformat(message["timestamp"])
        assert parsed_ts.tzinfo is not None


def test_load_missing_empty_and_whitespace_file_returns_empty_list(
    tmp_path: Path,
) -> None:
    filepath = tmp_path / "history.json"

    assert load_messages(filepath) == []
    filepath.write_text("", encoding="utf-8")
    assert load_messages(filepath) == []
    filepath.write_text("   \n\t  ", encoding="utf-8")
    assert load_messages(filepath) == []


def test_save_message_appends_to_whitespace_only_file(tmp_path: Path) -> None:
    filepath = tmp_path / "history.json"
    filepath.write_text("   \n  ", encoding="utf-8")

    save_message(filepath, "user", "空白文件后追加")

    messages = load_messages(filepath)
    assert len(messages) == 1
    assert messages[0]["content"] == "空白文件后追加"


def test_save_message_with_limit_keeps_latest_entries(tmp_path: Path) -> None:
    filepath = tmp_path / "history.json"

    for index in range(4):
        save_message_with_limit(filepath, "user", f"消息{index}", max_entries=2)

    messages = load_messages(filepath)
    assert [message["content"] for message in messages] == ["消息2", "消息3"]


def test_save_message_with_limit_boundary_one_and_exact(tmp_path: Path) -> None:
    filepath = tmp_path / "limit_one.json"

    save_message_with_limit(filepath, "user", "第一条", max_entries=1)
    save_message_with_limit(filepath, "assistant", "第二条", max_entries=1)
    assert [m["content"] for m in load_messages(filepath)] == ["第二条"]

    exact_file = tmp_path / "exact.json"
    save_message_with_limit(exact_file, "user", "A", max_entries=2)
    save_message_with_limit(exact_file, "assistant", "B", max_entries=2)
    assert [m["content"] for m in load_messages(exact_file)] == ["A", "B"]


@pytest.mark.parametrize("bad_limit", [0, -1, -100])
def test_save_message_with_limit_rejects_non_positive_limit(
    tmp_path: Path, bad_limit: int
) -> None:
    with pytest.raises(ValueError, match="大于 0"):
        save_message_with_limit(tmp_path / "history.json", "user", "test", bad_limit)


def test_clear_history_resets_existing_and_creates_missing_parent(
    tmp_path: Path,
) -> None:
    filepath = tmp_path / "nested" / "dir" / "history.json"
    clear_history(filepath)
    assert filepath.exists()
    assert filepath.read_text(encoding="utf-8") == "[]"

    save_message(filepath, "user", "待清空")
    clear_history(filepath)

    assert filepath.exists()
    assert filepath.read_text(encoding="utf-8") == "[]"
    assert load_messages(filepath) == []


@pytest.mark.parametrize("broken_content", CORRUPTED_JSON_SAMPLES)
def test_corrupted_json_raises_history_error_on_load_and_save(
    tmp_path: Path, broken_content: str
) -> None:
    filepath = tmp_path / "broken.json"
    filepath.write_text(broken_content, encoding="utf-8")

    with pytest.raises(HistoryError, match="JSON 解析失败") as load_exc:
        load_messages(filepath)
    assert isinstance(load_exc.value.__cause__, json.JSONDecodeError)

    with pytest.raises(HistoryError, match="JSON 解析失败") as save_exc:
        save_message(filepath, "user", "新消息")
    assert isinstance(save_exc.value.__cause__, json.JSONDecodeError)


@pytest.mark.parametrize("non_list_json", NON_LIST_JSON_SAMPLES)
def test_non_list_json_raises_history_error_on_load_and_save(
    tmp_path: Path, non_list_json: str
) -> None:
    filepath = tmp_path / "non_list.json"
    filepath.write_text(non_list_json, encoding="utf-8")

    with pytest.raises(HistoryError, match="期望 JSON 数组"):
        load_messages(filepath)

    with pytest.raises(HistoryError, match="期望 JSON 数组"):
        save_message(filepath, "user", "新消息")


def test_save_message_creates_parent_dir_and_preserves_unicode(
    tmp_path: Path,
) -> None:
    filepath = tmp_path / "a" / "b" / "c" / "history.json"
    content = "中文内容 🚀 空行测试\n第二行"

    save_message(filepath, "user", content)

    raw_text = filepath.read_text(encoding="utf-8")
    assert "中文内容" in raw_text  # ensure_ascii=False，非 \u4e2d\u6587 转义
    assert load_messages(filepath)[0]["content"] == content


def test_save_and_load_empty_content_string(tmp_path: Path) -> None:
    filepath = tmp_path / "history.json"

    save_message(filepath, "user", "")
    messages = load_messages(filepath)

    assert len(messages) == 1
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == ""


def test_os_errors_are_wrapped_in_history_error(tmp_path: Path) -> None:
    filepath = tmp_path / "io_fail.json"
    filepath.write_text("[]", encoding="utf-8")

    with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
        with pytest.raises(HistoryError, match="无法读取历史文件"):
            load_messages(filepath)

    with patch.object(Path, "write_text", side_effect=OSError("disk full")):
        with pytest.raises(HistoryError, match="无法写入历史文件"):
            save_message(filepath, "user", "hello")

    with patch.object(Path, "write_text", side_effect=OSError("disk full")):
        with pytest.raises(HistoryError, match="无法写入历史文件"):
            save_message_with_limit(filepath, "user", "hello", max_entries=10)

    with patch.object(Path, "write_text", side_effect=OSError("read-only")):
        with pytest.raises(HistoryError, match="无法清空历史文件"):
            clear_history(filepath)
