"""Tests for module entrypoints such as ``python -m continuum``."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

_SRC = str(Path(__file__).resolve().parents[1] / "src")


def _run_module(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = f"{_SRC}{os.pathsep}{existing}" if existing else _SRC
    return subprocess.run(
        [sys.executable, "-m", *args],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def test_python_m_continuum_version() -> None:
    """``python -m continuum --version`` prints the version and exits 0."""
    proc = _run_module("continuum", "--version")
    assert proc.returncode == 0
    assert "continuum" in proc.stdout.lower()


def test_python_m_continuum_help() -> None:
    """``python -m continuum --help`` matches ``python -m continuum.cli --help``."""
    top = _run_module("continuum", "--help")
    cli = _run_module("continuum.cli", "--help")
    assert top.returncode == 0
    assert top.stdout == cli.stdout
