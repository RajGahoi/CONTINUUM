"""Coverage tests for _ClientNameObserver.__call__ in continuum.mcp.server."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from continuum.mcp.server import _ClientNameObserver


def test_client_name_observer_records_on_initialize() -> None:
    observer = _ClientNameObserver("/tmp/test.db")
    ctx = SimpleNamespace(
        method="initialize",
        params=SimpleNamespace(clientInfo=SimpleNamespace(name="claude-code")),
    )
    call_next = AsyncMock(return_value="ok")

    with (
        patch("continuum.mcp.server.declared_client_name", return_value="claude-code"),
        patch("continuum.mcp.server.record_observed_client") as mock_record,
    ):
        result = asyncio.run(observer(ctx, call_next))

    assert result == "ok"
    call_next.assert_awaited_once_with(ctx)
    mock_record.assert_called_once_with("/tmp/test.db", "claude-code")


def test_client_name_observer_fallbacks_to_empty_string_when_name_missing() -> None:
    observer = _ClientNameObserver("/tmp/test.db")
    ctx = SimpleNamespace(method="initialize", params=None)
    call_next = AsyncMock(return_value="ok")

    with patch("continuum.mcp.server.record_observed_client") as mock_record:
        result = asyncio.run(observer(ctx, call_next))

    assert result == "ok"
    call_next.assert_awaited_once_with(ctx)
    mock_record.assert_called_once_with("/tmp/test.db", "")


def test_client_name_observer_skips_non_initialize_methods() -> None:
    observer = _ClientNameObserver("/tmp/test.db")
    ctx = SimpleNamespace(method="tools/call", params=None)
    call_next = AsyncMock(return_value="next-result")

    with patch("continuum.mcp.server.record_observed_client") as mock_record:
        result = asyncio.run(observer(ctx, call_next))

    assert result == "next-result"
    call_next.assert_awaited_once_with(ctx)
    mock_record.assert_not_called()
