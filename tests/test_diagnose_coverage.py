"""Targeted coverage tests for continuum.agents.diagnose._scan_mcp_host (issue #2272)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from continuum.agents.diagnose import _scan_mcp_host


def test_scan_mcp_host_records_config_error_on_malformed_container(tmp_path: Path) -> None:
    root = tmp_path / "proj"
    home = tmp_path / "home"
    root.mkdir()
    home.mkdir()
    (root / ".mcp.json").write_text('{"mcpServers": ["not-an-object"]}', encoding="utf-8")

    policy = SimpleNamespace(allowed=frozenset())
    report = _scan_mcp_host("claude-code", root=root, home=home, policy=policy)  # type: ignore[arg-type]
    assert any("is not a claude-code config" in detail for detail in report.details)
