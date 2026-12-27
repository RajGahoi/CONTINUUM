"""Unit tests covering FatigueContract, loading, evaluation, signals, and advisory (issue #2166)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from continuum.events import EventType
from continuum.models import Run
from continuum.recovery.fatigue import (
    FatigueContract,
    advisory_text,
    evaluate_batch,
    fatigue_advisory,
    load_fatigue_contract,
    open_dwell_seconds,
    open_parked_count,
    record_batch_approval,
    record_review_parked,
)
from continuum.storage import SQLiteStorage


def _store(tmp_path: Path) -> SQLiteStorage:
    s = SQLiteStorage(str(tmp_path / "fatigue.db"))
    s.create_run(Run(run_id="r1", goal="g"))
    return s


def test_fatigue_contract_validation_and_trips() -> None:
    with pytest.raises(ValidationError):
        FatigueContract(min_decision_seconds=0)
    with pytest.raises(ValidationError):
        FatigueContract(min_batch_size=0)
    with pytest.raises(ValidationError):
        FatigueContract(complexity_floor="extreme")

    cfg = FatigueContract(min_decision_seconds=2.0, min_batch_size=3, complexity_floor="medium")
    assert cfg.trips(item_count=2, complexity="high", decision_seconds=0.5) is False
    assert cfg.trips(item_count=3, complexity="low", decision_seconds=0.5) is False
    assert cfg.trips(item_count=3, complexity="medium", decision_seconds=2.5) is False
    assert cfg.trips(item_count=3, complexity="high", decision_seconds=1.0) is True


def test_load_fatigue_contract_cases(tmp_path: Path) -> None:
    assert load_fatigue_contract(tmp_path / "missing.json") == FatigueContract()

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="invalid fatigue contract"):
        load_fatigue_contract(bad_json)

    non_dict = tmp_path / "list.json"
    non_dict.write_text("[]", encoding="utf-8")
    with pytest.raises(ValueError, match="must be a JSON object"):
        load_fatigue_contract(non_dict)

    invalid_schema = tmp_path / "schema.json"
    invalid_schema.write_text(json.dumps({"min_decision_seconds": -1}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_fatigue_contract(invalid_schema)


def test_parked_tracking_dwell_and_settlement_dedup(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        with pytest.raises(ValueError, match="risk_score"):
            record_review_parked(
                store, "r1", key="k1", action_type="send", reason="check", risk_score=1.5
            )

        assert open_dwell_seconds(store, "r1") is None
        record_review_parked(store, "r1", key="k1", action_type="send", reason="r1", risk_score=0.4)
        record_review_parked(store, "r1", key="k1", action_type="send", reason="dup")
        record_review_parked(store, "r1", key="k2", action_type="send", reason="r2")
        assert open_parked_count(store, "r1") == 2

        future = datetime.now(UTC) + timedelta(seconds=120)
        dwell_filtered = open_dwell_seconds(store, "r1", action_keys=["k2"], now=future)
        assert dwell_filtered is not None and dwell_filtered >= 100.0

        store.append_event("r1", EventType.ACTION_RECONCILED, {"key": "k1"})
        assert open_parked_count(store, "r1") == 1


def test_evaluate_batch_record_approval_and_advisory(tmp_path: Path) -> None:
    with _store(tmp_path) as store:
        ev = store.append_event("r1", EventType.TASK_UPDATED, {"step": 1})
        assert evaluate_batch(ev) is None

        unmeasured = store.append_event(
            "r1", EventType.REVIEW_BATCH_APPROVED, {"item_count": 3, "dwell_seconds": None}
        )
        assert evaluate_batch(unmeasured) is None

        with pytest.raises(ValueError, match="item_count"):
            record_batch_approval(store, "r1", item_count=0, reviewer="alice")
        with pytest.raises(ValueError, match="reviewer"):
            record_batch_approval(store, "r1", item_count=1, reviewer="")

        cfg = FatigueContract(min_decision_seconds=5.0, min_batch_size=2, complexity_floor="medium")
        batch, signal = record_batch_approval(
            store,
            "r1",
            item_count=4,
            reviewer="alice",
            complexity="high",
            dwell_seconds=2.0,
            contract=cfg,
        )
        assert signal is not None
        # Re-evaluating the same batch_event is idempotent and emits no second signal
        _, second = record_batch_approval(
            store, "r1", item_count=4, reviewer="alice", batch_event=batch, contract=cfg
        )
        assert second is None

        adv = fatigue_advisory(store, "r1", contract=cfg)
        assert adv["status"] == "ok"
        assert adv["fatigued"] is True
        assert adv["fatigue_signals"] == 1
        assert "WARNING" in advisory_text(adv)

    class _BrokenStore:
        def read_all_events(self, run_id: str) -> Any:
            raise RuntimeError("disk offline")

    broken_adv = fatigue_advisory(_BrokenStore(), "r1")  # type: ignore[arg-type]
    assert broken_adv["status"] == "unavailable"
    assert "unavailable" in advisory_text(broken_adv)
    assert "no batch approvals" in advisory_text({"status": "ok", "batches_approved": 0})
