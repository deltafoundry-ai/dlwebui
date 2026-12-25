"""Application cases (§7.1 [Application] (10)-(25), (44)); no test opens a port."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from dlwebui import app
from dlwebui.app import Config, FeedUpdate, Response, feed_update, resolve_build, respond

FX = Path(__file__).resolve().parent / "fixtures" / "sample_root"
HOST = "127.0.0.1:8765"
PORT = 8765

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
       "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def get(target: str, root: Path = FX, **config: object) -> Response:
    return respond(Config(root, **config), "GET", target, HOST, PORT)  # type: ignore[arg-type]


def body(response: Response) -> str:
    return response.body.decode("utf-8")


def header(response: Response, name: str) -> str | None:
    values = [v for k, v in response.headers if k == name]
    return values[0] if values else None


def tbody(text: str) -> str:
    match = re.search(r'<tbody id="rows"[^>]*>\n(.*)</tbody>', text, re.S)
    assert match
    return match.group(1)


def rows_of(text: str) -> list[str]:
    return re.findall(r"<tr[^>]*>.*?</tr>\n", text)


def cells(row: str) -> list[str]:
    return [html.unescape(re.sub(r"<[^>]+>", "", c))
            for c in re.findall(r"<td>(.*?)</td>", row)]


def copy_fx(tmp_path: Path) -> Path:
    dest = tmp_path / "root"
    shutil.copytree(FX, dest)
    return dest


def write_lines(path: Path, records: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


# (10)
class TestHost:
    @pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765"])
    def test_allowed(self, host: str) -> None:
        assert respond(Config(FX), "GET", "/", host, PORT).status == 200

    @pytest.mark.parametrize(
        "host", ["evil.example", "evil.example:8765", "127.0.0.1", "127.0.0.1:9999", None])
    def test_refused(self, host: str | None) -> None:
        response = respond(Config(FX), "GET", "/", host, PORT)
        assert response.status == 403
        assert response.body == b"Forbidden host\n"


# (11)
class TestMethod:
    @pytest.mark.parametrize("target", ["/", "/nope"])
    def test_post_is_405(self, target: str) -> None:
        response = respond(Config(FX), "POST", target, HOST, PORT)
        assert response.status == 405
        assert response.body == b"Method not allowed\n"
        assert ("Allow", "GET, HEAD") in response.headers

    def test_head_equals_get(self) -> None:
        config = Config(FX)
        for target in ("/", "/rows", "/builds/alpha", "/builds/alpha/feed/rows"):
            head = respond(config, "HEAD", target, HOST, PORT)
            assert head == respond(config, "GET", target, HOST, PORT)
            assert head.body

    def test_host_checked_before_method(self) -> None:
        assert respond(Config(FX), "POST", "/", "evil.example", PORT).status == 403


# (12)
class TestHeaders:
    def test_every_status(self) -> None:
        config = Config(FX)
        responses = {
            200: get("/"),
            400: get("/builds/alpha/feed/rows?seen=x"),
            403: respond(config, "GET", "/", "evil.example", PORT),
            404: get("/nope"),
            405: respond(config, "POST", "/", HOST, PORT),
        }
        for status, response in responses.items():
            assert response.status == status
            assert header(response, "Cache-Control") == "no-store"
            assert header(response, "X-Content-Type-Options") == "nosniff"
            assert header(response, "Referrer-Policy") == "no-referrer"
            assert header(response, "Content-Security-Policy") == CSP
            expected = "text/html; charset=utf-8" if status == 200 else "text/plain; charset=utf-8"
            assert response.content_type == expected

    def test_base_headers_come_first(self) -> None:
        response = get("/builds/alpha/feed/rows")
        names = [k for k, _ in response.headers]
        assert names[:4] == ["Cache-Control", "X-Content-Type-Options",
                             "Referrer-Policy", "Content-Security-Policy"]
        assert names[4:] == ["Dlwebui-Seen", "Dlwebui-Failing"]


# (13)
class TestBuildsList:
    def _set_times(self, root: Path, first: str, second: str) -> None:
        for name, stamp in ((first, 2_000_000_000), (second, 1_000_000_000)):
            for stream in (root / name / ".claude").glob("*.jsonl"):
                os.utime(stream, (stamp, stamp))

    ALPHA = ('<tr><td><a href="/builds/alpha">alpha</a></td><td>2</td>'
             '<td>failed</td></tr>\n')
    BETA = ('<tr class="open"><td><a href="/builds/beta">beta</a></td><td>1</td>'
            '<td>(open)</td></tr>\n')

    def test_order_follows_stream_times(self, tmp_path: Path) -> None:
        root = copy_fx(tmp_path)
        self._set_times(root, "alpha", "beta")
        assert body(get("/rows", root)) == self.ALPHA + self.BETA
        self._set_times(root, "beta", "alpha")
        assert body(get("/rows", root)) == self.BETA + self.ALPHA

    def test_page_holds_rows(self, tmp_path: Path) -> None:
        root = copy_fx(tmp_path)
        self._set_times(root, "alpha", "beta")
        text = body(get("/", root))
        assert tbody(text) == self.ALPHA + self.BETA
        assert 'data-view="builds"' in text
        assert "notabuild" not in text


# (14)
class TestEmptyRoot:
    def test_empty(self, tmp_path: Path) -> None:
        for target in ("/rows", "/"):
            response = get(target, tmp_path)
            assert response.status == 200
            assert rows_of(body(response))[0].startswith('<tr class="message">')
            assert cells(rows_of(body(response))[0])[0] == f"(no projects under {tmp_path})"

    def test_missing(self, tmp_path: Path) -> None:
        root = tmp_path / "missing"
        response = get("/rows", root)
        assert response.status == 200
        assert response.body.decode() == app.message_row(f"(cannot list {root})", 0, 3)
        assert 'class="message"' in body(response)


# (15)
class TestRollup:
    def test_alpha_rows(self) -> None:
        rows = rows_of(body(get("/builds/alpha/rows")))
        assert [cells(r) for r in rows] == [
            ["1", "complete", "200.0s", "5", "1", "74s", "30s", "55s", "0s", "41s"],
            ["2", "failed", "60.5s", "0", "0", "-", "-", "-", "-", "60s"],
        ]

    def test_beta_rows(self) -> None:
        rows = rows_of(body(get("/builds/beta/rows")))
        assert len(rows) == 1
        assert rows[0].startswith('<tr class="open">')
        assert cells(rows[0]) == ["1", "(stale)", "-", "1", "0", "-", "-", "-", "-", "-"]

    def test_page(self) -> None:
        text = body(get("/builds/alpha"))
        assert re.findall(r"<th>(.*?)</th>", text) == [
            "M#", "Status", "Duration", "Tools", "Errors",
            "P1 LLM", "P1 Test", "P2 LLM", "P2 Test", "Other"]
        assert 'data-view="rollup"' in text
        assert '<a id="back" href="/">' in text


# (16)
class TestClock:
    def test_now_each_request(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        root = tmp_path / "root"
        before_test = datetime.now(timezone.utc)
        stamp = lambda dt: dt.strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
        write_lines(root / "b" / ".claude" / "t.jsonl", [
            {"event_type": "MILESTONE_START", "milestone_index": 1,
             "timestamp": stamp(before_test - timedelta(seconds=30))}])
        write_lines(root / "b" / ".claude" / "claude_code_events.jsonl", [
            {"type": "user_prompt_submit", "foreman_session": True, "session_id": "s",
             "timestamp": stamp(before_test - timedelta(seconds=20)),
             "prompt": "Implement all.\n\nThis invocation is Phase 1 (Implement) of the protocol.\n"}])
        seen: list[datetime] = []
        real = app.load_rollup

        def spy(build: Path, thread: str | None = None, now: datetime | None = None):
            assert now is not None
            seen.append(now)
            return real(build, thread, now=now)

        monkeypatch.setattr(app, "load_rollup", spy)
        low = datetime.now(timezone.utc)
        response = get("/builds/b/rows", root)
        high = datetime.now(timezone.utc)
        row = cells(rows_of(body(response))[0])
        assert row[1] == "P1 LLM"
        assert float(row[2].rstrip("s")) >= 30.0
        assert len(seen) == 1 and seen[0].tzinfo is not None
        assert low <= seen[0] <= high
        get("/builds/b/rows", root)
        assert len(seen) == 2 and seen[1] >= seen[0]


# (17)
class TestFeed:
    def test_rows(self) -> None:
        response = get("/builds/alpha/feed/rows")
        rows = rows_of(body(response))
        assert len(rows) == 15
        assert header(response, "Dlwebui-Seen") == "15"
        assert header(response, "Dlwebui-Failing") == "0"
        assert rows[5] == '<tr class="error"><td>10:00:56</td><td>M1</td><td>✗ Edit</td></tr>\n'
        assert rows[7] == ('<tr><td>10:01:01</td><td>M1</td>'
                           '<td>✎ &lt;b&gt;.txt, notes &amp; more.md</td></tr>\n')
        assert "Grep" not in body(response)

    def test_seen(self) -> None:
        assert len(rows_of(body(get("/builds/alpha/feed/rows?seen=13")))) == 2
        assert get("/builds/alpha/feed/rows?seen=15").body == b""
        response = get("/builds/alpha/feed/rows?seen=99")
        assert response.body == b""
        assert header(response, "Dlwebui-Seen") == "99"

    def test_page(self) -> None:
        text = body(get("/builds/alpha/feed"))
        assert re.findall(r"<th>(.*?)</th>", text) == ["Time", "M#", "Event"]
        assert 'data-view="feed"' in text
        assert 'data-seen="15" data-failing="0"' in text
        assert "alpha · feed" in text


# (18)
class TestFailureRun:
    def test_one_row_per_run(self, tmp_path: Path) -> None:
        root = tmp_path / "root"
        (root / "b" / ".claude").mkdir(parents=True)
        page_text = body(get("/builds/b/feed", root))
        assert len(rows_of(page_text)) == 1
        assert 'class="message"' in page_text
        assert 'data-seen="0" data-failing="1"' in page_text

        again = get("/builds/b/feed/rows?seen=0&failing=1", root)
        assert again.body == b""
        assert header(again, "Dlwebui-Failing") == "1"

        stream = root / "b" / ".claude" / "t.jsonl"
        write_lines(stream, [{"event_type": "MILESTONE_START", "milestone_index": 1,
                              "timestamp": "2026-08-01T10:00:00Z"}])
        back = get("/builds/b/feed/rows?seen=0&failing=1", root)
        assert len(rows_of(body(back))) == 1
        assert header(back, "Dlwebui-Failing") == "0"

        stream.unlink()
        gone = get("/builds/b/feed/rows?seen=1&failing=0", root)
        assert len(rows_of(body(gone))) == 1
        assert header(gone, "Dlwebui-Seen") == "1"
        assert header(gone, "Dlwebui-Failing") == "1"

        rollup = get("/builds/b/rows", root)
        assert rollup.status == 200
        rows = rows_of(body(rollup))
        assert len(rows) == 1 and rows[0].startswith('<tr class="message">')
        assert "No lifecycle candidate found" in cells(rows[0])[1]

    def test_feed_update_state(self, tmp_path: Path) -> None:
        (tmp_path / ".claude").mkdir()
        first = feed_update(tmp_path, None, 4, False)
        assert first.failing and first.seen == 4 and first.rows
        second = feed_update(tmp_path, None, 4, True)
        assert second == FeedUpdate("", 4, True)

    def test_seen_never_decreases(self) -> None:
        build = FX / "alpha"
        assert feed_update(build, None, 99, False).seen == 99
        assert feed_update(build, None, 0, False).seen == 15


# (19)
@pytest.mark.parametrize("query", [
    "seen=x", "seen=-1", "seen=1234567890", "seen=%D9%A1", "seen=", "failing=2", "failing="])
def test_bad_query(query: str) -> None:
    response = get(f"/builds/alpha/feed/rows?{query}")
    assert response.status == 400
    assert response.body == b"Bad request\n"


def test_good_query_edges() -> None:
    assert get("/builds/alpha/feed/rows?seen=123456789").status == 200
    assert get("/builds/alpha/feed/rows?seen=007&failing=1").status == 200
    assert get("/builds/alpha/feed/rows?other=zzz").status == 200


# (20)
class TestResolve:
    def test_names(self) -> None:
        assert resolve_build(FX, "alpha") == FX / "alpha"
        for name in ("notabuild", "missing", "", ".", "..", "alpha/../beta", "a\0b"):
            assert resolve_build(FX, name) is None

    def test_claude_is_file(self, tmp_path: Path) -> None:
        (tmp_path / "x").mkdir()
        (tmp_path / "x" / ".claude").write_text("nope")
        assert resolve_build(tmp_path, "x") is None

    def test_relative_root(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
        shutil.copytree(FX, tmp_path / "r")
        monkeypatch.chdir(tmp_path)
        found = resolve_build(Path("r"), "alpha")
        assert found == Path("r") / "alpha"
        assert not found.is_absolute()

    def test_traversal_routes(self, tmp_path: Path) -> None:
        root = tmp_path / "r"
        root.mkdir()
        (tmp_path / "outside" / ".claude").mkdir(parents=True)
        for target in ("/builds/..%2Foutside", "/builds/%2e%2e", "/builds/%2Fetc"):
            assert get(target, root).status == 404
        for name in ("..%2Foutside", "missing"):
            for suffix in ("/rows", "/feed", "/feed/rows"):
                assert get(f"/builds/{name}{suffix}", root).status == 404
        missing = get("/builds/missing", root)
        assert missing.status == 404 and missing.body == b"No such build: missing\n"

    def test_split_before_decode(self) -> None:
        response = get("/builds/alpha%2Frows")
        assert response.status == 404
        assert response.body == b"No such build: alpha/rows\n"

    def test_root_with_claude(self, tmp_path: Path) -> None:
        root = tmp_path / "root"
        (root / ".claude").mkdir(parents=True)
        (tmp_path / ".claude").mkdir()
        for name in ("", ".", ".."):
            assert resolve_build(root, name) is None
        for target in ("/builds/%2e", "/builds/%2e%2e"):
            assert get(target, root).status == 404


# (21)
class TestSpecialNames:
    NAME = "a b <i>#?%41"

    def _root(self, tmp_path: Path) -> Path:
        root = copy_fx(tmp_path)
        shutil.copytree(root / "alpha", root / self.NAME)
        return root

    def _href(self, text: str, anchor: str) -> str:
        match = re.search(rf'<a (?:id="{anchor}" )?href="([^"]*)"', text)
        assert match
        return html.unescape(match.group(1))

    def test_links(self, tmp_path: Path) -> None:
        root = self._root(tmp_path)
        listing = body(get("/rows", root))
        link = next(html.unescape(h) for h in re.findall(r'href="([^"]*)"', listing)
                    if urllib.parse.unquote(html.unescape(h)).endswith(self.NAME))
        response = get(link, root)
        assert response.status == 200
        assert "<i>" not in body(response)
        text = body(response)
        assert re.search(r'data-rows-url="([^"]*)"', text)
        rows_url = html.unescape(re.search(r'data-rows-url="([^"]*)"', text).group(1))
        feed_link = self._href(text, "feed")
        assert rows_url == link + "/rows"
        assert feed_link == link + "/feed"
        for url in (rows_url, feed_link):
            assert get(url, root).status == 200
        feed_text = body(get(feed_link, root))
        feed_rows_url = html.unescape(re.search(r'data-rows-url="([^"]*)"', feed_text).group(1))
        assert feed_rows_url == link + "/feed/rows"
        assert self._href(feed_text, "back") == link
        assert get(feed_rows_url, root).status == 200
        assert get(link, root).status == 200


# (22)
class TestProjectMode:
    def _get(self, target: str, project: Path = FX / "alpha", **kw: object) -> Response:
        return respond(Config(FX, project, **kw), "GET", target, HOST, PORT)  # type: ignore[arg-type]

    def test_pages(self) -> None:
        text = body(self._get("/"))
        assert "<h1>alpha</h1>" in text
        assert 'id="back"' not in text
        assert '<a id="feed" href="/feed">' in text
        feed = body(self._get("/feed"))
        assert '<a id="back" href="/">' in feed
        assert 'data-rows-url="/feed/rows"' in feed
        assert self._get("/rows").body == get("/builds/alpha/rows").body
        assert self._get("/feed/rows").body == get("/builds/alpha/feed/rows").body
        assert self._get("/builds/alpha").status == 404
        assert self._get("/builds/alpha").body == b"Not found\n"

    def test_builds_routes_absent(self) -> None:
        assert self._get("/rows/").status == 404
        assert self._get("//").status == 404

    def test_thread(self, tmp_path: Path) -> None:
        proj = tmp_path / "p"
        old, new = proj / ".claude" / "old.jsonl", proj / ".claude" / "new.jsonl"
        write_lines(old, [{"event_type": "MILESTONE_START", "milestone_index": 1,
                           "timestamp": "2026-08-01T10:00:00Z"}])
        write_lines(new, [{"event_type": "MILESTONE_START", "milestone_index": 7,
                           "timestamp": "2026-08-01T10:00:00Z"}])
        os.utime(old, (1_000_000_000, 1_000_000_000))
        os.utime(new, (2_000_000_000, 2_000_000_000))
        for target in ("/", "/rows", "/feed", "/feed/rows"):
            text = body(self._get(target, proj, thread="old"))
            assert ">1<" in text or "M1" in text
            assert "M7" not in text and "<td>7</td>" not in text
        assert "<td>7</td>" in body(self._get("/rows", proj))
        none = self._get("/rows", proj, thread="nothing")
        assert none.status == 200
        assert len(rows_of(body(none))) == 1 and 'class="message"' in body(none)

    def test_project_without_claude(self, tmp_path: Path) -> None:
        for target in ("/", "/rows", "/feed", "/feed/rows"):
            response = self._get(target, tmp_path)
            assert response.status == 200
            assert len(rows_of(body(response))) == 1
            assert 'class="message"' in body(response)

    def test_dot_project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        shutil.copytree(FX / "alpha", tmp_path / "alpha")
        monkeypatch.chdir(tmp_path / "alpha")
        assert "<h1>alpha</h1>" in body(self._get("/", Path(".")))

    def test_browse_ignores_thread(self) -> None:
        for suffix in ("", "/rows", "/feed", "/feed/rows"):
            target = f"/builds/alpha{suffix}"
            assert get(target, thread="nothing") == get(target)


# (23)
@pytest.mark.parametrize("target", [
    "//", "/rows/", "/builds", "/builds/", "/builds//rows", "/builds/alpha/",
    "/builds/alpha/x", "/nope", "http://127.0.0.1:8765/"])
def test_malformed_targets(target: str) -> None:
    response = get(target)
    assert response.status == 404
    assert response.body == b"Not found\n"


# (24)
def test_surrogate_status(tmp_path: Path) -> None:
    root = tmp_path / "root"
    write_lines(root / "b" / ".claude" / "t.jsonl", [
        {"event_type": "MILESTONE_START", "milestone_index": 1,
         "timestamp": "2026-08-01T10:00:00Z"}])
    stream = root / "b" / ".claude" / "t.jsonl"
    with stream.open("a", encoding="utf-8") as handle:
        handle.write('{"event_type": "MILESTONE_END", "milestone_index": 1, '
                     '"status": "\\ud800", "duration_seconds": 1.0, '
                     '"timestamp": "2026-08-01T10:00:09Z"}\n')
    for target in ("/builds/b/rows", "/builds/b", "/builds/b/feed", "/builds/b/feed/rows"):
        response = get(target, root)
        assert response.status == 200
        assert response.body.count(b"?") >= 1
        assert b"\xed" not in response.body


# (25)
def test_read_only(tmp_path: Path) -> None:
    root = copy_fx(tmp_path)

    def snapshot() -> dict[str, tuple[bytes | None, int]]:
        out = {}
        for path in sorted(root.rglob("*")):
            data = None if path.is_dir() else path.read_bytes()
            out[str(path)] = (data, path.stat().st_mtime_ns)
        return out

    before = snapshot()
    targets = ["/", "/rows", "/builds/alpha", "/builds/alpha/rows", "/builds/alpha/feed",
               "/builds/alpha/feed/rows", "/builds/missing", "/builds/beta/feed/rows?seen=1"]
    for target in targets:
        get(target, root)
    for target in ("/", "/rows", "/feed", "/feed/rows"):
        respond(Config(root, root / "alpha"), "GET", target, HOST, PORT)
    assert snapshot() == before


# (44)
def test_refresh_interval_propagates() -> None:
    for target in ("/", "/builds/alpha", "/builds/alpha/feed"):
        assert 'data-refresh-interval="7"' in body(get(target, refresh_interval=7.0))
    for target in ("/", "/feed"):
        response = respond(Config(FX, FX / "alpha", refresh_interval=7.0),
                           "GET", target, HOST, PORT)
        assert 'data-refresh-interval="7"' in body(response)


def test_no_tui_app_import() -> None:
    source = Path(app.__file__).read_text(encoding="utf-8")
    assert "delta_tui.app" not in source


STATIC_DIR = Path(app.__file__).resolve().parent / "static"
STATIC_FILES = {
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/style.css": ("style.css", "text/css; charset=utf-8"),
}


def mode_config(mode: str, **config: object) -> Config:
    if mode == "project":
        return Config(FX, FX / "alpha", **config)  # type: ignore[arg-type]
    return Config(FX, **config)  # type: ignore[arg-type]


# (38)
class TestStaticRoutes:
    @pytest.mark.parametrize("mode", ["browse", "project"])
    @pytest.mark.parametrize("path", sorted(STATIC_FILES))
    def test_served(self, mode: str, path: str) -> None:
        filename, content_type = STATIC_FILES[path]
        response = respond(mode_config(mode), "GET", path, HOST, PORT)
        assert response.status == 200
        assert response.content_type == content_type
        assert response.body == (STATIC_DIR / filename).read_bytes()
        assert response.body != b""

    @pytest.mark.parametrize("mode", ["browse", "project"])
    def test_four_headers(self, mode: str) -> None:
        response = respond(mode_config(mode), "GET", "/static/app.js", HOST, PORT)
        assert header(response, "Cache-Control") == "no-store"
        assert header(response, "X-Content-Type-Options") == "nosniff"
        assert header(response, "Referrer-Policy") == "no-referrer"
        assert header(response, "Content-Security-Policy") == CSP

    @pytest.mark.parametrize("path", sorted(STATIC_FILES))
    def test_host_checked_first(self, path: str) -> None:
        response = respond(Config(FX), "POST", path, "evil.example", PORT)
        assert response.status == 403
        assert response.body == b"Forbidden host\n"

    @pytest.mark.parametrize("mode", ["browse", "project"])
    def test_post_refused(self, mode: str) -> None:
        response = respond(mode_config(mode), "POST", "/static/app.js", HOST, PORT)
        assert response.status == 405
        assert response.body == b"Method not allowed\n"
        assert header(response, "Allow") == "GET, HEAD"

    @pytest.mark.parametrize("mode", ["browse", "project"])
    @pytest.mark.parametrize("path", sorted(STATIC_FILES))
    def test_head_equals_get(self, mode: str, path: str) -> None:
        config = mode_config(mode)
        head = respond(config, "HEAD", path, HOST, PORT)
        assert head == respond(config, "GET", path, HOST, PORT)
        assert head.body != b""

    @pytest.mark.parametrize("mode", ["browse", "project"])
    @pytest.mark.parametrize(
        "path",
        ["/static/", "/static", "/static/nope.js", "/static/../app.py",
         "/static/%2e%2e/app.py", "/static/app.js/", "/static/app.js/x",
         "/static//app.js", "/static/APP.JS", "/static/app.py"])
    def test_other_paths_absent(self, mode: str, path: str) -> None:
        response = respond(mode_config(mode), "GET", path, HOST, PORT)
        assert response.status == 404
        assert response.body == b"Not found\n"
        assert response.content_type == "text/plain; charset=utf-8"

    def test_query_does_not_change_route(self) -> None:
        response = get("/static/app.js?x=1")
        assert response.status == 200
        assert response.body == (STATIC_DIR / "app.js").read_bytes()


# (39)
class TestPagesReferenceOnlyStatic:
    PAGES = ("/", "/builds/alpha", "/builds/alpha/feed")

    @pytest.mark.parametrize("target", PAGES)
    def test_references(self, target: str) -> None:
        text = body(get(target))
        sources = re.findall(r'<script\b[^>]*\ssrc="([^"]*)"', text)
        sheets = re.findall(r'<link\b[^>]*rel="stylesheet"[^>]*href="([^"]*)"', text)
        assert sources == ["/static/app.js"]
        assert sheets == ["/static/style.css"]
        assert re.findall(r"<script\b[^>]*>", text) == ['<script src="/static/app.js" defer>']

    @pytest.mark.parametrize("target", PAGES)
    def test_nothing_inline(self, target: str) -> None:
        text = body(get(target))
        assert not re.search(r"<script\b(?![^>]*\ssrc=)", text)
        for script in re.findall(r"<script\b[^>]*>(.*?)</script>", text, re.S):
            assert script == ""
        assert "<style" not in text.lower()
        assert not re.search(r"<[a-zA-Z][^>]*\sstyle\s*=", text)
        assert not re.search(r"<[a-zA-Z][^>]*\son[a-z]+\s*=", text)

    def test_project_mode_pages(self) -> None:
        for target in ("/", "/feed"):
            text = body(respond(Config(FX, FX / "alpha"), "GET", target, HOST, PORT))
            assert re.findall(r'\ssrc="([^"]*)"', text) == ["/static/app.js"]
            assert re.findall(r'<link\b[^>]*rel="stylesheet"[^>]*href="([^"]*)"',
                              text) == ["/static/style.css"]
            assert "<style" not in text.lower()


# (40)
class TestStaticHygiene:
    @pytest.mark.parametrize("name", ["app.js", "style.css"])
    def test_no_external_references(self, name: str) -> None:
        text = (STATIC_DIR / name).read_text(encoding="utf-8").lower()
        for banned in ("http:", "https:", "@import", "url("):
            assert banned not in text

    def test_script_has_no_execution_primitives(self) -> None:
        text = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        for banned in ("eval(", "new Function", "document.write", "setInterval"):
            assert banned not in text

    def test_script_is_strict_and_plain(self) -> None:
        text = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        assert text.lstrip().startswith('"use strict";')
        assert not re.search(r"^\s*(import|export)\s", text, re.M)
        assert "setTimeout" in text

    def test_must_carry_strings(self) -> None:
        script = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        assert "Refresh failed: no answer from the server" in script
        assert "Refresh failed: HTTP " in script
        sheet = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
        assert "color-scheme: light dark" in sheet
