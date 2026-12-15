"""Unit tests for _key_name and TuiApp._render_detail_tab in tui/app.py (#2485)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from continuum.models import Run
from continuum.storage import SQLiteStorage
from continuum.tui.app import TuiApp, _key_name


def _fake_curses() -> SimpleNamespace:
    return SimpleNamespace(
        KEY_UP=259,
        KEY_DOWN=258,
        KEY_LEFT=260,
        KEY_RIGHT=261,
        KEY_NPAGE=338,
        KEY_PPAGE=339,
        KEY_HOME=262,
        KEY_END=360,
        KEY_RESIZE=410,
        KEY_BACKSPACE=263,
        KEY_ENTER=343,
    )


def test_key_name_printable_special_and_out_of_range() -> None:
    """_key_name maps printable ASCII, special codes, and returns None otherwise."""
    curses = _fake_curses()
    assert _key_name(curses, ord("q")) == "q"
    assert _key_name(curses, 10) == "enter"
    assert _key_name(curses, 27) == "esc"
    assert _key_name(curses, 999) is None


def test_render_detail_tab_family_and_budget(tmp_path: Path) -> None:
    """_render_detail_tab populates lines for family and empty budget tabs."""
    storage = SQLiteStorage(tmp_path / "tui.db")
    storage.create_run(Run(run_id="run-tui", goal="inspect"))
    app = TuiApp(storage=storage)

    app._render_detail_tab(storage, "run-tui", "family")
    assert len(app.lines) >= 1

    app._render_detail_tab(storage, "run-tui", "budget")
    assert "ACTION TYPE" in app.lines[0]
    assert app.lines[1] == "No action attempts recorded."
