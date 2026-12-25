"""The local HTTP server of dlwebui: standard library only, bound to 127.0.0.1.

The handler decides nothing: it hands each request to ``dlwebui.app``'s
``respond`` and sends what comes back. Nothing is logged.
"""

from __future__ import annotations

import socketserver
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dlwebui.app import Config, respond

HOST = "127.0.0.1"


class DashboardServer(ThreadingHTTPServer):
    """A threading HTTP server on ``(HOST, port)`` that serves one ``Config``."""

    allow_reuse_port = False
    daemon_threads = True

    def __init__(self, config: Config, port: int) -> None:
        self.config = config
        super().__init__((HOST, port), _Handler)

    def server_bind(self) -> None:
        # HTTPServer.server_bind calls socket.getfqdn, a name lookup.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = port

    @property
    def url(self) -> str:
        return f"http://{HOST}:{self.server_address[1]}/"

    def handle_error(self, request: object, client_address: object) -> None:
        # A browser that leaves is no error; anything else keeps the default report.
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)  # type: ignore[arg-type]


class _Handler(BaseHTTPRequestHandler):
    timeout = 10

    def handle(self) -> None:
        try:
            super().handle()
        except ConnectionError:
            self.close_connection = True

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Nothing is logged."""

    def _serve(self) -> None:
        server = self.server
        assert isinstance(server, DashboardServer)
        response = respond(
            server.config,
            self.command,
            self.path,
            self.headers.get("Host"),
            server.server_address[1],
        )
        self.send_response(response.status)
        self.send_header("Content-Type", response.content_type)
        self.send_header("Content-Length", str(len(response.body)))
        for name, value in response.headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(response.body)

    do_GET = _serve
    do_HEAD = _serve
    do_POST = _serve
    do_PUT = _serve
    do_PATCH = _serve
    do_DELETE = _serve
    do_OPTIONS = _serve
