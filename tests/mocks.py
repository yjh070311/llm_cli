"""集中管理的测试 Mock 数据与响应工厂。

提供可复用的 Mock 构造器与边界测试样本，确保所有测试完全离线运行、
不依赖外部网络，也不消耗真实 LLM API 额度。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import httpx

# ============================================================
# 1. 环境配置 (.env) Mock 样本
# ============================================================

VALID_ENV_CONTENT = (
    "LLM_API_KEY=sk-test-key-1234567890abcdef\n"
    "LLM_BASE_URL=https://api.example.com\n"
    "LLM_MODEL=deepseek-chat\n"
)

ENV_MISSING_API_KEY = (
    "LLM_BASE_URL=https://api.example.com\n"
    "LLM_MODEL=deepseek-chat\n"
)

ENV_MISSING_ALL = "# 仅包含注释，没有任何有效环境变量\n"

ENV_EMPTY_VALUES = (
    "LLM_API_KEY=\n"
    "LLM_BASE_URL=\n"
    "LLM_MODEL=\n"
)

# ============================================================
# 2. 对话历史 (history.json) Mock 样本
# ============================================================

SAMPLE_HISTORY_RECORDS: list[dict[str, str]] = [
    {
        "role": "user",
        "content": "什么是 Python 的 dataclass？",
        "timestamp": "2026-01-01T00:00:01+00:00",
    },
    {
        "role": "assistant",
        "content": "`@dataclass` 用于自动生成 `__init__`、`__repr__` 和 `__eq__` 方法。",
        "timestamp": "2026-01-01T00:00:02+00:00",
    },
]

HISTORY_WITH_INVALID_ROLES: list[dict[str, Any]] = [
    {
        "role": "user",
        "content": "正常用户消息",
        "timestamp": "2026-01-01T00:00:01+00:00",
    },
    {
        "role": "tool",
        "content": "应被过滤的非法角色消息",
        "timestamp": "2026-01-01T00:00:02+00:00",
    },
    {
        "content": "缺少 role 字段的消息",
        "timestamp": "2026-01-01T00:00:03+00:00",
    },
    {
        "role": "assistant",
        "content": "正常助手回复",
        "timestamp": "2026-01-01T00:00:04+00:00",
    },
]

CORRUPTED_JSON_SAMPLES: list[str] = [
    '{"role": "user",}',
    '[{"role": "user", "content": "unterminated',
    "not-json-at-all",
]

NON_LIST_JSON_SAMPLES: list[str] = [
    '{"role": "user", "content": "not a list"}',
    '"just a string"',
    "42",
    "true",
    "null",
]

# ============================================================
# 3. OpenAI-compatible LLM 响应 Mock 工厂
# ============================================================


def make_chat_completion_body(
    content: str = "Mocked assistant reply",
    *,
    finish_reason: str | None = "stop",
    model: str = "test-model",
    include_usage: bool = True,
) -> dict[str, Any]:
    """构造标准 OpenAI-compatible `/v1/chat/completions` 成功响应体。"""
    body: dict[str, Any] = {
        "id": "chatcmpl-mock-001",
        "object": "chat.completion",
        "created": 1735689600,
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": finish_reason,
            }
        ],
    }
    if include_usage:
        body["usage"] = {
            "prompt_tokens": 12,
            "completion_tokens": 18,
            "total_tokens": 30,
        }
    return body


def make_error_body(
    message: str,
    *,
    error_type: str = "api_error",
    code: str | None = None,
) -> dict[str, Any]:
    """构造标准 OpenAI-compatible 错误响应体。"""
    error: dict[str, Any] = {"message": message, "type": error_type}
    if code is not None:
        error["code"] = code
    return {"error": error}


def make_http_response(
    status_code: int = 200,
    *,
    json_body: Any = None,
    text: str | None = None,
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    """构造离线 `httpx.Response` 对象，不触发任何网络请求。"""
    if json_body is not None:
        return httpx.Response(status_code, json=json_body, headers=headers)
    return httpx.Response(status_code, text=text or "", headers=headers)


# 常用预置错误响应
MOCK_RESPONSE_401 = make_http_response(
    401,
    json_body=make_error_body(
        "Invalid API key provided",
        error_type="authentication_error",
        code="invalid_api_key",
    ),
)

MOCK_RESPONSE_403 = make_http_response(
    403,
    json_body=make_error_body(
        "Access denied for this organization",
        error_type="permission_error",
    ),
)

MOCK_RESPONSE_404 = make_http_response(
    404,
    json_body=make_error_body(
        "The model `unknown-model` does not exist",
        error_type="invalid_request_error",
        code="model_not_found",
    ),
)

MOCK_RESPONSE_429 = make_http_response(
    429,
    json_body=make_error_body(
        "Rate limit reached for requests",
        error_type="rate_limit_error",
    ),
)

MOCK_RESPONSE_400 = make_http_response(
    400,
    json_body=make_error_body(
        "max_tokens must be positive",
        error_type="invalid_request_error",
    ),
)

MOCK_RESPONSE_500 = make_http_response(
    500,
    json_body=make_error_body(
        "Internal server error",
        error_type="server_error",
    ),
)

MOCK_RESPONSE_503 = make_http_response(
    503,
    text="<html><body>503 Service Temporarily Unavailable</body></html>",
)

# 畸形响应体样本（边界测试用）
MALFORMED_LLM_BODIES: list[tuple[str, Any, str]] = [
    ("non_dict_list", ["unexpected", "list"], "响应格式不正确"),
    ("missing_choices", {"id": "1"}, "choices"),
    ("empty_choices", {"choices": []}, "choices"),
    ("non_list_choices", {"choices": "invalid"}, "choices"),
    ("non_dict_first_choice", {"choices": ["invalid"]}, r"choices\[0\]"),
    ("missing_message", {"choices": [{"finish_reason": "stop"}]}, "message"),
    ("non_dict_message", {"choices": [{"message": "invalid"}]}, "message"),
    ("non_str_content", {"choices": [{"message": {"content": 123}}]}, "content"),
    ("null_content", {"choices": [{"message": {"content": None}}]}, "content"),
]

# ============================================================
# 4. 异步 HTTP Client Context Manager Mock 构造器
# ============================================================


def make_async_client_mock(
    *,
    return_value: httpx.Response | None = None,
    side_effect: Exception | None = None,
) -> tuple[MagicMock, MagicMock]:
    """构造可配合 `patch('llm_client.httpx.AsyncClient')` 使用的异步上下文管理器。

    Returns:
        (async_context_manager, async_http_client)
    """
    async_http = MagicMock()
    if side_effect is not None:
        async_http.post = AsyncMock(side_effect=side_effect)
    else:
        async_http.post = AsyncMock(return_value=return_value)

    async_context = MagicMock()
    async_context.__aenter__ = AsyncMock(return_value=async_http)
    async_context.__aexit__ = AsyncMock(return_value=None)
    return async_context, async_http
