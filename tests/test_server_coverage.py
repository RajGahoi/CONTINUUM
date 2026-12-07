"""Targeted coverage tests for continuum.serve.server._read_body_bounded (issue #2283)."""

from __future__ import annotations

import json
import socket
from pathlib import Path

import pytest

from continuum.serve.server import SidecarHTTP, SidecarServer


@pytest.fixture
def sidecar_addr(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONTINUUM_SERVE_TOKEN", "test-secret")
    sidecar = SidecarServer(database=str(tmp_path / "server_cov.db"))
    http = SidecarHTTP(sidecar, port=0)
    dispatches = []
    original_dispatch = sidecar.dispatch

    def capture_dispatch(method, params, token=None):
        dispatches.append((method, dict(params)))
        return original_dispatch(method, params, token=token)

    monkeypatch.setattr(sidecar, "dispatch", capture_dispatch)
    http.start_background()
    try:
        yield f"127.0.0.1:{http.port}", dispatches
    finally:
        http.shutdown()
        if http._thread is not None:
            http._thread.join(timeout=5.0)
            assert not http._thread.is_alive()
        sidecar.close()


def _raw_request(host_port: str, payload: bytes, *, shutdown_write: bool = False) -> bytes:
    host, port_str = host_port.split(":", 1)
    with socket.create_connection((host, int(port_str)), timeout=5.0) as sock:
        sock.sendall(payload)
        if shutdown_write:
            sock.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        while True:
            data = sock.recv(4096)
            if not data:
                break
            chunks.append(data)
        return b"".join(chunks)


def test_read_body_bounded_incomplete_body_returns_408(sidecar_addr: str) -> None:
    addr, _ = sidecar_addr
    req = (
        b"POST /status HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Content-Length: 20\r\n"
        b"\r\n"
        b"hello"
    )
    raw = _raw_request(addr, req)
    header_part, _, body_part = raw.partition(b"\r\n\r\n")
    status_line = header_part.splitlines()[0].decode("ascii")

    assert "408" in status_line
    assert b"Connection: close" in header_part
    parsed = json.loads(body_part.decode("utf-8"))
    assert "request body timed out" in parsed["error"]


def test_read_body_bounded_short_read_returns_408_and_closes_connection(
    sidecar_addr: str,
) -> None:
    addr, _ = sidecar_addr
    req = (
        b"POST /status HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Content-Length: 20\r\n"
        b"\r\n"
        b"hello"
    )
    raw = _raw_request(addr, req, shutdown_write=True)
    header_part, _, body_part = raw.partition(b"\r\n\r\n")
    status_line = header_part.splitlines()[0].decode("ascii")

    assert "408" in status_line
    assert b"Connection: close" in header_part
    parsed = json.loads(body_part.decode("utf-8"))
    assert parsed["error"] == "request body incomplete: 5 of 20 bytes"


def test_read_body_bounded_empty_body_defaults_to_empty_object(sidecar_addr: str) -> None:
    addr, dispatches = sidecar_addr
    req = (
        b"POST /resume HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Authorization: Bearer test-secret\r\n"
        b"Content-Length: 0\r\n"
        b"Connection: close\r\n"
        b"\r\n"
    )
    raw = _raw_request(addr, req)
    header_part, _, body_part = raw.partition(b"\r\n\r\n")
    status_line = header_part.splitlines()[0].decode("ascii")

    assert "200" in status_line
    parsed = json.loads(body_part.decode("utf-8"))
    assert isinstance(parsed, dict)
    assert dispatches == [("resume", {})]


def test_read_body_bounded_full_body_dispatches_parsed_object(sidecar_addr: str) -> None:
    addr, dispatches = sidecar_addr
    params = {
        "run_id": "run-full-body",
        "completed": 1,
        "total": 2,
        "goal": "coverage",
    }
    body = json.dumps(params).encode("utf-8")
    req = (
        b"POST /record_progress HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Authorization: Bearer test-secret\r\n"
        + f"Content-Length: {len(body)}\r\n".encode("ascii")
        + b"Connection: close\r\n\r\n"
        + body
    )

    raw = _raw_request(addr, req)
    header_part, _, body_part = raw.partition(b"\r\n\r\n")
    status_line = header_part.splitlines()[0].decode("ascii")

    assert "200" in status_line
    assert isinstance(json.loads(body_part.decode("utf-8")), dict)
    assert dispatches == [("record_progress", params)]
