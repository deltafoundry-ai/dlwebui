"""Pure HTML rendering for dlwebui: rows, links and the whole page document.

No file, clock or socket is touched here. Callers pass plain text; escaping
happens only in ``cell_row`` and ``page``.
"""

from __future__ import annotations

import html
import os
import urllib.parse
from collections.abc import Sequence

from delta_tui import FollowEvent, MilestoneRollup, ProjectInfo

PHASE_NAMES = {1: "Implement", 2: "Retrospective"}
BUILD_COLUMNS = ("Project", "Milestones", "Status")
ROLLUP_COLUMNS = ("M#", "Status", "Duration", "Tools", "Errors",
                  "P1 LLM", "P1 Test", "P2 LLM", "P2 Test", "Other")
FEED_COLUMNS = ("Time", "M#", "Event")


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def cell_row(cells: Sequence[str], css_class: str = "", href: str | None = None) -> str:
    """One table row; every cell's text, the class and the href are escaped."""
    parts: list[str] = []
    for index, text in enumerate(cells):
        shown = _esc(text)
        if index == 0 and href is not None:
            shown = f'<a href="{_esc(href)}">{shown}</a>'
        parts.append(f"<td>{shown}</td>")
    opening = f'<tr class="{_esc(css_class)}">' if css_class else "<tr>"
    return f"{opening}{''.join(parts)}</tr>\n"


def message_row(message: str, column: int, width: int) -> str:
    """A ``message`` row of ``width`` cells holding ``message`` at ``column``."""
    cells = ["-"] * width
    cells[column] = message
    return cell_row(cells, "message")


def build_url(name: str) -> str:
    """The URL path of one build; the name is percent-encoded from its bytes."""
    return "/builds/" + urllib.parse.quote(os.fsencode(name), safe="")


def build_rows(projects: list[ProjectInfo]) -> str:
    """One row per project: name (linked), milestone count, status."""
    out: list[str] = []
    for project in projects:
        css_class = ""
        if project.latest_status:
            status = project.latest_status
        elif project.milestones > 0:
            status = "(open)"
            css_class = "open"
        else:
            status = "(none)"
        out.append(cell_row(
            (project.name, str(project.milestones), status),
            css_class,
            build_url(project.name),
        ))
    return "".join(out)


def _seconds(value: float | None, spec: str) -> str:
    return "-" if value is None else f"{value:{spec}}s"


def rollup_rows(rollups: list[MilestoneRollup]) -> str:
    """One ten-cell row per milestone rollup."""
    out: list[str] = []
    for rollup in rollups:
        status = rollup.status or rollup.activity or "(open)"
        cells = (
            str(rollup.index),
            status,
            _seconds(rollup.duration_s, ".1f"),
            str(rollup.tool_calls),
            str(rollup.errors),
            _seconds(rollup.p1_llm_s, ".0f"),
            _seconds(rollup.p1_test_s, ".0f"),
            _seconds(rollup.p2_llm_s, ".0f"),
            _seconds(rollup.p2_test_s, ".0f"),
            _seconds(rollup.other_s, ".0f"),
        )
        out.append(cell_row(cells, "" if rollup.status else "open"))
    return "".join(out)


def _feed_text(event: FollowEvent) -> str:
    label = event.label if isinstance(event.label, str) else str(event.label)
    kind = event.kind
    if kind == "milestone_start":
        return "▶ START"
    if kind == "milestone_end":
        return f"◼ END ({label})"
    if kind == "tool":
        return f"✗ {label}" if event.is_error else f"· {label}"
    if kind == "write":
        return f"✎ {label}"
    if kind == "prompt":
        name = PHASE_NAMES.get(event.phase) if event.phase is not None else None
        if name:
            return f"↓ Phase {event.phase} · {name}"
        return f"↓ Phase {event.phase}"
    if kind == "stop":
        return "stop"
    return kind


def feed_rows(events: list[FollowEvent]) -> str:
    """One three-cell row per feed event."""
    out: list[str] = []
    for event in events:
        milestone = "-" if event.milestone is None else f"M{event.milestone}"
        out.append(cell_row(
            (f"{event.ts:%H:%M:%S}", milestone, _feed_text(event)),
            "error" if event.is_error else "",
        ))
    return "".join(out)


def page(*, view: str, heading: str, columns: Sequence[str], rows: str, rows_url: str,
         refresh_interval: float, back_url: str | None = None, feed_url: str | None = None,
         seen: int | None = None, failing: bool = False) -> str:
    """The whole HTML document; ``rows`` is inserted as the row functions made it."""
    title = _esc(heading)
    links = ""
    if back_url is not None:
        links += f'<a id="back" href="{_esc(back_url)}">Back</a>'
    if feed_url is not None:
        links += f'<a id="feed" href="{_esc(feed_url)}">Feed</a>'
    keys: list[str] = []
    if view == "builds":
        keys += ["↑ ↓ select", "Enter open"]
    if feed_url is not None:
        keys.append("f feed")
    if back_url is not None:
        keys.append("Esc back")
    keys.append("r refresh")
    state = ""
    if seen is not None:
        state = f' data-seen="{seen}" data-failing="{1 if failing else 0}"'
    head_cells = "".join(f"<th>{_esc(column)}</th>" for column in columns)
    return (
        "<!doctype html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{title} · dlwebui</title>\n"
        '<link rel="icon" href="data:,">\n'
        '<link rel="stylesheet" href="/static/style.css">\n'
        '<script src="/static/app.js" defer></script>\n'
        "</head>\n"
        f'<body data-view="{_esc(view)}" data-rows-url="{_esc(rows_url)}"'
        f' data-refresh-interval="{refresh_interval:g}">\n'
        "<header>\n"
        f"<h1>{title}</h1>\n"
        f"<nav>{links}</nav>\n"
        f'<p id="keys">{" · ".join(keys)}</p>\n'
        '<p id="notice" hidden></p>\n'
        "</header>\n"
        "<main>\n"
        "<table>\n"
        f"<thead><tr>{head_cells}</tr></thead>\n"
        f'<tbody id="rows"{state}>\n'
        f"{rows}</tbody>\n"
        "</table>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )
