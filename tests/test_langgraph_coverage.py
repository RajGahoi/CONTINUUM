"""Targeted coverage tests for continuum.adapters.langgraph.LangGraphAgentAdapter.checkpoint_node (issue #2271)."""

from __future__ import annotations

from pathlib import Path

import pytest

import continuum.adapters.langgraph as lg
from continuum.adapters.langgraph import LangGraphAgentAdapter
from continuum.events import EventType
from continuum.models import Origin, Run
from continuum.storage import SQLiteStorage
from continuum.storage.base import RunNotFound


def test_checkpoint_node_without_run_id_is_noop(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(lg, "langgraph_available", True)
    db = str(tmp_path / "lg_noop.db")
    with SQLiteStorage(db) as store:
        adapter = LangGraphAgentAdapter(store)
        assert adapter.checkpoint_node({"goal": "ignored"}) == {}


def test_checkpoint_node_handles_run_not_found_and_empty_events_fallback(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(lg, "langgraph_available", True)
    db = str(tmp_path / "lg_fallback.db")
    with SQLiteStorage(db) as store:
        store.create_run_started(Run(run_id="run_lg_1", goal="Fallback goal"))
        adapter = LangGraphAgentAdapter(store)

        def raise_run_not_found(run_id: str) -> list[object]:
            raise RunNotFound(run_id)

        extracted_calls: list[dict[str, object]] = []
        orig_extract = adapter._extract_semantic_state

        def spy_extract(state: dict[str, object]):
            extracted_calls.append(dict(state))
            return orig_extract(state)

        with monkeypatch.context() as m:
            m.setattr(adapter.storage, "read_events", raise_run_not_found)
            m.setattr(adapter, "_extract_semantic_state", spy_extract)
            result = adapter.checkpoint_node(
                {
                    "continuum_run_id": "run_lg_1",
                    "goal": "Extracted goal",
                }
            )

        assert result == {}
        assert len(extracted_calls) == 1
        assert extracted_calls[0]["goal"] == "Extracted goal"
        restored = adapter.manager.restore("run_lg_1")
        assert restored.checkpoint is not None


def test_checkpoint_node_uses_projected_state_when_events_exist(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(lg, "langgraph_available", True)
    db = str(tmp_path / "lg_proj.db")
    with SQLiteStorage(db) as store:
        store.create_run_started(Run(run_id="run_lg_2", goal="Projected goal"))
        adapter = LangGraphAgentAdapter(store)

        result = adapter.checkpoint_node(
            {
                "continuum_run_id": "run_lg_2",
                "goal": "Ignored dict goal",
            }
        )

        assert result == {}
        restored = adapter.manager.restore("run_lg_2")
        assert restored.state.goal.description == "Projected goal"


def test_start_run_existing_live_run_started_is_idempotent(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(lg, "langgraph_available", True)
    db = str(tmp_path / "lg_start_idempotent.db")
    with SQLiteStorage(db) as store:
        adapter = LangGraphAgentAdapter(store)
        created = adapter.start_run("Initial goal", run_id="run_lg_start_1")
        again = adapter.start_run("Ignored goal", run_id="run_lg_start_1")

        assert again.run_id == created.run_id
        events = store.read_events("run_lg_start_1")
        assert len(events) == 1
        assert events[0].type is EventType.RUN_STARTED


def test_start_run_refuses_non_run_started_first_event(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(lg, "langgraph_available", True)
    db = str(tmp_path / "lg_start_refuse.db")
    with SQLiteStorage(db) as store:
        store.create_run(Run(run_id="run_lg_bad_1", goal="Bad log"))
        store.append_event(
            "run_lg_bad_1",
            EventType.DECISION_CREATED,
            {"choice": "x"},
            source=Origin.DETERMINISTIC,
        )
        adapter = LangGraphAgentAdapter(store)

        with pytest.raises(ValueError, match="does not begin with RUN_STARTED"):
            adapter.start_run("Bad log", run_id="run_lg_bad_1")
