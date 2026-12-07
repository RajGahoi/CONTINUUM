"""Targeted coverage tests for continuum.cli.main._mcp_timeout (issue #2377)."""

from __future__ import annotations

import argparse

import pytest

from continuum.cli.main import _mcp_timeout


def test_mcp_timeout_accepts_positive_finite_values() -> None:
    assert _mcp_timeout("2.5") == 2.5
    assert _mcp_timeout("1") == 1.0


@pytest.mark.parametrize("raw", ["abc", "", "0", "-1.5", "nan", "inf", "-inf"])
def test_mcp_timeout_rejects_invalid_and_non_positive_values(raw: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="is not a usable timeout"):
        _mcp_timeout(raw)
