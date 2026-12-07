"""Targeted coverage tests for continuum.recovery.risk (issue #2279)."""

from __future__ import annotations

from pathlib import Path

from continuum.models import Run
from continuum.recovery import risk as risk_mod
from continuum.recovery.risk import InvalidJsonRecord, ingest_risk_stream
from continuum.storage import SQLiteStorage


def test_ingest_risk_stream_drops_unexpected_decoder_exception_and_continues(
    tmp_path: Path, monkeypatch
) -> None:
    db = str(tmp_path / "risk_cov.db")
    with SQLiteStorage(db) as store:
        store.create_run_started(Run(run_id="run_risk_cov", goal="Test risk stream"))

        def fake_decode(record: object) -> dict[str, object] | None:
            if record == "boom":
                raise RuntimeError("unexpected decoder failure")
            if record == "blank":
                return None
            if record == "bad":
                raise InvalidJsonRecord("bad json")
            return {"trigger": "loop", "score": 0.9}

        monkeypatch.setattr(risk_mod, "_decode_record", fake_decode)

        summary = ingest_risk_stream(
            store,
            "run_risk_cov",
            ["boom", "blank", "bad", "ok"],
        )

    assert summary["run_id"] == "run_risk_cov"
    assert summary["accepted"] == 1
    assert summary["skipped"] == 1
    assert summary["dropped"] == 2
    assert summary["truncated"] is False
    assert summary["last_sequence"] is not None
    assert summary["dropped_by_reason"] == {"invalid_record": 1, "invalid_json": 1}
    assert summary["dropped_samples"] == [
        {"reason": "invalid_record", "message": "unexpected decoder failure"},
        {"reason": "invalid_json", "message": "bad json"},
    ]


def test_ingest_risk_stream_respects_batch_limit(tmp_path: Path) -> None:
    db = str(tmp_path / "risk_limit.db")
    with SQLiteStorage(db) as store:
        store.create_run_started(Run(run_id="run_risk_limit", goal="Test limit"))

        summary = ingest_risk_stream(
            store,
            "run_risk_limit",
            [
                {"trigger": "loop", "score": 0.5},
                {"trigger": "timeout", "score": 0.6},
                {"trigger": "cascade", "score": 0.7},
            ],
            limit=2,
        )

    assert summary["accepted"] == 2
    assert summary["dropped"] == 0
    assert summary["truncated"] is True
    assert summary["limit"] == 2
