"""Targeted coverage tests for continuum.storage.migrations._backfill_action_index_v3 (issue #2286)."""

from __future__ import annotations

import json
import sqlite3

from continuum.storage.migrations import _backfill_action_index_v3


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE events (
            timestamp TEXT NOT NULL,
            run_id TEXT NOT NULL,
            sequence INTEGER NOT NULL,
            type TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE TABLE action_index (
            key TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            action_id TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_seq INTEGER NOT NULL,
            action_json TEXT NOT NULL,
            rendered_key TEXT
        );
        """
    )
    return conn


def test_backfill_action_index_v3_skips_bad_json_and_none_entry_and_inserts_valid() -> None:
    conn = _make_conn()
    valid_payload = json.dumps(
        {
            "key": "invoice:INV-1",
            "action": {
                "run_id": "run_1",
                "action_id": "act_1",
                "action_type": "send_invoice",
                "status": "completed",
                "arguments": {"invoice": "INV-1"},
            },
        }
    )
    conn.executemany(
        "INSERT INTO events(timestamp, run_id, sequence, type, payload) VALUES (?, ?, ?, ?, ?)",
        [
            ("2026-12-07T00:00:01+00:00", "run_1", 1, "ACTION_RECORDED", "{not-json"),
            ("2026-12-07T00:00:02+00:00", "run_1", 2, "ACTION_RECORDED", "{}"),
            ("2026-12-07T00:00:03+00:00", "run_1", 3, "ACTION_RECORDED", valid_payload),
        ],
    )

    _backfill_action_index_v3(conn)

    rows = conn.execute("SELECT key, run_id, action_id, status FROM action_index").fetchall()
    assert len(rows) == 1
    assert dict(rows[0]) == {
        "key": "invoice:INV-1",
        "run_id": "run_1",
        "action_id": "act_1",
        "status": "completed",
    }
