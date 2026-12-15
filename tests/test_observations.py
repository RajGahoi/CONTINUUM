"""Unit tests for observation_status, _entry_from_event, and collect_observations (#2473)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from continuum.events import Event, EventType
from continuum.models import Origin
from continuum.recovery.observations import (
    _entry_from_event,
    collect_observations,
    observation_status,
)


def test_observation_status_recorded_without_sha(tmp_path: Path) -> None:
    """An observation with matching byte count and no sha256 returns 'recorded'."""
    target = tmp_path / "note.txt"
    target.write_bytes(b"hello")
    assert observation_status(str(target), None, 5) == "recorded"


def test_entry_from_event_malformed_returns_none(tmp_path: Path) -> None:
    """Malformed TOOL_COMPLETED payloads return None from _entry_from_event."""
    bad_event = Event(
        run_id="run-1",
        sequence=1,
        type=EventType.TOOL_COMPLETED,
        payload={"tool": "read_file", "path": ""},
    )
    assert _entry_from_event(bad_event, tmp_path) is None


def test_collect_observations_skips_malformed_entry(tmp_path: Path) -> None:
    """collect_observations skips malformed TOOL_COMPLETED events without failing."""
    bad_event = Event(
        run_id="run-1",
        sequence=1,
        type=EventType.TOOL_COMPLETED,
        payload={"tool": "read_file", "path": ""},
    )
    storage = SimpleNamespace(read_events=lambda *a, **kw: [bad_event])
    obs = collect_observations(storage, "run-1", after_sequence=0, root=tmp_path)  # type: ignore[arg-type]
    assert obs.rows == []
    assert obs.drift == []
