"""Command cases (§7.1 [Command] (32)-(37))."""

from __future__ import annotations

import argparse
import http.client
import os
import re
import signal
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

from dlwebui.cli import interval_seconds, main, parse_arguments, port_number
from dlwebui.server import DashboardServer

FX = Path(__file__).resolve().parent / "fixtures" / "sample_root"
SERVING = re.compile(r"dlwebui: serving (http://127\.0\.0\.1:(\d+)/) \(Ctrl\+C to stop\)\n")


@pytest.fixture
def no_color(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("PYTHON_COLORS", raising=False)


def test_defaults_and_help(no_color: None, capsys: pytest.CaptureFixture[str]) -> None:
    args = parse_arguments([])
    assert args.root == "."
    assert args.project is None
    assert args.thread is None
    assert args.refresh_interval == 1.0
    assert args.port == 8765
    with pytest.raises(SystemExit) as exc:
        parse_arguments(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert out.startswith("usage: dlwebui ")
    text = " ".join(out.split())
    for option, help_text in [
        ("--root", "directory of projects to browse (default: .)"),
        ("--project", "open this project's rollup directly (default: browse)"),
        ("--thread", "named thread stream, with --project"),
        ("--refresh-interval", "seconds between automatic reloads; 0 disables (default: 1.0)"),
        ("--port", "port to serve on 127.0.0.1; 0 picks a free one (default: 8765)"),
    ]:
        assert option in text
        assert help_text in text


def test_option_ranges(no_color: None, capsys: pytest.CaptureFixture[str]) -> None:
    for value in ("0", "1024", "65535"):
        assert parse_arguments(["--port", value]).port == int(value)
    for value in ("80", "1023", "65536", "-1", "x"):
        with pytest.raises(SystemExit) as exc:
            parse_arguments(["--port", value])
        assert exc.value.code == 2
    for value in ("0", "0.2", "3600"):
        assert parse_arguments(["--refresh-interval", value]).refresh_interval == float(value)
    for value in ("0.1", "3601", "-1", "nan", "inf", "x"):
        with pytest.raises(SystemExit) as exc:
            parse_arguments(["--refresh-interval", value])
        assert exc.value.code == 2
    capsys.readouterr()
    with pytest.raises(SystemExit):
        parse_arguments(["--port", "80"])
    assert capsys.readouterr().err.endswith(
        "argument --port: must be 0 or from 1024 to 65535\n")


def test_validators_raise_argument_type_error() -> None:
    with pytest.raises(argparse.ArgumentTypeError, match="must be 0 or from 0.2 to 3600"):
        interval_seconds("nan")
    with pytest.raises(argparse.ArgumentTypeError, match="must be 0 or from 1024 to 65535"):
        port_number("1.5")
    assert interval_seconds("0") == 0.0
    assert port_number("0") == 0


def test_main_serves_and_closes(monkeypatch: pytest.MonkeyPatch,
                                capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    servers: list[DashboardServer] = []

    def interrupt(self: DashboardServer, *args: object, **kwargs: object) -> None:
        servers.append(self)
        raise KeyboardInterrupt

    monkeypatch.setattr(DashboardServer, "serve_forever", interrupt)
    assert main(["--root", str(tmp_path), "--port", "0"]) == 0
    captured = capsys.readouterr()
    server = servers[0]
    assert SERVING.fullmatch(captured.out)
    assert captured.err == ""
    assert server.fileno() == -1
    assert server.config.root == Path(str(tmp_path))
    assert server.config.project is None
    assert server.config.thread is None
    assert server.config.refresh_interval == 1.0

    assert main(["--root", str(tmp_path), "--port", "0", "--project", "p", "--thread", "t",
                 "--refresh-interval", "0"]) == 0
    config = servers[1].config
    assert config.project == Path("p")
    assert config.thread == "t"
    assert config.refresh_interval == 0
    assert servers[1].fileno() == -1


def test_main_reports_occupied_port(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        port = holder.getsockname()[1]
        if port < 1024:  # pragma: no cover - the OS gave a low port
            pytest.skip("ephemeral port below 1024")
        assert main(["--root", str(tmp_path), "--port", str(port)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert re.fullmatch(
        rf"dlwebui: cannot serve on 127\.0\.0\.1:{port}: [^\n]+\n", captured.err)


def _child_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("FORCE_COLOR", "PYTHON_COLORS")}
    env["PYTHONUNBUFFERED"] = "1"
    return env


def test_child_process_serves_and_stops_on_sigint(tmp_path: Path) -> None:
    child = subprocess.Popen(
        [sys.executable, "-m", "dlwebui", "--root", str(FX), "--port", "0"],
        cwd=tmp_path, env=_child_env(), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL),
    )
    try:
        line = child.stdout.readline()  # type: ignore[union-attr]
        match = SERVING.fullmatch(line)
        assert match, line
        parsed = urlparse(match.group(1))
        conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=5)
        conn.request("GET", "/rows")
        resp = conn.getresponse()
        assert resp.status == 200
        resp.read()
        conn.close()
        child.send_signal(signal.SIGINT)
        out, err = child.communicate(timeout=5)
        assert child.returncode == 0
        assert err == ""
    finally:
        if child.poll() is None:
            child.kill()
            child.communicate(timeout=5)


def test_importing_cli_leaves_textual_unimported(tmp_path: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c",
         "import sys, dlwebui.cli; print('textual' in sys.modules)"],
        cwd=tmp_path, env=_child_env(), stdin=subprocess.DEVNULL,
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "False\n"
