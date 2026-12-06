"""exceptions.py 单元测试与边界条件用例。"""

import pytest

import exceptions
from exceptions import (
    APIError,
    AuthenticationError,
    ContentFilterError,
    HTTPStatusError,
    JSONParseError,
    LLMError,
    ModelError,
    NetworkError,
    RateLimitError,
    TimeoutError,
    should_retry,
)


@pytest.mark.parametrize(
    ("exc_cls", "expected_base"),
    [
        (NetworkError, APIError),
        (TimeoutError, APIError),
        (HTTPStatusError, APIError),
        (JSONParseError, APIError),
        (LLMError, APIError),
        (AuthenticationError, LLMError),
        (RateLimitError, LLMError),
        (ModelError, LLMError),
        (ContentFilterError, LLMError),
    ],
)
def test_exception_hierarchy(exc_cls: type[Exception], expected_base: type[Exception]) -> None:
    assert issubclass(exc_cls, expected_base)
    assert issubclass(exc_cls, APIError)


def test_http_status_error_str_without_response_body() -> None:
    err = HTTPStatusError("Bad Request", status_code=400)

    assert err.status_code == 400
    assert err.response_body == ""
    assert str(err) == "HTTP 400: Bad Request"
    assert "响应内容" not in str(err)


def test_http_status_error_str_truncates_long_body_to_200_chars() -> None:
    long_body = "x" * 350
    err = HTTPStatusError("Server Error", status_code=502, response_body=long_body)

    rendered = str(err)
    lines = rendered.splitlines()

    assert lines[0] == "HTTP 502: Server Error"
    assert lines[1] == f"响应内容: {'x' * 200}"
    assert len(lines[1].removeprefix("响应内容: ")) == 200


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (NetworkError("temporary network issue"), True),
        (RateLimitError("rate limited"), True),
        (HTTPStatusError("internal error", 500), True),
        (HTTPStatusError("bad gateway", 502), True),
        (HTTPStatusError("service unavailable", 503), True),
        (HTTPStatusError("client closed", 499), False),
        (HTTPStatusError("bad request", 400), False),
        (HTTPStatusError("too many requests raw", 429), False),
        (AuthenticationError("invalid key"), False),
        (ModelError("missing model"), False),
        (ContentFilterError("blocked"), False),
        (TimeoutError("read timeout"), False),
        (JSONParseError("invalid json"), False),
        (LLMError("generic llm error"), False),
        (APIError("generic api error"), False),
        (ValueError("unknown"), False),
        (KeyboardInterrupt(), False),
    ],
)
def test_should_retry(error: BaseException, expected: bool) -> None:
    assert should_retry(error) is expected


def test_module_all_exports_are_defined() -> None:
    for symbol in exceptions.__all__:
        assert hasattr(exceptions, symbol)
