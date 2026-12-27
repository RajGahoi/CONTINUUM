"""Unit tests for informed retry block, attempt lesson, caps, and rendering (issue #2163)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from continuum.events import EventType
from continuum.models import (
    Action,
    ActionStatus,
    Component as StateComponent,
    ComponentValidationEntry as StateStatusEntry,
    Run,
    StateStatus,
    StateValidationResult,
)
from continuum.recovery.summary import (
    ATTEMPT_LESSON_FIELD_CAP,
    INFORMED_RETRY_CAP_BYTES,
    build_attempt_lesson,
    build_informed_retry,
    render_attempt_lesson,
    render_informed_retry,
)
from continuum.storage import SQLiteStorage


def _store(tmp_path: Path) -> SQLiteStorage:
    s = SQLiteStorage(str(tmp_path / "summary.db"))
    s.create_run(Run(run_id="r1", goal="g"))
    return s


def _valid_report(entries: list[StateStatusEntry] | None = None) -> StateValidationResult:
    statuses = entries or []
    return StateValidationResult(
        run_id="r1",
        statuses=statuses,
    )


def test_build_informed_retry_returns_none_when_clean(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        assert build_informed_retry(store, "r1", validation_report=_valid_report()) is None


def test_build_informed_retry_extracts_steps_settled_failures_and_avoid(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        store.append_event(
            "r1",
            EventType.RECOVERY_STARTED,
            {
                "mode": "replay",
                "plan": [
                    {"action_name": "step_a"},
                    {"kind": "verify", "target": "db"},
                    {"kind": "cleanup"},
                ],
            },
        )
        store.append_event(
            "r1",
            EventType.ACTION_RECONCILED,
            {"action_id": "act-1", "action_type": "email", "status": "completed"},
        )
        store.append_event(
            "r1",
            EventType.ACTION_RECONCILED,
            {"action_id": "act-2", "action_type": "charge", "status": "failed"},
        )
        failures = [
            StateStatusEntry(
                component=StateComponent.EXTERNAL_DEPENDENCY,
                component_id="stripe",
                status=StateStatus.STALE,
                detail="api changed",
            ),
            StateStatusEntry(component=StateComponent.EVIDENCE, status=StateStatus.STALE),
            StateStatusEntry(component=StateComponent.GOAL, status=StateStatus.INVALID),
            StateStatusEntry(component=StateComponent.MODEL, status=StateStatus.STALE),
            StateStatusEntry(component=StateComponent.APPROVAL, status=StateStatus.INVALID),
        ]
        uncertain = [
            Action(action_id="act-uncertain-001", run_id="r1", action_type="post_hook", status=ActionStatus.UNKNOWN)
        ]

        block = build_informed_retry(
            store,
            "r1",
            validation_report=_valid_report(failures),
            uncertain_actions=uncertain,
        )
        assert block is not None
        assert block["attempts"] == 1
        assert block["last_attempt_mode"] == "replay"
        assert block["last_attempt_steps"] == ["step_a", "verify:db", "cleanup"]
        assert block["settled_effects"][0]["occurred"] is True
        assert block["settled_effects"][1]["occurred"] is False
        assert len(block["current_failures"]) == 5
        joined = "\n".join(block["avoid"])
        assert "re-pin with --env" in joined
        assert "re-derive from its source" in joined
        assert "restate it before continuing" in joined
        assert "confirm which model resumes" in joined
        assert "obtain a fresh one" in joined
        assert "reconcile before any retry" in joined

        rendered = "\n".join(render_informed_retry(block))
        assert "previous attempt(s): 1" in rendered
        assert "effect confirmed present" in rendered
        assert "absence confirmed" in rendered
        assert "avoid repeating:" in rendered


def test_build_informed_retry_truncation_and_size_fitting(tmp_path: Path) -> None:
    import json

    with _store(tmp_path) as store:
        big_detail = "d" * 1200
        failures = [
            StateStatusEntry(
                component=StateComponent.FINDING,
                component_id=f"f{i}",
                status=StateStatus.STALE,
                detail=big_detail,
            )
            for i in range(10)
        ]
        block = build_informed_retry(store, "r1", validation_report=_valid_report(failures))
        assert block is not None
        assert len(block["current_failures"]) <= 8
        assert len(json.dumps(block, sort_keys=True).encode()) <= INFORMED_RETRY_CAP_BYTES


def test_build_and_render_attempt_lesson(tmp_path: Path) -> None:
    statuses = [
        StateStatusEntry(
            component=StateComponent.EXTERNAL_DEPENDENCY,
            component_id="redis",
            status=StateStatus.STALE,
            detail="x" * 700,
        ),
        StateStatusEntry(
            component=StateComponent.EVIDENCE,
            component_id="ev1",
            status=StateStatus.STALE,
            detail="stale source",
        ),
    ]
    decision = SimpleNamespace(
        run_id="r1",
        rationale=["hypothesis failed" + "!" * 700],
        validation=SimpleNamespace(report=_valid_report(statuses)),
    )
    scars = [
        Action(action_id=f"act-{i}", run_id="r1", action_type="call", status=ActionStatus.UNKNOWN)
        for i in range(20)
    ]
    fixed_now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    l1 = build_attempt_lesson(decision, uncertain_actions=scars, ledger_entries=[1, 2], now=fixed_now)
    l2 = build_attempt_lesson(decision, uncertain_actions=scars, ledger_entries=[1, 2], now=fixed_now)
    assert l1.attempt_id == l2.attempt_id
    assert len(l1.falsified) <= ATTEMPT_LESSON_FIELD_CAP
    assert len(l1.env_delta) <= ATTEMPT_LESSON_FIELD_CAP
    assert len(l1.scar_action_ids) <= 16

    lines_model = "\n".join(render_attempt_lesson(l1))
    lines_dict = "\n".join(render_attempt_lesson(l1.model_dump()))
    assert f"attempt {l1.attempt_id}:" in lines_model
    assert "env delta:" in lines_model
    assert "scar actions:" in lines_model
    assert lines_model == lines_dict
