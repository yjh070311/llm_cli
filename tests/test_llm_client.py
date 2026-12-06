"""llm_client.py 单元测试与边界条件用例。"""

import asyncio
from typing import Any
from unittest.mock import patch

import httpx
import pytest

from config import AppConfig
from exceptions import (
    AuthenticationError,
    ContentFilterError,
    HTTPStatusError,
    JSONParseError,
    LLMError,
    ModelError,
    NetworkError,
    RateLimitError,
    TimeoutError,
)
from llm_client import LLMClient
from mocks import (
    MALFORMED_LLM_BODIES,
    MOCK_RESPONSE_400,
    MOCK_RESPONSE_401,
    MOCK_RESPONSE_403,
    MOCK_RESPONSE_404,
    MOCK_RESPONSE_429,
    MOCK_RESPONSE_500,
    MOCK_RESPONSE_503,
    make_async_client_mock,
    make_chat_completion_body,
    make_http_response,
)


def test_client_strips_trailing_slash_from_base_url_and_supports_context_manager() -> None:
    cfg = AppConfig(
        api_key="sk-test-key-123456",
        base_url="https://api.example.com///",
        model="test-model",
    )
    fake_response = make_http_response(200, json_body=make_chat_completion_body("ok"))

    with LLMClient(cfg) as client:
        with patch.object(client._client, "post", return_value=fake_response) as post:
            assert client.chat("hi") == "ok"
        assert post.call_args.kwargs["url"] == "https://api.example.com/v1/chat/completions"


def test_chat_builds_authorized_request_with_system_and_params(
    llm_client: LLMClient,
) -> None:
    fake_response = make_http_response(
        200, json_body=make_chat_completion_body("mocked answer")
    )

    with patch.object(llm_client._client, "post", return_value=fake_response) as post:
        result = llm_client.chat(
            "test prompt",
            system="You are strict.",
            temperature=0.2,
            max_tokens=512,
        )

    assert result == "mocked answer"
    request = post.call_args.kwargs
    assert request["headers"]["Authorization"] == "Bearer sk-test-key-123456"
    assert request["headers"]["Content-Type"] == "application/json"
    assert request["url"] == "https://api.example.com/v1/chat/completions"
    assert request["json"] == {
        "model": "test-model",
        "messages": [
            {"role": "system", "content": "You are strict."},
            {"role": "user", "content": "test prompt"},
        ],
        "temperature": 0.2,
        "max_tokens": 512,
    }


def test_chat_without_system_omits_system_message(llm_client: LLMClient) -> None:
    fake_response = make_http_response(200, json_body=make_chat_completion_body("hi"))

    with patch.object(llm_client._client, "post", return_value=fake_response) as post:
        llm_client.chat("only user")

    assert post.call_args.kwargs["json"]["messages"] == [
        {"role": "user", "content": "only user"}
    ]


@pytest.mark.parametrize(
    ("bad_messages", "match"),
    [
        ("not-a-list", "必须是 list"),
        (None, "必须是 list"),
        ([], "不能为空"),
        (["not-a-dict"], "必须是 dict"),
        ([{"content": "missing role"}], "缺少 'role'"),
        ([{"role": "user"}], "缺少 'content'"),
        ([{"role": "tool", "content": "invalid role"}], "不合法"),
        ([{"role": "", "content": "empty role"}], "不合法"),
        ([{"role": "user", "content": 123}], "必须是 str"),
        ([{"role": "user", "content": None}], "必须是 str"),
    ],
)
def test_validate_messages_rejects_invalid_inputs(
    llm_client: LLMClient, bad_messages: Any, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        llm_client.chat_with_history(bad_messages)


def test_validate_messages_accepts_empty_string_content(llm_client: LLMClient) -> None:
    fake_response = make_http_response(200, json_body=make_chat_completion_body("ok"))

    with patch.object(llm_client._client, "post", return_value=fake_response):
        assert llm_client.chat_with_history([{"role": "user", "content": ""}]) == "ok"


@pytest.mark.parametrize(
    ("response", "expected_exc", "match"),
    [
        (MOCK_RESPONSE_401, AuthenticationError, "认证失败"),
        (MOCK_RESPONSE_403, AuthenticationError, "访问被拒绝"),
        (MOCK_RESPONSE_404, ModelError, "端点或模型不存在"),
        (MOCK_RESPONSE_429, RateLimitError, "速率限制"),
        (MOCK_RESPONSE_400, HTTPStatusError, "请求参数错误"),
        (MOCK_RESPONSE_500, HTTPStatusError, "LLM 服务端错误"),
        (MOCK_RESPONSE_503, HTTPStatusError, "LLM 服务端错误"),
        (make_http_response(302, text="Moved"), HTTPStatusError, "未知 HTTP 错误"),
    ],
)
def test_chat_error_status_mapping(
    llm_client: LLMClient,
    response: httpx.Response,
    expected_exc: type[Exception],
    match: str,
) -> None:
    with patch.object(llm_client._client, "post", return_value=response):
        with pytest.raises(expected_exc, match=match):
            llm_client.chat("test")


def test_401_masks_api_key_in_error_message(llm_client: LLMClient) -> None:
    with patch.object(llm_client._client, "post", return_value=MOCK_RESPONSE_401):
        with pytest.raises(AuthenticationError) as exc_info:
            llm_client.chat("test")

    msg = str(exc_info.value)
    assert "sk-test-****" in msg
    assert "sk-test-key-123456" not in msg


@pytest.mark.parametrize(
    ("response", "expected_detail"),
    [
        (
            make_http_response(400, json_body={"error": {"type": "bad_req", "message": "oops"}}),
            "bad_req: oops",
        ),
        (
            make_http_response(400, json_body={"error": {"message": "only message"}}),
            "only message",
        ),
        (
            make_http_response(400, json_body={"error": "string error"}),
            "string error",
        ),
        (
            make_http_response(400, json_body={"detail": "no error field"}),
            '{"detail":"no error field"}',
        ),
        (
            make_http_response(502, text="E" * 400),
            "E" * 300,
        ),
    ],
)
def test_extract_error_detail_variants(
    llm_client: LLMClient, response: httpx.Response, expected_detail: str
) -> None:
    assert llm_client._extract_error_detail(response) == expected_detail


def test_chat_adds_warning_when_response_is_truncated(llm_client: LLMClient) -> None:
    response = make_http_response(
        200, json_body=make_chat_completion_body("partial answer", finish_reason="length")
    )

    with patch.object(llm_client._client, "post", return_value=response):
        result = llm_client.chat("test")

    assert result.startswith("partial answer")
    assert "截断" in result
    assert "max_tokens" in result


def test_parse_response_defaults_missing_content_to_empty_string(
    llm_client: LLMClient,
) -> None:
    response = make_http_response(
        200,
        json_body={"choices": [{"message": {"role": "assistant"}, "finish_reason": None}]},
    )

    assert llm_client._parse_response(response) == ""


def test_parse_response_rejects_invalid_json(llm_client: LLMClient) -> None:
    response = make_http_response(200, text="not json")

    with pytest.raises(JSONParseError, match="有效 JSON"):
        llm_client._parse_response(response)


@pytest.mark.parametrize(
    ("case_id", "body", "match"),
    MALFORMED_LLM_BODIES,
    ids=[case[0] for case in MALFORMED_LLM_BODIES],
)
def test_parse_response_rejects_malformed_shapes(
    llm_client: LLMClient, case_id: str, body: Any, match: str
) -> None:
    response = make_http_response(200, json_body=body)

    with pytest.raises(LLMError, match=match):
        llm_client._parse_response(response)


def test_parse_response_rejects_content_filter(llm_client: LLMClient) -> None:
    response = make_http_response(
        200,
        json_body=make_chat_completion_body("filtered", finish_reason="content_filter"),
    )

    with pytest.raises(ContentFilterError, match="content_filter"):
        llm_client._parse_response(response)


@pytest.mark.parametrize(
    ("httpx_error", "expected_cls"),
    [
        (httpx.ConnectError("connection refused"), NetworkError),
        (httpx.ConnectTimeout("connect timeout"), TimeoutError),
        (httpx.ReadTimeout("read timeout"), TimeoutError),
        (httpx.RequestError("transport broken"), NetworkError),
    ],
)
def test_sync_chat_translates_network_and_timeout_errors(
    llm_client: LLMClient,
    httpx_error: Exception,
    expected_cls: type[Exception],
) -> None:
    with patch.object(llm_client._client, "post", side_effect=httpx_error):
        with pytest.raises(expected_cls) as exc_info:
            llm_client.chat("test")

    assert exc_info.value.__cause__ is httpx_error


def test_async_chat_and_history_use_async_http_client(
    llm_client: LLMClient, sample_messages: list[dict[str, str]]
) -> None:
    fake_response = make_http_response(
        200, json_body=make_chat_completion_body("async answer")
    )
    async_context, async_http = make_async_client_mock(return_value=fake_response)

    with patch("llm_client.httpx.AsyncClient", return_value=async_context):
        result = asyncio.run(llm_client.async_chat_with_history(sample_messages))

    assert result == "async answer"
    async_http.post.assert_awaited_once()

    async_context2, async_http2 = make_async_client_mock(return_value=fake_response)
    with patch("llm_client.httpx.AsyncClient", return_value=async_context2):
        result2 = asyncio.run(
            llm_client.async_chat("hello async", system="sys prompt", temperature=0.3, max_tokens=256)
        )

    assert result2 == "async answer"
    sent_json = async_http2.post.await_args.kwargs["json"]
    assert sent_json["messages"] == [
        {"role": "system", "content": "sys prompt"},
        {"role": "user", "content": "hello async"},
    ]
    assert sent_json["temperature"] == 0.3
    assert sent_json["max_tokens"] == 256


@pytest.mark.parametrize(
    ("httpx_error", "expected_cls"),
    [
        (httpx.ConnectError("async connect fail"), NetworkError),
        (httpx.ConnectTimeout("async connect timeout"), TimeoutError),
        (httpx.ReadTimeout("async read timeout"), TimeoutError),
        (httpx.RequestError("async request fail"), NetworkError),
    ],
)
def test_async_chat_translates_network_and_timeout_errors(
    llm_client: LLMClient,
    httpx_error: Exception,
    expected_cls: type[Exception],
) -> None:
    async_context, _ = make_async_client_mock(side_effect=httpx_error)

    with patch("llm_client.httpx.AsyncClient", return_value=async_context):
        with pytest.raises(expected_cls) as exc_info:
            asyncio.run(llm_client.async_chat("test"))

    assert exc_info.value.__cause__ is httpx_error
