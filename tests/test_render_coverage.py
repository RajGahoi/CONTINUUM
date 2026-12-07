"""Targeted coverage tests for continuum.recovery.render (issue #2278)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from continuum.models import RecoveryMode, Run
from continuum.recovery import RecoveryEngine
from continuum.recovery.render import render_decision
from continuum.storage import SQLiteStorage


def _make_decision(tmp_path: Path, run_id: str = "run_render_cov"):
    db = str(tmp_path / "render_cov.db")
    with SQLiteStorage(db) as store:
        store.create_run_started(Run(run_id=run_id, goal="Test render coverage"))
        return RecoveryEngine(store).assess(run_id)


def test_render_decision_web_includes_triggering_risks_escaped(tmp_path: Path) -> None:
    decision = _make_decision(tmp_path)
    contract = decision.contract.model_copy(
        update={"triggering_risks": ["risk:alpha", "risk:<beta>&gamma"]}
    )
    decision_with_risks = replace(decision, contract=contract)

    rendered = render_decision(decision_with_risks, style="web")

    assert "<p><b>Triggering risks:</b> " in rendered
    assert "<code>risk:alpha</code>" in rendered
    assert "<code>risk:&lt;beta&gt;&amp;gamma</code>" in rendered


def test_render_decision_web_without_triggering_risks_omits_risk_section(
    tmp_path: Path,
) -> None:
    decision = _make_decision(tmp_path)
    assert not decision.contract.triggering_risks

    rendered = render_decision(decision, style="web")

    assert "Triggering risks:" not in rendered


def test_render_decision_web_family_blocked_with_rationale(tmp_path: Path) -> None:
    decision = replace(_make_decision(tmp_path), mode=RecoveryMode.RESUME)

    rendered = render_decision(
        decision,
        style="web",
        family_blocked=True,
        family_rationale=["child_1 stalled", "child_2 <failed> & needs review"],
    )

    assert '<div class="continuum-family-blocked">' in rendered
    assert "<p><b>FAMILY BLOCKED:</b> children of this run are not resumable.</p>" in rendered
    assert "<li>!! child_1 stalled</li>" in rendered
    assert "<li>!! child_2 &lt;failed&gt; &amp; needs review</li>" in rendered
    assert "<h2>Recovery decision: REQUEST_HUMAN</h2>" in rendered
    assert "Next permitted action: <code>none (settle the children below first)</code>" in rendered


def test_render_decision_web_family_blocked_empty_rationale_omits_block(
    tmp_path: Path,
) -> None:
    decision = _make_decision(tmp_path)

    rendered = render_decision(
        decision,
        style="web",
        family_blocked=True,
        family_rationale=(),
    )

    assert "continuum-family-blocked" not in rendered
    assert "FAMILY BLOCKED" not in rendered
