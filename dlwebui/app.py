"""The application layer of dlwebui: one request in, one ``Response`` out.

No socket is opened and no file is written here. Build data is read only
through ``delta_tui``'s ``list_projects``, ``load_rollup`` and ``load_feed``,
and every page is made by ``dlwebui.render``.
"""

from __future__ import annotations

import os
import re
import urllib.parse
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from delta_tui import list_projects, load_feed, load_rollup

from dlwebui.render import (
    BUILD_COLUMNS,
    FEED_COLUMNS,
    ROLLUP_COLUMNS,
    build_rows,
    build_url,
    feed_rows,
    message_row,
    page,
    rollup_rows,
)

HTML_TYPE = "text/html; charset=utf-8"
TEXT_TYPE = "text/plain; charset=utf-8"

BASE_HEADERS: tuple[tuple[str, str], ...] = (
    ("Cache-Control", "no-store"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    (
        "Content-Security-Policy",
        "default-src 'none'; script-src 'self'; style-src 'self'; "
        "connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'",
    ),
)

_STATIC_DIR = Path(__file__).resolve().parent / "static"
# The only static files there are: request paths are keys of this table, never file names.
_STATIC_ROUTES: dict[str, tuple[str, str]] = {
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
}

_SEEN_PATTERN = re.compile(r"[0-9]{1,9}")
_BUILD_SUFFIXES = {
    "": "rollup",
    "/rows": "rollup_rows",
    "/feed": "feed",
    "/feed/rows": "feed_rows",
}
_PROJECT_PATHS = {
    "/": "rollup",
    "/rows": "rollup_rows",
    "/feed": "feed",
    "/feed/rows": "feed_rows",
}


@dataclass(frozen=True)
class Config:
    root: Path
    project: Path | None = None
    thread: str | None = None
    refresh_interval: float = 1.0


@dataclass(frozen=True)
class Response:
    status: int
    content_type: str
    body: bytes
    headers: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FeedUpdate:
    rows: str
    seen: int
    failing: bool


def _response(status: int, content_type: str, text: str,
              extra: tuple[tuple[str, str], ...] = ()) -> Response:
    return Response(status, content_type, text.encode("utf-8", errors="replace"),
                    BASE_HEADERS + extra)


def _plain(status: int, text: str,
           extra: tuple[tuple[str, str], ...] = ()) -> Response:
    return _response(status, TEXT_TYPE, text, extra)


def _html(text: str, extra: tuple[tuple[str, str], ...] = ()) -> Response:
    return _response(200, HTML_TYPE, text, extra)


def resolve_build(root: Path, name: str) -> Path | None:
    """``root / name`` as joined, when it holds a ``.claude/`` directory, else ``None``."""
    if not name or name in (".", "..") or "/" in name or "\0" in name:
        return None
    candidate = root / name
    try:
        if (candidate / ".claude").is_dir():
            return candidate
    except (OSError, ValueError):
        return None
    return None


def feed_update(build: Path, thread: str | None, seen: int, failing: bool) -> FeedUpdate:
    """The feed rows past the first ``seen`` events, and the state to send next."""
    try:
        events = load_feed(build, thread)
    except OSError as exc:
        rows = "" if failing else message_row(str(exc), 2, 3)
        return FeedUpdate(rows, seen, True)
    return FeedUpdate(feed_rows(events[seen:]), max(seen, len(events)), False)


def _project_name(project: Path) -> str:
    try:
        name = project.resolve().name
    except (OSError, RuntimeError):
        name = ""
    return name or str(project)


def _builds(config: Config, rows_only: bool) -> Response:
    root = config.root
    try:
        projects = list_projects(root)
    except OSError:
        rows = message_row(f"(cannot list {root})", 0, 3)
    else:
        if projects:
            rows = build_rows(projects)
        else:
            rows = message_row(f"(no projects under {root})", 0, 3)
    if rows_only:
        return _html(rows)
    return _html(page(
        view="builds", heading=f"Builds in {root}", columns=BUILD_COLUMNS, rows=rows,
        rows_url="/rows", refresh_interval=config.refresh_interval,
    ))


def _query_params(query: str) -> dict[str, str]:
    """The first value of each key of ``query``, blank values kept."""
    params: dict[str, str] = {}
    for key, value in urllib.parse.parse_qsl(query, keep_blank_values=True):
        params.setdefault(key, value)
    return params


def _feed_state(query: str) -> tuple[int, bool] | None:
    params = _query_params(query)
    seen_text = params.get("seen", "0")
    if _SEEN_PATTERN.fullmatch(seen_text) is None:
        return None
    failing_text = params.get("failing", "0")
    if failing_text not in ("0", "1"):
        return None
    return int(seen_text), failing_text == "1"


def _build_view(config: Config, view: str, build: Path, name: str,
                prefix: str, query: str) -> Response:
    """Answer one build route; ``prefix`` is ``""`` in project mode, else the build's URL."""
    thread = config.thread if config.project is not None else None
    back_url = None if config.project is not None else "/"
    interval = config.refresh_interval
    if view == "rollup_rows" or view == "rollup":
        now = datetime.now(timezone.utc)
        try:
            rows = rollup_rows(load_rollup(build, thread, now=now))
        except OSError as exc:
            rows = message_row(str(exc), 1, 10)
        if view == "rollup_rows":
            return _html(rows)
        return _html(page(
            view="rollup", heading=name, columns=ROLLUP_COLUMNS, rows=rows,
            rows_url=prefix + "/rows", refresh_interval=interval,
            back_url=back_url, feed_url=prefix + "/feed",
        ))
    if view == "feed":
        update = feed_update(build, thread, 0, False)
        return _html(page(
            view="feed", heading=f"{name} · feed", columns=FEED_COLUMNS,
            rows=update.rows, rows_url=prefix + "/feed/rows",
            refresh_interval=interval, back_url=prefix or "/",
            seen=update.seen, failing=update.failing,
        ))
    state = _feed_state(query)
    if state is None:
        return _plain(400, "Bad request\n")
    update = feed_update(build, thread, state[0], state[1])
    return _html(update.rows, (
        ("Dlwebui-Seen", str(update.seen)),
        ("Dlwebui-Failing", "1" if update.failing else "0"),
    ))


def respond(config: Config, method: str, target: str, host: str | None,
            port: int) -> Response:
    """Turn one request into one response: host, then method, then route."""
    if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
        return _plain(403, "Forbidden host\n")
    if method not in ("GET", "HEAD"):
        return _plain(405, "Method not allowed\n", (("Allow", "GET, HEAD"),))
    path, _, query = target.partition("?")

    static = _STATIC_ROUTES.get(path)
    if static is not None:
        filename, content_type = static
        return Response(200, content_type, (_STATIC_DIR / filename).read_bytes(),
                        BASE_HEADERS)

    if config.project is not None:
        view = _PROJECT_PATHS.get(path)
        if view is None:
            return _plain(404, "Not found\n")
        project = config.project
        return _build_view(config, view, project, _project_name(project), "", query)

    if path == "/":
        return _builds(config, False)
    if path == "/rows":
        return _builds(config, True)
    if not path.startswith("/builds/"):
        return _plain(404, "Not found\n")
    segment, slash, rest = path[len("/builds/"):].partition("/")
    view = _BUILD_SUFFIXES.get(slash + rest)
    if not segment or view is None:
        return _plain(404, "Not found\n")
    name = os.fsdecode(urllib.parse.unquote_to_bytes(segment))
    build = resolve_build(config.root, name)
    if build is None:
        return _plain(404, f"No such build: {name}\n")
    return _build_view(config, view, build, name, build_url(name), query)
