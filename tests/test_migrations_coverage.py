"""Targeted coverage tests for continuum.storage.migrations._backfill_rendered_key_v7 (issue #2287)."""

from __future__ import annotations

import json
import sqlite3

from continuum.storage.migrations import _backfill_rendered_key_v7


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
        CREATE TABLE events_archive (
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


def test_backfill_rendered_key_v7_skips_bad_json_and_none_entry_and_updates_archive_row() -> None:
    conn = _make_conn()
    conn.executemany(
        "INSERT INTO action_index(key, run_id, action_id, status, updated_seq, action_json, rendered_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("digest_mem", "run_1", "act_1", "completed", 1, "{}", None),
            ("digest_nomem", "run_1", "act_2", "completed", 2, "{}", None),
        ],
    )

    archive_payload = json.dumps(
        {
            "key": "digest_mem",
            "rendered_key": "memory:tenant-1:pref",
            "action": {
                "run_id": "run_1",
                "action_id": "act_1",
                "action_type": "memory_write",
                "status": "completed",
                "arguments": {},
            },
        }
    )
    no_rendered_payload = json.dumps(
        {
            "key": "digest_nomem",
            "action": {
                "run_id": "run_1",
                "action_id": "act_2",
                "action_type": "send_email",
                "status": "completed",
                "arguments": {},
            },
        }
    )

    conn.execute(
        "INSERT INTO events_archive(timestamp, run_id, sequence, type, payload) VALUES (?, ?, ?, ?, ?)",
        ("2026-12-07T00:00:01+00:00", "run_1", 1, "ACTION_RECORDED", archive_payload),
    )
    conn.executemany(
        "INSERT INTO events(timestamp, run_id, sequence, type, payload) VALUES (?, ?, ?, ?, ?)",
        [
            ("2026-12-07T00:00:02+00:00", "run_1", 2, "ACTION_RECORDED", "{not-json"),
            ("2026-12-07T00:00:03+00:00", "run_1", 3, "ACTION_RECORDED", "{}"),
            ("2026-12-07T00:00:04+00:00", "run_1", 4, "ACTION_RECORDED", no_rendered_payload),
        ],
    )

    _backfill_rendered_key_v7(conn)

    rows = {
        row["key"]: row["rendered_key"]
        for row in conn.execute("SELECT key, rendered_key FROM action_index").fetchall()
    }
    assert rows == {
        "digest_mem": "memory:tenant-1:pref",
        "digest_nomem": None,
    }
