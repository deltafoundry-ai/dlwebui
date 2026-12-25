"""Server cases (§7.1 [Server] (26)-(31), (41)-(43)), on a live DashboardServer on 127.0.0.1."""

from __future__ import annotations

import http.client
import socket
import struct
import threading
import time
from pathlib import Path

import pytest

from dlwebui import server as server_module
from dlwebui.app import Config, Response, respond
from dlwebui.server import HOST, DashboardServer

FX = Path(__file__).resolve().parent / "fixtures" / "sample_root"
TIMEOUT = 5


@pytest.fixture
def live():
    config = Config(FX)
    srv = DashboardServer(config, 0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=TIMEOUT)


def port_of(srv: DashboardServer) -> int:
    return srv.server_address[1]


def request(srv: DashboardServer, method: str, target: str,
            headers: dict[str, str] | None = None) -> tuple[int, http.client.HTTPMessage, bytes]:
    conn = http.client.HTTPConnection(HOST, port_of(srv), timeout=TIMEOUT)
    try:
        conn.request(method, target, headers=headers or {})
        resp = conn.getresponse()
        return resp.status, resp.msg, resp.read()
    finally:
        conn.close()


def raw(srv: DashboardServer, data: bytes) -> bytes:
    """Send ``data`` and read until the server closes the connection."""
    with socket.create_connection((HOST, port_of(srv)), timeout=TIMEOUT) as sock:
        sock.sendall(data)
        chunks = []
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
    return b"".join(chunks)


def expected(srv: DashboardServer, target: str, method: str = "GET") -> Response:
    port = port_of(srv)
    return respond(srv.config, method, target, f"{HOST}:{port}", port)


def assert_quiet(capfd: pytest.CaptureFixture[str]) -> None:
    captured = capfd.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_binds_loopback_without_getfqdn(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: object, **kwargs: object) -> str:
        raise AssertionError("socket.getfqdn was called")

    monkeypatch.setattr(socket, "getfqdn", boom)
    srv = DashboardServer(Config(FX), 0)
    try:
        port = srv.server_address[1]
        assert srv.server_address[0] == "127.0.0.1"
        assert port > 0
        assert srv.url == f"http://127.0.0.1:{port}/"
        assert srv.server_port == port
    finally:
        srv.server_close()


def test_get_and_head_match_respond(live: DashboardServer) -> None:
    want = expected(live, "/rows")
    status, msg, body = request(live, "GET", "/rows")
    assert status == want.status
    assert body == want.body
    assert msg["Content-Type"] == want.content_type
    assert msg["Content-Length"] == str(len(want.body))
    for name, value in want.headers:
        assert msg[name] == value

    head = raw(live, f"HEAD /rows HTTP/1.0\r\nHost: 127.0.0.1:{port_of(live)}\r\n\r\n".encode())
    assert head.endswith(b"\r\n\r\n")
    assert f"Content-Length: {len(want.body)}\r\n".encode() in head
    assert head.startswith(b"HTTP/1.0 200 ")


def test_query_is_passed_on(live: DashboardServer) -> None:
    target = "/builds/alpha/feed/rows?seen=13"
    want = expected(live, target)
    status, msg, body = request(live, "GET", target)
    assert status == want.status == 200
    assert body == want.body
    assert msg["Dlwebui-Seen"] == dict(want.headers)["Dlwebui-Seen"]
    assert body.count(b"<tr") == 2


def test_host_header_checked(live: DashboardServer) -> None:
    port = port_of(live)
    assert request(live, "GET", "/rows", {"Host": "evil.example"})[0] == 403
    assert raw(live, b"GET /rows HTTP/1.0\r\n\r\n").startswith(b"HTTP/1.0 403 ")
    assert request(live, "GET", "/rows", {"Host": f"localhost:{port}"})[0] == 200
    assert request(live, "POST", "/rows")[0] == 405


def test_idle_connections_do_not_block(live: DashboardServer) -> None:
    idle = [socket.create_connection((HOST, port_of(live)), timeout=TIMEOUT) for _ in range(8)]
    try:
        start = time.monotonic()
        assert request(live, "GET", "/rows")[0] == 200
        assert time.monotonic() - start < 2
    finally:
        for sock in idle:
            sock.close()


def test_second_server_on_same_port_fails(live: DashboardServer) -> None:
    with pytest.raises(OSError):
        DashboardServer(Config(FX), port_of(live))


def test_requests_write_nothing(live: DashboardServer, capfd: pytest.CaptureFixture[str]) -> None:
    capfd.readouterr()
    request(live, "GET", "/rows")
    request(live, "GET", "/builds/alpha")
    request(live, "GET", "/nope")
    raw(live, f"HEAD / HTTP/1.0\r\nHost: {HOST}:{port_of(live)}\r\n\r\n".encode())
    assert_quiet(capfd)


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "OPTIONS"])
def test_other_methods_are_405(live: DashboardServer, capfd: pytest.CaptureFixture[str],
                               method: str) -> None:
    capfd.readouterr()
    status, msg, _ = request(live, method, "/rows")
    assert status == 405
    assert msg["Allow"] == "GET, HEAD"
    assert_quiet(capfd)


def test_unknown_method_is_501(live: DashboardServer, capfd: pytest.CaptureFixture[str]) -> None:
    capfd.readouterr()
    answer = raw(live, f"BREW / HTTP/1.0\r\nHost: {HOST}:{port_of(live)}\r\n\r\n".encode())
    assert answer.startswith(b"HTTP/1.0 501 ")
    assert_quiet(capfd)


def test_handler_timeout(live: DashboardServer, monkeypatch: pytest.MonkeyPatch,
                         capfd: pytest.CaptureFixture[str]) -> None:
    handler = live.RequestHandlerClass
    assert handler.timeout == 10
    monkeypatch.setattr(handler, "timeout", 0.2)
    capfd.readouterr()
    with socket.create_connection((HOST, port_of(live)), timeout=TIMEOUT) as sock:
        start = time.monotonic()
        assert sock.recv(10) == b""
        assert time.monotonic() - start < 2
    time.sleep(0.2)
    assert_quiet(capfd)


def _reset(sock: socket.socket) -> None:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    sock.close()


def test_client_reset_is_no_error(live: DashboardServer, monkeypatch: pytest.MonkeyPatch,
                                  capfd: pytest.CaptureFixture[str]) -> None:
    big = Response(200, "text/plain; charset=utf-8", b"x" * (8 * 1024 * 1024), ())
    capfd.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr(server_module, "respond", lambda *args, **kwargs: big)
        sock = socket.create_connection((HOST, port_of(live)), timeout=TIMEOUT)
        sock.sendall(f"GET /rows HTTP/1.0\r\nHost: {HOST}:{port_of(live)}\r\n\r\n".encode())
        time.sleep(0.2)
        _reset(sock)
        sock = socket.create_connection((HOST, port_of(live)), timeout=TIMEOUT)
        _reset(sock)
        time.sleep(0.5)
    assert request(live, "GET", "/rows")[0] == 200
    assert_quiet(capfd)
