"""Targeted coverage tests for continuum.state.semantic (issue #2284)."""

from __future__ import annotations

from continuum.events import Event, EventType
from continuum.models import Origin
from continuum.state.semantic import _provenance_clamped


def _make_event(
    *,
    source: Origin = Origin.DETERMINISTIC,
    payload: dict[str, object] | None = None,
) -> Event:
    return Event(
        event_id="evt_cov_1",
        run_id="run_cov_1",
        sequence=1,
        type=EventType.RUN_STARTED,
        payload=payload or {},
        source=source,
    )


def test_provenance_clamped_invalid_derived_origin_falls_back_to_external_agent() -> None:
    event = _make_event(
        source=Origin.DETERMINISTIC,
        payload={"derived_origin": "not_a_valid_origin"},
    )
    prov = _provenance_clamped(event, weakest_seen=None)

    assert prov.origin is Origin.EXTERNAL_AGENT
    assert prov.source_sequence == 1
    assert prov.source_event_id == "evt_cov_1"
    assert prov.extractor == "deterministic"


def test_provenance_clamped_valid_derived_origin_respects_weakest_seen() -> None:
    event = _make_event(
        source=Origin.DETERMINISTIC,
        payload={"derived_origin": Origin.DETERMINISTIC.value},
    )
    prov = _provenance_clamped(event, weakest_seen=Origin.EXTERNAL_AGENT)

    assert prov.origin is Origin.EXTERNAL_AGENT


def test_provenance_clamped_without_derived_origin_uses_event_source() -> None:
    event = _make_event(source=Origin.EXTERNAL_MONITOR, payload={})
    prov = _provenance_clamped(event, weakest_seen=Origin.EXTERNAL_AGENT)

    assert prov.origin is Origin.EXTERNAL_MONITOR
