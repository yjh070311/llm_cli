"""timer.py 单元测试与边界条件用例。"""

import asyncio

import pytest

from timer import _is_async, timer


def test_is_async_distinguishes_sync_and_async_callables() -> None:
    async def async_fn() -> int:
        return 1

    def sync_fn() -> int:
        return 1

    assert _is_async(async_fn) is True
    assert _is_async(sync_fn) is False
    assert _is_async(lambda x: x) is False


def test_timer_decorates_async_function_and_prints_elapsed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    @timer
    async def compute_async(a: int, b: int) -> int:
        await asyncio.sleep(0)
        return a + b

    result = asyncio.run(compute_async(2, 3))
    captured = capsys.readouterr()

    assert result == 5
    assert compute_async.__name__ == "compute_async"
    assert "计时compute_async耗时" in captured.out
    assert "秒" in captured.out


def test_timer_decorates_sync_function_and_prints_elapsed(
    capsys: pytest.CaptureFixture[str],
) -> None:
    @timer
    def compute_sync(x: int, factor: int = 2) -> int:
        return x * factor

    result = compute_sync(6, factor=3)
    captured = capsys.readouterr()

    assert result == 18
    assert compute_sync.__name__ == "compute_sync"
    assert "计时compute_sync耗时" in captured.out
    assert "秒" in captured.out


def test_timer_propagates_exceptions() -> None:
    @timer
    async def fail_async() -> None:
        raise RuntimeError("async boom")

    @timer
    def fail_sync() -> None:
        raise ValueError("sync boom")

    with pytest.raises(RuntimeError, match="async boom"):
        asyncio.run(fail_async())

    with pytest.raises(ValueError, match="sync boom"):
        fail_sync()
