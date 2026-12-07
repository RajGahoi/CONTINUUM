"""Targeted coverage tests for continuum.state.semantic._weakest_from_state (issue #2285)."""

from __future__ import annotations

from continuum.models import Goal, Origin, PendingWork, PlanStep, Progress, Provenance, SemanticState
from continuum.state.semantic import _weakest_from_state


def test_weakest_from_state_none_returns_none() -> None:
    assert _weakest_from_state(None) is None


def test_weakest_from_state_considers_plan_and_pending_work_origins() -> None:
    det = Provenance(origin=Origin.DETERMINISTIC)
    weak = Provenance(origin=Origin.EXTERNAL_AGENT)

    state_plan_weakest = SemanticState(
        run_id="run_weak_1",
        goal=Goal(description="g", provenance=det),
        progress=Progress(provenance=det),
        plan=[PlanStep(description="step 1", provenance=weak)],
    )
    assert _weakest_from_state(state_plan_weakest) is Origin.EXTERNAL_AGENT

    state_pending_weakest = SemanticState(
        run_id="run_weak_2",
        goal=Goal(description="g", provenance=det),
        progress=Progress(provenance=det),
        pending_work=[PendingWork(description="task 1", provenance=weak)],
    )
    assert _weakest_from_state(state_pending_weakest) is Origin.EXTERNAL_AGENT
