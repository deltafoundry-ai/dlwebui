"""The ``dlwebui`` command: option parsing, the serving line and the process lifecycle."""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from dlwebui.app import Config
from dlwebui.server import HOST, DashboardServer

_INTERVAL_MESSAGE = "must be 0 or from 0.2 to 3600"
_PORT_MESSAGE = "must be 0 or from 1024 to 65535"


def interval_seconds(text: str) -> float:
    """A refresh interval: ``0`` or a number from 0.2 to 3600."""
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError(_INTERVAL_MESSAGE) from None
    if math.isnan(value) or not (value == 0 or 0.2 <= value <= 3600):
        raise argparse.ArgumentTypeError(_INTERVAL_MESSAGE)
    return value


def port_number(text: str) -> int:
    """A port: ``0`` or an integer from 1024 to 65535."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(_PORT_MESSAGE) from None
    if not (value == 0 or 1024 <= value <= 65535):
        raise argparse.ArgumentTypeError(_PORT_MESSAGE)
    return value


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="dlwebui")
    parser.add_argument("--root", type=str, default=".",
                        help="directory of projects to browse (default: .)")
    parser.add_argument("--project", type=str, default=None,
                        help="open this project's rollup directly (default: browse)")
    parser.add_argument("--thread", type=str, default=None,
                        help="named thread stream, with --project")
    parser.add_argument("--refresh-interval", type=interval_seconds, default=1.0,
                        help="seconds between automatic reloads; 0 disables (default: 1.0)")
    parser.add_argument("--port", type=port_number, default=8765,
                        help="port to serve on 127.0.0.1; 0 picks a free one (default: 8765)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_arguments(argv)
    config = Config(
        root=Path(args.root),
        project=Path(args.project) if args.project is not None else None,
        thread=args.thread,
        refresh_interval=args.refresh_interval,
    )
    try:
        server = DashboardServer(config, args.port)
    except OSError as exc:
        reason = exc.strerror or str(exc)
        print(f"dlwebui: cannot serve on {HOST}:{args.port}: {reason}", file=sys.stderr)
        return 1
    try:
        print(f"dlwebui: serving {server.url} (Ctrl+C to stop)", flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
