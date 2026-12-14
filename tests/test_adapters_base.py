"""Contract tests for optional lifecycle defaults on RuntimeAdapter (#2477)."""

from __future__ import annotations

from typing import Any

from continuum.adapters.base import AgentAdapter


class _MinimalAdapter(AgentAdapter):
    """Minimal adapter implementing only the abstract methods."""

    def start_run(self, goal: str, run_id: str | None = None, metadata: dict[str, Any] | None = None) -> str:
        return run_id or "run-1"

    def step(
        self,
        run_id: str,
        step_name: str,
        fn: Any,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        return fn(*args, **kwargs)

    def checkpoint(
        self,
        run_id: str,
        state: dict[str, Any],
        progress_summary: str | None = None,
    ) -> str:
        return "cp-1"

    def recover(
        self,
        run_id: str,
        expected_model: str | None = None,
        replay: bool = True,
    ) -> Any:
        raise NotImplementedError

    def capture_state(self, *args: Any, **kwargs: Any) -> Any:
        return {}

    def restore_state(self, *args: Any, **kwargs: Any) -> Any:
        return None

    def intercept_action(self, *args: Any, **kwargs: Any) -> Any:
        return None

    def resume(self, *args: Any, **kwargs: Any) -> Any:
        return None


def test_adapter_lifecycle_defaults_are_noop() -> None:
    """spawn_subagent, complete_subagent, and compact_context default to None no-ops."""
    adapter = _MinimalAdapter()
    assert adapter.spawn_subagent("parent-1", "sub-1", "summarize") is None
    assert adapter.complete_subagent("parent-1", "sub-1", success=True, result_summary="done") is None
    assert adapter.compact_context("parent-1", retained_events=3, compacted_events=2, summary="compacted") is None
