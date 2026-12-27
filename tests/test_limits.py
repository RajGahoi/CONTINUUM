"""Unit tests covering run_with_limits wrapper, timeouts, and thread detachment (issue #2160)."""

from __future__ import annotations

import concurrent.futures
import time
from typing import Any

import pytest

from continuum.recovery.limits import RecoveryTimeoutError, run_with_limits


def test_recovery_timeout_error_is_timeout_error_subclass() -> None:
    assert issubclass(RecoveryTimeoutError, TimeoutError)


def test_run_with_limits_no_timeout_calls_directly(monkeypatch: pytest.MonkeyPatch) -> None:
    def _no_executor(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("ThreadPoolExecutor must not be constructed when timeout is None")

    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", _no_executor)
    assert run_with_limits(lambda x, y=1: x + y, 40, y=2) == 42
    assert run_with_limits(lambda x: x * 3, 7, timeout=None) == 21


@pytest.mark.parametrize("bad_timeout", [0, 0.0, -0.5, -10])
def test_run_with_limits_zero_or_negative_timeout_raises_value_error(bad_timeout: float) -> None:
    with pytest.raises(ValueError, match="positive"):
        run_with_limits(lambda: "ok", timeout=bad_timeout)


def test_run_with_limits_success_within_timeout() -> None:
    assert run_with_limits(lambda a, b: a + b, 10, 5, timeout=2.0) == 15


def test_run_with_limits_exception_propagates() -> None:
    def _boom() -> None:
        raise RuntimeError("probe crashed")

    with pytest.raises(RuntimeError, match="probe crashed"):
        run_with_limits(_boom, timeout=2.0)


def test_run_with_limits_timeout_raises_and_detaches_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    shutdown_calls: list[tuple[bool, bool]] = []
    real_cls = concurrent.futures.ThreadPoolExecutor

    class _SpyExecutor(real_cls):
        def shutdown(self, wait: bool = True, *, cancel_futures: bool = False) -> None:
            shutdown_calls.append((wait, cancel_futures))
            super().shutdown(wait=wait, cancel_futures=cancel_futures)

    monkeypatch.setattr(concurrent.futures, "ThreadPoolExecutor", _SpyExecutor)

    def _slow() -> str:
        time.sleep(2.5)
        return "late"

    start = time.monotonic()
    with pytest.raises(RecoveryTimeoutError, match="timed out"):
        run_with_limits(_slow, timeout=0.05)
    assert time.monotonic() - start < 1.0
    assert shutdown_calls == [(False, True)]
