"""api_client.py 单元测试与边界条件用例。"""

from unittest.mock import patch

import httpx
import pytest

from api_client import APIClient, APIResponse
from exceptions import HTTPStatusError, NetworkError, TimeoutError
from mocks import make_http_response


def test_api_response_json_method() -> None:
    resp = APIResponse(
        status_code=200,
        headers={"content-type": "application/json"},
        json_data={"ok": True},
        raw_text='{"ok": true}',
    )

    assert resp.json() == {"ok": True}
    assert resp.status_code == 200
    assert resp.raw_text == '{"ok": true}'


def test_api_client_context_manager_closes_underlying_client() -> None:
    client = APIClient(connect_timeout=5.0, read_timeout=15.0)
    assert client._timeout.connect == 5.0
    assert client._timeout.read == 15.0

    with patch.object(client._client, "close", wraps=client._client.close) as close_spy:
        with client as entered:
            assert entered is client
            assert close_spy.call_count == 0
        close_spy.assert_called_once()


def test_api_client_get_returns_parsed_json_response() -> None:
    fake_resp = make_http_response(
        200,
        json_body={"items": [1, 2, 3]},
        headers={"x-request-id": "req-1"},
    )

    with APIClient() as client:
        with patch.object(client._client, "request", return_value=fake_resp) as req:
            result = client.get("https://api.example.com/items", headers={"Accept": "application/json"})

    assert result.status_code == 200
    assert result.json() == {"items": [1, 2, 3]}
    assert result.headers["x-request-id"] == "req-1"
    req.assert_called_once_with(
        "GET",
        "https://api.example.com/items",
        headers={"Accept": "application/json"},
    )


def test_api_client_post_put_delete_forward_arguments() -> None:
    ok_resp = make_http_response(201, json_body={"created": True})
    put_resp = make_http_response(200, json_body={"updated": True})
    del_resp = make_http_response(204, text="")

    with APIClient() as client:
        with patch.object(client._client, "request", return_value=ok_resp) as req:
            res_post = client.post("https://api.example.com/items", json={"a": 1})
            req.assert_called_once_with(
                "POST", "https://api.example.com/items", json={"a": 1}, data=None
            )
            assert res_post.status_code == 201

        with patch.object(client._client, "request", return_value=put_resp) as req:
            res_put = client.put("https://api.example.com/items/1", json={"a": 2})
            req.assert_called_once_with(
                "PUT", "https://api.example.com/items/1", json={"a": 2}
            )
            assert res_put.json() == {"updated": True}

        with patch.object(client._client, "request", return_value=del_resp) as req:
            res_del = client.delete("https://api.example.com/items/1")
            req.assert_called_once_with("DELETE", "https://api.example.com/items/1")
            assert res_del.status_code == 204
            assert res_del.json_data is None
            assert res_del.raw_text == ""


def test_api_client_non_json_success_sets_json_data_none() -> None:
    plain_resp = make_http_response(200, text="plain text ok")

    with APIClient() as client:
        with patch.object(client._client, "request", return_value=plain_resp):
            result = client.get("https://api.example.com/health")

    assert result.status_code == 200
    assert result.json_data is None
    assert result.json() is None
    assert result.raw_text == "plain text ok"


@pytest.mark.parametrize("status_code", [400, 404, 429, 500, 503])
def test_api_client_error_status_raises_http_status_error(status_code: int) -> None:
    err_resp = make_http_response(status_code, text=f"error {status_code}")

    with APIClient() as client:
        with patch.object(client._client, "request", return_value=err_resp):
            with pytest.raises(HTTPStatusError) as exc_info:
                client.get("https://api.example.com/fail")

    assert exc_info.value.status_code == status_code
    assert exc_info.value.response_body == f"error {status_code}"


@pytest.mark.parametrize(
    ("httpx_error", "expected_cls", "match"),
    [
        (httpx.ConnectError("dns failed"), NetworkError, "无法连接到服务器"),
        (httpx.ReadTimeout("read timed out"), TimeoutError, "读取响应超时"),
        (httpx.ConnectTimeout("connect timed out"), TimeoutError, "连接超时"),
        (httpx.RequestError("generic transport error"), NetworkError, "网络请求失败"),
    ],
)
def test_api_client_translates_httpx_exceptions(
    httpx_error: Exception,
    expected_cls: type[Exception],
    match: str,
) -> None:
    with APIClient() as client:
        with patch.object(client._client, "request", side_effect=httpx_error):
            with pytest.raises(expected_cls, match=match) as exc_info:
                client.get("https://api.example.com/test")

    assert exc_info.value.__cause__ is httpx_error
