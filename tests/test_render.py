"""Rendering cases (§7.1 [Rendering] (1)-(9)) on data models built in memory."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from delta_tui import FollowEvent, MilestoneRollup, ProjectInfo

from dlwebui import render
from dlwebui.render import (
    BUILD_COLUMNS,
    FEED_COLUMNS,
    PHASE_NAMES,
    ROLLUP_COLUMNS,
    build_rows,
    build_url,
    cell_row,
    feed_rows,
    message_row,
    page,
    rollup_rows,
)

UTC = timezone.utc


def _project(name: str, milestones: int, status: str) -> ProjectInfo:
    return ProjectInfo(name=name, path=Path("/x") / name, milestones=milestones,
                       latest_status=status, modified=0.0)


def _rollup(index: int = 1, status: str = "", activity: str = "",
            duration_s: float | None = 1.0,
            times: tuple[float | None, ...] = (1.0, 2.0, 3.0, 4.0, 5.0)) -> MilestoneRollup:
    p1_llm, p1_test, p2_llm, p2_test, other = times
    return MilestoneRollup(
        index=index, status=status, duration_s=duration_s, tool_calls=7, errors=2,
        phases=2, phase1_s=None, phase2_s=None, p1_llm_s=p1_llm, p1_test_s=p1_test,
        p2_llm_s=p2_llm, p2_test_s=p2_test, other_s=other, activity=activity)


def _event(kind: str, label: object = "", milestone: int | None = 1,
           phase: int | None = None, is_error: bool = False,
           ts: datetime | None = None) -> FollowEvent:
    return FollowEvent(kind=kind, ts=ts or datetime(2026, 1, 1, 9, 5, 7, tzinfo=UTC),
                       milestone=milestone, label=label,  # type: ignore[arg-type]
                       phase=phase, is_error=is_error)


def _rows(markup: str) -> list[str]:
    return markup.splitlines(keepends=True)


def _cells(row: str) -> list[str]:
    inner = row.removeprefix("<tr>").split("</tr>")[0] if row.startswith("<tr>") \
        else row.split(">", 1)[1].split("</tr>")[0]
    return [c.split("</td>")[0] for c in inner.split("<td>")[1:]]


def _build_page(**overrides: object) -> str:
    args: dict[str, object] = dict(
        view="builds", heading="Builds in x", columns=BUILD_COLUMNS, rows="",
        rows_url="/api/builds", refresh_interval=1.0)
    args.update(overrides)
    return page(**args)  # type: ignore[arg-type]


class TestConstants:
    def test_constants_verbatim(self) -> None:
        assert PHASE_NAMES == {1: "Implement", 2: "Retrospective"}
        assert BUILD_COLUMNS == ("Project", "Milestones", "Status")
        assert ROLLUP_COLUMNS == ("M#", "Status", "Duration", "Tools", "Errors",
                                  "P1 LLM", "P1 Test", "P2 LLM", "P2 Test", "Other")
        assert FEED_COLUMNS == ("Time", "M#", "Event")

    def test_phase_names_defined_locally(self) -> None:
        source = Path(render.__file__).read_text(encoding="utf-8")
        assert "delta_tui.app" not in source
        assert "PHASE_NAMES =" in source


class TestCellRow:
    def test_escaping_and_link(self) -> None:
        assert cell_row(("<b>", 'a & "b"')) == (
            "<tr><td>&lt;b&gt;</td><td>a &amp; &quot;b&quot;</td></tr>\n")
        assert cell_row(("x", "y"), "open", "/builds/x") == (
            '<tr class="open"><td><a href="/builds/x">x</a></td><td>y</td></tr>\n')

    def test_href_is_escaped_and_wraps_only_first_cell(self) -> None:
        row = cell_row(("<x>", "y"), href='/a"b')
        assert row == '<tr><td><a href="/a&quot;b">&lt;x&gt;</a></td><td>y</td></tr>\n'


class TestMessageRow:
    def test_message_in_column(self) -> None:
        assert message_row("m", 1, 3) == (
            '<tr class="message"><td>-</td><td>m</td><td>-</td></tr>\n')

    def test_message_is_escaped(self) -> None:
        assert "&lt;i&gt;" in message_row("<i>", 0, 2)


class TestBuildUrl:
    def test_encoding(self) -> None:
        assert build_url("alpha") == "/builds/alpha"
        assert build_url("a b") == "/builds/a%20b"
        assert build_url("a/b") == "/builds/a%2Fb"
        assert build_url("#?%") == "/builds/%23%3F%25"
        assert build_url(os.fsdecode(b"\xff")) == "/builds/%FF"

    def test_non_ascii_is_utf8_bytes(self) -> None:
        assert build_url("é") == "/builds/%C3%A9"


class TestBuildRows:
    def test_statuses_classes_and_links(self) -> None:
        projects = [_project("a b", 2, "complete"), _project("b", 1, ""),
                    _project("c", 0, "")]
        rows = _rows(build_rows(projects))
        assert len(rows) == 3
        assert rows[0] == ('<tr><td><a href="/builds/a%20b">a b</a></td>'
                           '<td>2</td><td>complete</td></tr>\n')
        assert rows[1] == ('<tr class="open"><td><a href="/builds/b">b</a></td>'
                           '<td>1</td><td>(open)</td></tr>\n')
        assert rows[2] == ('<tr><td><a href="/builds/c">c</a></td>'
                           '<td>0</td><td>(none)</td></tr>\n')

    def test_empty_list(self) -> None:
        assert build_rows([]) == ""


class TestRollupRows:
    def test_status_fallback_and_open_class(self) -> None:
        rows = _rows(rollup_rows([
            _rollup(1, status="complete"),
            _rollup(2, status="", activity="P1 Test"),
            _rollup(3, status="", activity=""),
        ]))
        assert [_cells(r)[1] for r in rows] == ["complete", "P1 Test", "(open)"]
        assert not rows[0].startswith("<tr class=")
        assert rows[1].startswith('<tr class="open">')
        assert rows[2].startswith('<tr class="open">')

    def test_time_formatting(self) -> None:
        row = rollup_rows([_rollup(
            4, status="complete", duration_s=42.5,
            times=(0.4, 12.0, None, None, 99.6))])
        cells = _cells(row)
        assert cells[0] == "4"
        assert cells[2:] == ["42.5s", "7", "2", "0s", "12s", "-", "-", "100s"]
        assert len(cells) == 10

    def test_none_duration(self) -> None:
        assert _cells(rollup_rows([_rollup(duration_s=None)]))[2] == "-"


class TestFeedRows:
    def test_each_kind(self) -> None:
        events = [
            _event("milestone_start"),
            _event("milestone_end", "failed"),
            _event("tool", "Read"),
            _event("tool", "Read", is_error=True),
            _event("write", "a.py, b.py"),
            _event("prompt", phase=1),
            _event("prompt", phase=2),
            _event("prompt", phase=3),
            _event("stop"),
        ]
        rows = _rows(feed_rows(events))
        assert [_cells(r)[2] for r in rows] == [
            "▶ START", "◼ END (failed)", "· Read", "✗ Read", "✎ a.py, b.py",
            "↓ Phase 1 · Implement", "↓ Phase 2 · Retrospective", "↓ Phase 3", "stop"]
        assert [r.startswith('<tr class="error">') for r in rows] == [
            False, False, False, True, False, False, False, False, False]
        assert all(r.startswith("<tr><td>09:05:07</td><td>M1</td>") or "error" in r
                   for r in rows)

    def test_milestone_cell(self) -> None:
        rows = _rows(feed_rows([_event("stop", milestone=None),
                                _event("stop", milestone=2)]))
        assert _cells(rows[0])[1] == "-"
        assert _cells(rows[1])[1] == "M2"

    def test_timestamp_keeps_its_offset(self) -> None:
        ts = datetime(2026, 1, 1, 12, 0, 30, tzinfo=timezone(timedelta(hours=2)))
        assert _cells(feed_rows([_event("stop", ts=ts)]))[0] == "12:00:30"

    def test_non_string_label(self) -> None:
        assert _cells(feed_rows([_event("tool", 5)]))[2] == "· 5"

    def test_label_is_escaped(self) -> None:
        assert "&lt;x&gt;" in feed_rows([_event("tool", "<x>")])


class TestPageBuilds:
    def test_exact_markup(self) -> None:
        rows = cell_row(("a", "1", "complete"), href="/builds/a")
        expected = (
            "<!doctype html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            "<title>Builds in x · dlwebui</title>\n"
            '<link rel="icon" href="data:,">\n'
            '<link rel="stylesheet" href="/static/style.css">\n'
            '<script src="/static/app.js" defer></script>\n'
            "</head>\n"
            '<body data-view="builds" data-rows-url="/api/builds" '
            'data-refresh-interval="1">\n'
            "<header>\n"
            "<h1>Builds in x</h1>\n"
            "<nav></nav>\n"
            '<p id="keys">↑ ↓ select · Enter open · r refresh</p>\n'
            '<p id="notice" hidden></p>\n'
            "</header>\n"
            "<main>\n"
            "<table>\n"
            "<thead><tr><th>Project</th><th>Milestones</th><th>Status</th></tr></thead>\n"
            '<tbody id="rows">\n'
            f"{rows}</tbody>\n"
            "</table>\n"
            "</main>\n"
            "</body>\n"
            "</html>\n"
        )
        assert _build_page(rows=rows) == expected

    def test_rows_are_not_escaped(self) -> None:
        assert "<tr><td>x</td></tr>\n</tbody>" in _build_page(rows="<tr><td>x</td></tr>\n")


class TestPageLinksAndState:
    def test_rollup_with_both_links(self) -> None:
        out = _build_page(view="rollup", columns=ROLLUP_COLUMNS,
                          back_url="/", feed_url="/builds/x/feed")
        assert ('<nav><a id="back" href="/">Back</a>'
                '<a id="feed" href="/builds/x/feed">Feed</a></nav>') in out
        assert '<p id="keys">f feed · Esc back · r refresh</p>' in out
        assert 'data-view="rollup"' in out

    def test_feed_link_alone(self) -> None:
        out = _build_page(view="rollup", feed_url="/f")
        assert 'id="back"' not in out
        assert '<nav><a id="feed" href="/f">Feed</a></nav>' in out
        assert '<p id="keys">f feed · r refresh</p>' in out

    def test_feed_view_state(self) -> None:
        out = _build_page(view="feed", columns=FEED_COLUMNS, back_url="/b",
                          seen=15, failing=True)
        assert '<tbody id="rows" data-seen="15" data-failing="1">' in out
        assert '<p id="keys">Esc back · r refresh</p>' in out
        out = _build_page(view="feed", back_url="/b", seen=15, failing=False)
        assert '<tbody id="rows" data-seen="15" data-failing="0">' in out

    def test_seen_zero_still_gives_state(self) -> None:
        assert '<tbody id="rows" data-seen="0" data-failing="0">' in _build_page(seen=0)

    def test_intervals(self) -> None:
        assert 'data-refresh-interval="0.5"' in _build_page(refresh_interval=0.5)
        assert 'data-refresh-interval="0"' in _build_page(refresh_interval=0.0)


class TestPageEscaping:
    def test_heading_injection(self) -> None:
        payload = "</title><script>x</script>"
        out = _build_page(heading=payload)
        escaped = "&lt;/title&gt;&lt;script&gt;x&lt;/script&gt;"
        assert payload not in out
        assert f"<title>{escaped} · dlwebui</title>" in out
        assert f"<h1>{escaped}</h1>" in out

    def test_rows_url_quote_cannot_end_attribute(self) -> None:
        out = _build_page(rows_url='/a"b')
        assert 'data-rows-url="/a&quot;b"' in out
        assert 'data-rows-url="/a"' not in out

    def test_link_urls_and_columns_escaped(self) -> None:
        out = _build_page(back_url='/b"x', feed_url="/f<", columns=("<c>",))
        assert 'href="/b&quot;x"' in out
        assert 'href="/f&lt;"' in out
        assert "<th>&lt;c&gt;</th>" in out
