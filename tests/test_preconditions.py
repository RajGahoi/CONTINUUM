"""Unit tests covering preconditions derivation, bounds, and purity (issue #2165)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from continuum.actions import ActionLedger
from continuum.events import EventType
from continuum.models import ActionStatus, Run
from continuum.recovery.preconditions import EditPoint, derive
from continuum.storage import RunNotFound, SQLiteStorage


def _storage(tmp_path: Path) -> SQLiteStorage:
    store = SQLiteStorage(str(tmp_path / "preconditions.db"))
    store.create_run(Run(run_id="r1", goal="test"))
    return store


def test_edit_point_rejects_inverted_span_and_empty_run_id() -> None:
    with pytest.raises(ValueError, match="anchor_sequence"):
        EditPoint(run_id="r1", anchor_sequence=5, candidate_sequence=3)
    with pytest.raises(ValueError):
        EditPoint(run_id="", anchor_sequence=0, candidate_sequence=1)


def test_derive_raises_for_unknown_run(tmp_path: Path) -> None:
    with _storage(tmp_path) as store:
        with pytest.raises(RunNotFound):
            derive(store, EditPoint(run_id="missing", anchor_sequence=0, candidate_sequence=1))


def test_derive_authorization_tracking_boundaries_and_regrant(tmp_path: Path) -> None:
    with _storage(tmp_path) as store:
        e1 = store.append_event("r1", EventType.APPROVAL_GRANTED, {"approval_id": "a0", "subject": "before"})
        e2 = store.append_event("r1", EventType.APPROVAL_GRANTED, {"approval_id": "a1", "subject": "deploy"})
        e3 = store.append_event("r1", EventType.APPROVAL_GRANTED, {"approval_id": "a2", "subject": "pay"})
        store.append_event("r1", EventType.APPROVAL_REVOKED, {"approval_id": "a1"})
        e5 = store.append_event("r1", EventType.APPROVAL_GRANTED, {"approval_id": "a3", "subject": "temp"})
        store.append_event("r1", EventType.APPROVAL_REVOKED, {"approval_id": "a3"})
        e7 = store.append_event("r1", EventType.APPROVAL_GRANTED, {"approval_id": "a3", "subject": "regrant"})
        # Post-candidate revocation must not settle a2 inside (anchor, candidate]
        store.append_event("r1", EventType.APPROVAL_REVOKED, {"approval_id": "a2"})

        res = derive(
            store,
            EditPoint(run_id="r1", anchor_sequence=e1.sequence, candidate_sequence=e7.sequence),
        )
        by_id = {item.approval_id: item for item in res.unsettled_authorizations}
        assert set(by_id) == {"a2", "a3"}
        assert by_id["a2"].sequence == e3.sequence
        assert by_id["a3"].sequence == e7.sequence
        assert by_id["a3"].subject == "regrant"
        assert "a0" not in by_id
        assert e5.sequence != e7.sequence


def test_derive_depended_results_key_action_id_and_atomicity(tmp_path: Path) -> None:
    with _storage(tmp_path) as store:
        ledger = ActionLedger(store, "r1")
        outcome = ledger.claim("send_email", {"to": "a@example.com"}, key="email:1")
        act_id = outcome.action.action_id

        # Substring mention before completion must not trigger dependency
        store.append_event("r1", EventType.TASK_UPDATED, {"note": f"prefix {act_id} suffix"})
        ledger.complete("email:1", external_id="msg-1")
        # Reconcile/settle on same ledger key does not count as a dependent step
        store.append_event(
            "r1",
            EventType.ACTION_RECONCILED,
            {
                "key": outcome.key,
                "action": {
                    "action_id": act_id,
                    "run_id": "r1",
                    "action_type": "send_email",
                    "status": ActionStatus.COMPLETED.value,
                },
            },
        )
        # Complete second action and reference its whole token action_id
        outcome2 = ledger.claim("charge_card", {"amount": 10}, key="card:2")
        ledger.complete("card:2", external_id="ch-2")
        ref = store.append_event(
            "r1", EventType.TASK_UPDATED, {"deps": [outcome2.action.action_id]}
        )

        res = derive(store, EditPoint(run_id="r1", anchor_sequence=0, candidate_sequence=ref.sequence))
        assert len(res.depended_results) == 1
        item = next(iter(res.depended_results))
        assert item.key == outcome2.key
        assert item.action_id == outcome2.action.action_id


def test_derive_uncertain_slots_and_malformed_row_tolerance(tmp_path: Path) -> None:
    with _storage(tmp_path) as store:
        ledger = ActionLedger(store, "r1")
        open_outcome = ledger.claim("charge_card", {"amount": 50}, key="card:1")
        ledger.claim("notify", {"user": "u1"}, key="notify:1")
        ledger.complete("notify:1", external_id="n-1")
        # Corrupted action payload must be skipped cleanly without raising
        bad = store.append_event(
            "r1", EventType.ACTION_RECORDED, {"key": "broken:1", "action": "not-an-action"}
        )

        res = derive(store, EditPoint(run_id="r1", anchor_sequence=0, candidate_sequence=bad.sequence))
        assert len(res.uncertain_slots) == 1
        slot = next(iter(res.uncertain_slots))
        assert slot.key == open_outcome.key
        assert slot.action_id == open_outcome.action.action_id
        assert slot.status == ActionStatus.STARTED.value


def test_derive_purity_no_writes_or_clock_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _storage(tmp_path) as store:
        store.append_event("r1", EventType.APPROVAL_GRANTED, {"approval_id": "a1", "subject": "x"})
        before = len(list(store.read_all_events("r1")))

        def _forbid_write(*args: Any, **kwargs: Any) -> Any:
            raise AssertionError("derive must not mutate storage")

        def _forbid_clock(*args: Any, **kwargs: Any) -> datetime:
            raise AssertionError("derive must not read wall clock")

        monkeypatch.setattr(store, "append_event", _forbid_write)
        monkeypatch.setattr("continuum.models.utcnow", _forbid_clock)
        res = derive(store, EditPoint(run_id="r1", anchor_sequence=0, candidate_sequence=10))
        assert len(res.unsettled_authorizations) == 1
        assert len(list(store.read_all_events("r1"))) == before
