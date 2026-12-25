# Strategic Directive: SD-01 WebUi — Contract

## 1. Purpose

Build `dlwebui`: a **read-only web UI**, served on `127.0.0.1` and used in Chrome, that shows the
state of Directive Loop builds. It is the browser counterpart of `deltatui` and shows the same
three views: the builds under a root, a per-milestone rollup of one build, and a chronological
feed of one build's events. The view on screen re-reads on the `r` key and on a bounded interval.
It never writes and never controls a build.

## 2. Scope and Environment

A host-direct Python package, `dlwebui/`, for Python 3.11 or later, tested with `pytest`. The
dependency direction is `cli.py` → `server.py` → `app.py` → `render.py`; only `app.py` reads
builds.

```
dlwebui/__init__.py        # a docstring only; from the template
dlwebui/render.py          # §4.1 HTML from deltatui's data models; no I/O
dlwebui/app.py             # §4.2 one request in, one response out; no socket
dlwebui/server.py          # §4.3 the HTTP server
dlwebui/cli.py             # §4.3 the command
dlwebui/__main__.py        # §4.3 `python -m dlwebui`
dlwebui/static/app.js      # §4.4 refresh, keys, scrolling
dlwebui/static/style.css   # §4.4
tests/test_render.py       # §7.1 Rendering
tests/test_app.py          # §7.1 Application, Browser files
tests/test_server.py       # §7.1 Server
tests/test_cli.py          # §7.1 Command
tests/fixtures/sample_root/   # from the template; no milestone writes it
```

Out of scope: charts, filters, search, build control, a terminal's `q` (the server stops on
Ctrl+C), authentication, and serving any address but `127.0.0.1`.

(1) **Read-only.** The application opens no file for writing and creates, changes and deletes
    none. Serving a build leaves each of its files' bytes and `st_mtime_ns` unchanged.
(2) **Local only.** The server binds `127.0.0.1` and no option changes that. The application opens
    no outgoing connection and makes no name lookup. A page loads nothing from another origin.
(3) **Build data comes from `deltatui`.** The application reads builds only through the names §9
    lists, imported from `delta_tui`. It never imports `delta_tui.app`, never opens or parses an
    event stream itself, and never recomputes a value a reader returns.
(4) **No other dependency.** The runtime dependency is `deltatui` alone, and the server is the
    standard library's `http.server`. There is no web framework, template engine, JavaScript
    library, Node or build step. The template already holds `dlwebui/__init__.py`, a docstring
    only, and a `pyproject.toml` that declares the dependency, the `dlwebui` command
    (`dlwebui.cli:main`) and `static/*` as package data: no milestone edits either, and the
    installed package needs no reinstall.
(5) **Build text is data.** Every string that comes from a build, a path or an exception reaches a
    page through `cell_row` or `page` (§4.1), which escape it.
(6) **Tests.** A test reads nothing outside `tests/`, `dlwebui/`, the installed packages and its
    own `tmp_path`, and never writes under `tests/fixtures/`: a test that changes a stream, or
    that depends on file times, copies the fixture to `tmp_path` first. Only the §7.1 Server and
    Command cases open a port: on `127.0.0.1`, port `0` unless the case says otherwise, with a
    timeout of 5 seconds or less on every client call, and the server closed before the test
    ends. No test's name repeats one its module or class already defines.
(7) **The sample builds.** In the cases of §7.1, `FX` is `tests/fixtures/sample_root`, found from
    the test file's own location. It comes with the template and holds two builds, `alpha` and
    `beta`, and `notabuild/`, a directory with no `.claude/`; a case that gives values over `FX`
    gives those files' values. `get(target)` is
    `respond(config, "GET", target, "127.0.0.1:8765", 8765)` with a browse-mode `Config` over the
    case's root, and a case that names only a path or a query means `get` of it, unless it says
    otherwise.

## 4. Components

### 4.1 Rendering (`dlwebui/render.py`)

Pure functions from `deltatui`'s data models to HTML strings. No I/O and no clock.

(1) The constants, exactly:

    ```python
    PHASE_NAMES = {1: "Implement", 2: "Retrospective"}
    BUILD_COLUMNS = ("Project", "Milestones", "Status")
    ROLLUP_COLUMNS = ("M#", "Status", "Duration", "Tools", "Errors",
                      "P1 LLM", "P1 Test", "P2 LLM", "P2 Test", "Other")
    FEED_COLUMNS = ("Time", "M#", "Event")
    ```

(2) `def cell_row(cells: Sequence[str], css_class: str = "", href: str | None = None) -> str`:
    one table row, `<tr><td>…</td><td>…</td></tr>` with no whitespace between tags, then one
    newline. Each cell's text is escaped with `html.escape(text, quote=True)`. A non-empty
    `css_class` makes the opening tag `<tr class="…">`. An `href` wraps the first cell's text in
    `<a href="…">…</a>`, itself escaped the same way.
(3) `def message_row(message: str, column: int, width: int) -> str`: a `cell_row` of `width` cells
    with class `message`, holding `message` at index `column` and `-` in every other cell.
(4) `def build_url(name: str) -> str`: `/builds/` followed by
    `urllib.parse.quote(os.fsencode(name), safe="")`.
    `@produces: WebUi/render.cells`
(5) `def build_rows(projects: list[ProjectInfo]) -> str`: one row per project, in list order, its
    `href` the project's `build_url(name)`. The cells are the `name`, `str(milestones)` and the
    status: `latest_status` when it is not empty, else `(open)` when `milestones > 0`, else
    `(none)`. A row whose status cell came from the `(open)` branch has class `open`.
(6) `def rollup_rows(rollups: list[MilestoneRollup]) -> str`: one row per rollup, in list order,
    with ten cells: `index`; the status, which is `status`, else `activity`, else `(open)`;
    `duration_s` as `f"{value:.1f}s"`; `tool_calls`; `errors`; then `p1_llm_s`, `p1_test_s`,
    `p2_llm_s`, `p2_test_s` and `other_s`, each as `f"{value:.0f}s"`. A `None` time is `-`. A row
    whose `status` is empty has class `open`.
    `@produces: WebUi/render.tables`
(7) `def feed_rows(events: list[FollowEvent]) -> str`: one row per event, in list order. The cells
    are `f"{ts:%H:%M:%S}"` (the timestamp's own offset, not converted), `M<milestone>` or `-` when
    `milestone` is `None`, and the event's text by `kind`:
    `@produces: WebUi/render.feed_rows`

    | kind | text |
    |---|---|
    | `milestone_start` | `▶ START` |
    | `milestone_end` | `◼ END (<label>)` |
    | `tool` | `· <label>`, or `✗ <label>` when `is_error` |
    | `write` | `✎ <label>` |
    | `prompt` | `↓ Phase <phase> · <name>` with the name from `PHASE_NAMES`; `↓ Phase <phase>` when it holds none |
    | `stop` | `stop` |

    An event with `is_error` true gives its row class `error`. A `label` that is not a `str` is
    shown as its `str()`.
(8) `def page(*, view: str, heading: str, columns: Sequence[str], rows: str, rows_url: str,
    refresh_interval: float, back_url: str | None = None, feed_url: str | None = None,
    seen: int | None = None, failing: bool = False) -> str`: the whole document. `view` is
    `builds`, `rollup` or `feed`, and `rows` is HTML that the functions above made. The markup is
    exactly this, with the parts in braces filled in as described below it:

    ```html
    <!doctype html>
    <html lang="en">
    <head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{heading} · dlwebui</title>
    <link rel="icon" href="data:,">
    <link rel="stylesheet" href="/static/style.css">
    <script src="/static/app.js" defer></script>
    </head>
    <body data-view="{view}" data-rows-url="{rows_url}" data-refresh-interval="{interval}">
    <header>
    <h1>{heading}</h1>
    <nav>{links}</nav>
    <p id="keys">{keys}</p>
    <p id="notice" hidden></p>
    </header>
    <main>
    <table>
    <thead><tr>{columns}</tr></thead>
    <tbody id="rows"{state}>
    {rows}</tbody>
    </table>
    </main>
    </body>
    </html>
    ```

    - `heading`, `rows_url`, `back_url`, `feed_url` and each column are escaped with
      `html.escape(…, quote=True)`; `rows` is inserted as it is.
    - `{interval}` is `f"{refresh_interval:g}"`; `{columns}` is one `<th>…</th>` per column.
    - `{links}` is `<a id="back" href="{back_url}">Back</a>` when `back_url` is given, then
      `<a id="feed" href="{feed_url}">Feed</a>` when `feed_url` is given, with nothing between.
    - `{keys}` joins with ` · `, in this order: `↑ ↓ select` and `Enter open` on the `builds` view;
      `f feed` when `feed_url` is given; `Esc back` when `back_url` is given; `r refresh` always.
    - `{state}` is empty when `seen` is `None`, else ` data-seen="{seen}" data-failing="{0 or 1}"`,
      with its leading space, `1` when `failing`.
    `@produces: WebUi/render.page`

### 4.2 The Application (`dlwebui/app.py`)

One request in, one response out, with no socket: everything a page shows is decided here, and a
test calls it directly.

(1) The data models:

    ```python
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
    ```

(2) `def respond(config: Config, method: str, target: str, host: str | None, port: int) ->
    Response`. `target` is the path and query as the server passes them (§4.3 (4)), `host` the
    request's `Host` header or `None`, and `port` the port the server listens on. It checks in this order, and the first that
    applies answers:
    - `host` is neither `127.0.0.1:<port>` nor `localhost:<port>`: 403, `Forbidden host\n`.
    - `method` is neither `GET` nor `HEAD`: 405, `Method not allowed\n`, with the header
      `Allow: GET, HEAD`.
    - The path, which is `target` up to its first `?`, is no route of (4): 404, `Not found\n`.
    - The route's own answer. `HEAD` gets the same `Response` as `GET`, body included: the server
      withholds the body (§4.3).
    `@produces: WebUi/app.respond`
(3) A 200 page or fragment has content type `text/html; charset=utf-8`, and every 4xx is
    `text/plain; charset=utf-8`. Text is encoded as UTF-8 with `errors="replace"`: a stream may
    hold a lone surrogate, which strict encoding raises on. Every `Response`, whatever its status,
    carries these headers, and any others follow them:

    | header | value |
    |---|---|
    | `Cache-Control` | `no-store` |
    | `X-Content-Type-Options` | `nosniff` |
    | `Referrer-Policy` | `no-referrer` |
    | `Content-Security-Policy` | `default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'` |

(4) The routes. A path matches exactly: one with a trailing slash or an empty segment is no route.
    **Browse mode** is `config.project` `None`; **project mode** is `config.project` set.

    | browse mode | project mode | answer |
    |---|---|---|
    | `/` | none | the builds page |
    | `/rows` | none | the builds rows |
    | `/builds/<name>` | `/` | the rollup page |
    | `/builds/<name>/rows` | `/rows` | the rollup rows |
    | `/builds/<name>/feed` | `/feed` | the feed page |
    | `/builds/<name>/feed/rows` | `/feed/rows` | the feed update |

    `<name>` is one path segment, split off before it is decoded, then decoded with
    `os.fsdecode(urllib.parse.unquote_to_bytes(segment))`. A build is read with `config.thread` in
    project mode and with `thread=None` in browse mode. In browse mode every URL a page holds for a
    build is `build_url(name)`, alone or followed by `/rows`, `/feed` or `/feed/rows`: never the
    decoded name.
(5) `def resolve_build(root: Path, name: str) -> Path | None`: `root / name`, as joined and not
    made absolute, when that directory holds a `.claude/` directory, else `None`. A `name` that is empty, `.` or `..`, or that holds
    a `/` or a NUL, gives `None`, and so does an `OSError` from the check. In browse mode a `None`
    answers 404, `No such build: <name>\n`. It reads no other build.
    `@produces: WebUi/app.resolve_build`
(6) A **rows** route answers with the same rows its page holds inside `<tbody>`, and nothing else.
    Each request reads the build again: nothing is cached between requests. Every page, of any view
    and in either mode, is made with `config.refresh_interval` as its `refresh_interval`.
(7) **Builds.** The rows are `build_rows(list_projects(config.root))`. An empty list gives
    `message_row(f"(no projects under {config.root})", 0, 3)`, and an `OSError` gives
    `message_row(f"(cannot list {config.root})", 0, 3)`. The page has view `builds`, heading
    `Builds in <root>`, `BUILD_COLUMNS`, rows URL `/rows`, no back and no feed link.
(8) **Rollup.** The rows are `rollup_rows(load_rollup(build, thread, now=…))` with `now` the
    current UTC time, `datetime.now(timezone.utc)`, taken for each request. An `OSError` gives
    `message_row(str(exc), 1, 10)`, status 200. The page has view `rollup`, the build's name as
    heading, `ROLLUP_COLUMNS`, and its rows and feed URLs. In browse mode the back link is `/`; in
    project mode there is none. The build's name is `<name>` in browse mode, and
    `project.resolve().name` in project mode, or `str(project)` when that is empty.
    `@produces: WebUi/app.views`
(9) **Feed.** `def feed_update(build: Path, thread: str | None, seen: int, failing: bool) ->
    FeedUpdate` reads `load_feed(build, thread)`:
    - On success, `rows` is `feed_rows` of the events past the first `seen`, the new `seen` is the
      larger of `seen` and the number of events (it never decreases, so a stream that shrinks and
      regrows repeats no row), and `failing` is `False`.
    - On an `OSError`, `rows` is `message_row(str(exc), 2, 3)`, or empty when `failing` was already
      true, so a run of failures shows one row; `seen` is unchanged and `failing` is `True`.
    `@produces: WebUi/app.feed_update`

    The feed page is `feed_update(build, thread, 0, False)`, with view `feed`, heading
    `<build's name> · feed`, `FEED_COLUMNS`, the update's `seen` and `failing`, its rows URL, a back
    link to the build's rollup page, and no feed link.
(10) **The feed update route** reads `seen` and `failing` from the query. `seen` is one to nine
    ASCII digits, `0` when absent; `failing` is `0` or `1`, `0` when absent. Any other value, an
    empty one (`?seen=`) included, answers 400, `Bad request\n`. The answer's body is the update's `rows`, and it adds two headers
    with the state to send next: `Dlwebui-Seen`, a decimal number, and `Dlwebui-Failing`, `0` or
    `1`.
    `@produces: WebUi/app.feed_state`

### 4.3 The Server and the Command (`dlwebui/server.py`, `dlwebui/cli.py`)

(1) `HOST = "127.0.0.1"`, in `server.py`.
(2) `class DashboardServer(ThreadingHTTPServer)`, whose `__init__(self, config: Config, port: int)`
    binds `(HOST, port)`; port `0` takes a free one. `allow_reuse_port` is `False`, so a port
    another server listens on at `127.0.0.1` raises `OSError`. `url` is a property:
    `http://127.0.0.1:<the bound port>/`.
(3) `server_bind` is overridden to call `socketserver.TCPServer.server_bind(self)` and set
    `server_name` and `server_port` from the bound address: `HTTPServer`'s own calls
    `socket.getfqdn`, a name lookup (§2 (2)).
(4) The request handler passes the method, its own `path` attribute unchanged, the `Host` header
    and the bound port to `respond`, which `server.py` imports by name, for `GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `DELETE` and `OPTIONS`, and sends the
    `Response`: its status, `Content-Type`, `Content-Length` (the body's length, for `HEAD` too),
    its headers, then the body unless the method is `HEAD`. Any other method gets the standard
    library's 501.
(5) The handler's `timeout` is `10` seconds, so an idle connection a browser opens ahead of use is
    let go. A `ConnectionError` at any point of a connection, while a request is read or a response
    is sent (the browser left), ends it without a message. Nothing is logged: a request, a
    connection that times out and one that gets the 501 of (4) each write nothing to standard output
    or standard error.
    `@produces: WebUi/server.http`
(6) `def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace`, with `prog`
    `dlwebui` and these options:

    | option | type | default | help |
    |---|---|---|---|
    | `--root` | `str` | `.` | `directory of projects to browse (default: .)` |
    | `--project` | `str` | `None` | `open this project's rollup directly (default: browse)` |
    | `--thread` | `str` | `None` | `named thread stream, with --project` |
    | `--refresh-interval` | `interval_seconds` | `1.0` | `seconds between automatic reloads; 0 disables (default: 1.0)` |
    | `--port` | `port_number` | `8765` | `port to serve on 127.0.0.1; 0 picks a free one (default: 8765)` |

    `interval_seconds(text: str) -> float` accepts `0` or a value from `0.2` to `3600`, and
    `port_number(text: str) -> int` accepts `0` or a value from `1024` to `65535`. Any other
    text, `nan` and text that is no number included, raises `argparse.ArgumentTypeError` with
    `must be 0 or from 0.2 to 3600` or `must be 0 or from 1024 to 65535`.
    `@produces: WebUi/cli.arguments`
(7) `def main(argv: list[str] | None = None) -> int`, sync: it builds the `Config` (`root` and a
    given `project` as `Path`s, as written) and the server, prints
    `dlwebui: serving <url> (Ctrl+C to stop)` to standard output, flushed, and calls
    `serve_forever()`. `KeyboardInterrupt` ends it with `0`, and the server is closed on every way
    out. An `OSError` from binding prints `dlwebui: cannot serve on 127.0.0.1:<port>: <strerror>` to
    standard error and returns `1`.
(8) `dlwebui/__main__.py` runs `sys.exit(main())`. `cli.py` ends with the same call under
    `if __name__ == "__main__":`.
    `@produces: WebUi/cli.command`

### 4.4 The Browser Files (`dlwebui/static/`)

(1) `respond` (§4.2) gains two routes, the same in both modes and matched before the mode's own:
    `/static/app.js`, `text/javascript; charset=utf-8`, and `/static/style.css`,
    `text/css; charset=utf-8`. Each answers 200 with the bytes of that file in the package's
    `static/` directory. The two paths are a fixed table: no part of a request ever names a file.
    They pass the same host and method checks as every route, and their responses carry the same
    four headers (§4.2 (2), (3)).
    `@produces: WebUi/static.routes`
(2) `app.js` is one plain script in strict mode, with no import, library, `eval` or inline handler.
    It takes everything it needs from the markup of §4.1 (8): the body's `data-view`,
    `data-rows-url` and `data-refresh-interval`, the elements `#rows`, `#back`, `#feed` and
    `#notice`, and the feed's `data-seen` and `data-failing`. It computes no value it shows.
(3) **Refresh, the one read path.** A refresh fetches the rows URL with `cache: "no-store"` and a
    10-second timeout. On `builds` and `rollup` it replaces the contents of `#rows` with the
    response's text, when that differs from the last text it placed there; the first refresh
    has placed none, so it always replaces them. On `feed` it sends
    `?seen=<data-seen>&failing=<data-failing>`, appends the response's text to the end of `#rows`,
    and stores the `Dlwebui-Seen` and `Dlwebui-Failing` headers back into the two attributes; it
    never clears the feed. One refresh runs at a time: one asked for while another runs does
    nothing.
(4) **A failed refresh** (no answer, a timeout, or a status other than 200) leaves the rows as they
    are and shows `#notice` with `Refresh failed: no answer from the server` or
    `Refresh failed: HTTP <status>`. The next refresh that succeeds hides it.
(5) **The interval.** When the interval is above 0, the next refresh is scheduled that many seconds
    after the last one ended, whether it succeeded or failed, with `setTimeout`, never
    `setInterval`. At most one timer is ever pending: a refresh, whatever asked for it, cancels the
    pending timer when it starts. A hidden tab (`document.visibilityState` other than `visible`)
    has no timer and fetches nothing; when it is visible again it refreshes at once and goes on. An
    interval of `0` sets no timer and refreshes nothing when the tab is shown again: only `r`
    refreshes.
    `@produces: WebUi/static.refresh`
(6) **Keys.** `r` refreshes, `f` follows `#feed`, `Escape` follows `#back`; a key whose link the
    page lacks does nothing. The script suppresses the browser's default action for `Escape`
    (`preventDefault`) on every view, the pages without `#back` included, so that one press goes back
    and no press stops a load or a refresh. A letter works in either case. A key pressed with Ctrl,
    Alt or Cmd held is the browser's own and is left alone, so Cmd+R and Cmd+F work as usual.
(7) **Selection on `builds`.** The selected build is the row whose link has the focus. The page
    opens with the focus on the first link, or on the build last opened from it, whose link it keeps
    in `sessionStorage`; when that build is no longer listed, on the first link. `ArrowDown` and
    `ArrowUp` move the focus one row and stop at the ends; when no build's link has the focus,
    either one focuses the first link. They do nothing else: the browser's own scrolling for them is
    suppressed. `Enter` or a click opens the build, as any link. After a refresh the focus is on the
    same build's link, wherever its row now is, when it had the focus before and is still listed.
    Giving it back does not scroll the page (`preventScroll`).
(8) **Scrolling on `feed`.** The document is what scrolls, on every view: no element inside it is a
    vertical scroller. The page opens scrolled to its bottom, whatever position the browser
    remembers: the script sets `history.scrollRestoration` to `manual`. A refresh that finds the view at the bottom (within 2 pixels), before it appends,
    scrolls to the new bottom after; a view scrolled up does not move.
(9) `style.css` sets `color-scheme: light dark` and is readable in both, keeps the table's header
    row in view while the table scrolls, marks the selected build's row, and tells `open`, `error`
    and `message` rows from the others. A row the arrow keys select is never under the header row
    or a shown `#notice`. A shown `#notice` is in view wherever the page is scrolled, the bottom of a
    long feed included. It does not cover the table's header row, and with the page scrolled to its
    bottom it covers no row. An element with the `hidden` attribute is not shown.
    Neither file names another origin or loads another file.
    `@produces: WebUi/static.interaction`

## 7. Acceptance Criteria

### 7.1 Automated Cases

The suite passes with no failure and no timeout, and collects at least one test per case. Each case
is REQUIRED and states a property. `FX` and `get(target)` are those of §2 (7).

- **Rendering** (`tests/test_render.py`), on data models the test builds itself:
  (1) `cell_row(("<b>", 'a & "b"'))` equals
      `<tr><td>&lt;b&gt;</td><td>a &amp; &quot;b&quot;</td></tr>` and a newline;
      `cell_row(("x", "y"), "open", "/builds/x")` equals
      `<tr class="open"><td><a href="/builds/x">x</a></td><td>y</td></tr>` and a newline.
  (2) `message_row("m", 1, 3)` equals `<tr class="message"><td>-</td><td>m</td><td>-</td></tr>` and
      a newline.
  (3) `build_url` gives `/builds/alpha` for `alpha`, `/builds/a%20b` for `a b`, `/builds/a%2Fb` for
      `a/b`, `/builds/%23%3F%25` for `#?%`, and `/builds/%FF` for `os.fsdecode(b"\xff")`.
  (4) `build_rows` of three projects, `(milestones, latest_status)` being `(2, "complete")`,
      `(1, "")` and `(0, "")`, shows the statuses `complete`, `(open)` and `(none)` in that order;
      only the second row has class `open`; each name is a link to its `build_url`.
  (5) `rollup_rows` shows the status `complete` for a rollup with that status, `P1 Test` for one
      with an empty status and that activity, and `(open)` for one with both empty; the last two
      rows have class `open` and the first has none. A `duration_s` of `42.5` with the five times
      `0.4`, `12.0`, `None`, `None` and `99.6` gives the cells `42.5s`, `0s`, `12s`, `-`, `-` and
      `100s`; a `None` duration gives `-`.
  (6) `feed_rows` gives each row of §4.1 (7)'s table: a `milestone_start`, a `milestone_end` with
      label `failed`, a `tool` `Read`, the same with `is_error`, a `write` `a.py, b.py`, prompts of
      phases 1, 2 and 3 (`↓ Phase 1 · Implement`, `↓ Phase 2 · Retrospective`, `↓ Phase 3`), and a
      `stop`. Only the `is_error` row has class `error`; a `milestone` of `None` shows `-` and `2`
      shows `M2`; a timestamp `12:00:30+02:00` shows `12:00:30`; a `tool` whose `label` is the
      number `5` shows `· 5`.
  (7) `page` for view `builds`, heading `Builds in x`, `BUILD_COLUMNS`, no links, interval `1.0` and
      no `seen` equals §4.1 (8)'s markup filled in: `data-refresh-interval="1"`, an empty `<nav>`,
      the keys `↑ ↓ select · Enter open · r refresh`, and `<tbody id="rows">` with no other
      attribute.
  (8) `page` for view `rollup` with both links shows `Back` then `Feed` and the keys
      `f feed · Esc back · r refresh`; with the feed link alone it has no `id="back"` and the keys
      `f feed · r refresh`. For view `feed`, `seen=15` and `failing=True`, with a back link, its
      `<tbody>` is `<tbody id="rows" data-seen="15" data-failing="1">`, and `failing=False` gives
      `data-failing="0"`. Intervals `0.5` and `0.0` give `0.5` and `0`.
  (9) A heading of `</title><script>x</script>` appears in the page only escaped, in the title and in
      the `<h1>`; a `rows_url` holding a `"` cannot end its attribute.
- **Application** (`tests/test_app.py`), through `respond` with no socket:
  (10) With port 8765, the hosts `127.0.0.1:8765` and `localhost:8765` give 200 for `/`, and
      `evil.example`, `evil.example:8765`, `127.0.0.1`, `127.0.0.1:9999` and `None` give 403.
  (11) `POST` on `/` and on `/nope`, which is no route, gives 405 with `Allow: GET, HEAD`; `HEAD` on `/` gives a `Response` equal to
      `GET`'s; a `POST` with a bad host gives 403: the host is checked first.
  (12) A 200, a 400, a 403, a 404 and a 405 each carry §4.2 (3)'s four headers with their values, and
      §4.2 (3)'s content types.
  (13) On a copy of `FX` where `os.utime` makes `alpha`'s streams newer than `beta`'s, `/rows` gives
      exactly `<tr><td><a href="/builds/alpha">alpha</a></td><td>2</td><td>failed</td></tr>` then
      `<tr class="open"><td><a href="/builds/beta">beta</a></td><td>1</td><td>(open)</td></tr>`,
      each with its newline; with the times the other way round, the rows change places. `notabuild`
      is in neither. `/` holds the same rows inside its `<tbody>`, and its `data-view` is `builds`.
  (14) An empty root shows the one row `(no projects under <root>)`, and a root that does not exist
      `(cannot list <root>)`, each with the root's path in place of `<root>`, class `message`, and
      status 200.
  (15) `/builds/alpha/rows` over `FX` gives two rows, whose cells are `1`, `complete`, `200.0s`, `5`,
      `1`, `74s`, `30s`, `55s`, `0s`, `41s`, and `2`, `failed`, `60.5s`, `0`, `0`, `-`, `-`, `-`, `-`,
      `60s`; `/builds/beta/rows` gives one row of class `open`: `1`, `(stale)`, `-`, `1`, `0`, then
      `-` five times. The headings of `/builds/alpha`, the text of its `<th>` cells in order, are
      `M#`, `Status`, `Duration`, `Tools`, `Errors`, `P1 LLM`, `P1 Test`, `P2 LLM`, `P2 Test` and
      `Other`; that page's `data-view` is `rollup` and its back link is `/`.
  (16) The clock runs on each request: a build whose `MILESTONE_START` is stamped 30 seconds before
      the test's own current time, with a Phase-1 prompt 20 seconds before it, shows the status
      `P1 LLM` and a duration of at least `30.0s`; `load_rollup`'s `now`, seen through a spy, is
      timezone-aware and lies between times taken before and after the request.
  (17) `/builds/alpha/feed/rows` over `FX` gives 15 rows with `Dlwebui-Seen: 15` and
      `Dlwebui-Failing: 0`. The sixth row is
      `<tr class="error"><td>10:00:56</td><td>M1</td><td>✗ Edit</td></tr>` and the eighth
      `<tr><td>10:01:01</td><td>M1</td><td>✎ &lt;b&gt;.txt, notes &amp; more.md</td></tr>`; no row
      holds `Grep`, a call of a session the Foreman did not start. With `?seen=13` it gives the last
      2 rows; with `?seen=15` an empty body; with `?seen=99` an empty body and `Dlwebui-Seen: 99`.
      The headings of `/builds/alpha/feed` are `Time`, `M#` and `Event`, and its `data-view` is `feed`.
  (18) A run of failures shows one row: over a build whose `.claude/` holds no lifecycle stream, the
      feed page shows one `message` row, with `data-seen="0"` and `data-failing="1"`;
      `?seen=0&failing=1` gives an empty body and `Dlwebui-Failing: 1`; once a stream is there, the
      same request gives its rows and `Dlwebui-Failing: 0`; the stream removed again,
      `?seen=1&failing=0` gives one row, `Dlwebui-Seen: 1` and `Dlwebui-Failing: 1`. That build's
      rollup shows one `message` row whose status cell is the reader's exception message, and 200.
  (19) On `/builds/alpha/feed/rows` over `FX`, the queries `?seen=x`, `?seen=-1`,
      `?seen=1234567890`, `?seen=%D9%A1` (a non-ASCII digit), `?seen=`, `?failing=2` and `?failing=`
      each give 400.
  (20) `resolve_build(FX, name)` gives `FX / "alpha"` for `alpha`, and `None` for `notabuild`,
      `missing`, the empty string, `.`, `..`, `alpha/../beta` and a name holding a NUL. A directory
      whose `.claude` is a file gives `None`. With the
      relative root `Path("r")`, the working directory its parent, it gives `Path("r") / "alpha"`,
      which is not absolute. With a root
      `r` beside a build `outside`, `/builds/..%2Foutside`, `/builds/%2e%2e` and
      `/builds/%2Fetc` give 404, and so do `/builds/..%2Foutside` and `/builds/missing` each followed
      by `/rows`, `/feed` and `/feed/rows`.
      `/builds/missing` answers `No such build: missing` and a newline. Over `FX`,
      `/builds/alpha%2Frows` gives 404, `No such build: alpha/rows` and a newline: the name is split
      off before it is decoded. With a root that itself holds a `.claude/` directory, and whose
      parent holds one too, `resolve_build` gives `None` for the empty string, `.` and `..`, and
      `/builds/%2e` and `/builds/%2e%2e` give 404.
  (21) A build directory named `a b <i>#?%41` is listed; its row's link, taken from the HTML and
      unescaped, answers 200, and its page holds no `<i>`. On its rollup page the rows URL and the
      feed link, and on its feed page the rows URL and the back link, each unescaped, are that link
      followed by `/rows`, `/feed`, `/feed/rows` and nothing, and each answers 200.
  (22) In project mode over `FX / "alpha"`, `/` is the rollup page with heading `alpha`, no back link
      and feed link `/feed`; `/feed` is the feed page with back link `/` and rows URL `/feed/rows`;
      `/rows` and `/feed/rows` give the rows of (15) and (17); `/builds/alpha` gives 404. With a
      `thread` naming the older, by file time, of two lifecycle streams, `/`, `/rows`, `/feed` and
      `/feed/rows` each show that stream's milestones and not the newer one's; without a `thread`,
      `/rows` shows the newer one's; with a `thread` that names none, `/rows` shows one `message` row.
      With a `project` that holds no `.claude/`, `/`, `/rows`, `/feed` and `/feed/rows` each answer 200
      with one `message` row. With `project` `Path(".")` and the
      working directory changed to a copy of `alpha`, the heading is `alpha`. In browse mode `thread`
      is ignored: over `FX`, with a `thread` that names no stream, `/builds/alpha`, alone and
      followed by `/rows`, `/feed` and `/feed/rows`, answers as it does without a `thread`.
  (23) `//`, `/rows/`, `/builds`, `/builds/`, `/builds//rows`, `/builds/alpha/`, `/builds/alpha/x`,
      `/nope` and `http://127.0.0.1:8765/` give 404, `Not found` and a newline, in browse mode.
  (24) A milestone whose `END` has the JSON status `"\ud800"` gives a rollup and a feed with status
      200, the character replaced.
  (25) Read-only: every route of both modes, requested over a copy of `FX`, leaves each file's bytes
      and `st_mtime_ns` as they were and adds no file.
  (44) With a `refresh_interval` of `7.0`, the builds, rollup and feed pages of browse mode and the
      rollup and feed pages of project mode each hold `data-refresh-interval="7"`.
- **Server** (`tests/test_server.py`), on a live `DashboardServer`:
  (26) With `socket.getfqdn` patched to raise, a server on port `0` starts; its `server_address[0]`
      is `127.0.0.1`, and its `url` is `http://127.0.0.1:<port>/` with the bound port.
  (27) `GET /rows` answers with exactly `respond`'s status, content type, headers and body, and a
      `Content-Length` of the body's length; `HEAD /rows` answers the same `Content-Length` and no
      body: the answer to `HEAD`, read from a raw socket until the server closes it, ends with the
      blank line after its headers. Over `FX`, `GET /builds/alpha/feed/rows?seen=13` answers with
      `respond`'s answer for that target, the last 2 rows: the server passes the query on.
  (28) A `GET` with `Host: evil.example` gives 403, one with no `Host` 403, one with
      `Host: localhost:<port>` 200; a `POST` with no body gives 405.
  (29) With eight connections open that send nothing, `GET /rows` answers within 2 seconds.
  (30) A second `DashboardServer` on the first one's port raises `OSError`.
  (31) Requests write nothing to standard output or standard error.
  (41) `PUT`, `PATCH`, `DELETE` and `OPTIONS`, each with no body, give 405 with `Allow: GET, HEAD`,
      and a method `BREW` gives 501. None of them writes to standard output or standard error.
  (42) The server's `RequestHandlerClass.timeout` is `10`. With it patched to `0.2`, a connection that
      sends nothing is closed by the server within 2 seconds, and nothing is written to standard
      output or standard error.
  (43) A browser that leaves is no error. With `dlwebui.server.respond` patched to return a body of 8
      MB, a client sends a request and resets the connection (`SO_LINGER` on, 0 seconds) without
      reading; another resets it having sent nothing. Neither writes to standard output or standard
      error, and the next `GET /rows` answers 200.
- **Command** (`tests/test_cli.py`):
  (32) `parse_arguments([])` gives `root` `.`, `project` `None`, `thread` `None`, `refresh_interval`
      `1.0` and `port` `8765`. `--help` exits 0, begins `usage: dlwebui `, and prints the five
      options, each with its help text (whitespace collapsed). This case and (33) run with neither
      `FORCE_COLOR` nor `PYTHON_COLORS` set, whatever the environment of the suite.
  (33) `--port` accepts `0`, `1024` and `65535` and exits 2 for `80`, `1023`, `65536`, `-1` and `x`;
      `--refresh-interval` accepts `0`, `0.2` and `3600` and exits 2 for `0.1`, `3601`, `-1`, `nan`,
      `inf` and `x`. For `--port 80`, standard error ends
      `argument --port: must be 0 or from 1024 to 65535` and a newline.
  (34) `main(["--root", <dir>, "--port", "0"])`, with `serve_forever` patched to raise
      `KeyboardInterrupt`, returns `0`, prints exactly
      `dlwebui: serving http://127.0.0.1:<port>/ (Ctrl+C to stop)` and a newline, and leaves the
      server's socket closed. The server's `config` holds `Path(<dir>)`, no project and `1.0`;
      with `--project p --thread t --refresh-interval 0` it holds `Path("p")`, `t` and `0`.
  (35) With the port held by another listening socket, `main` returns `1`, prints nothing to standard
      output, and its whole standard error is `dlwebui: cannot serve on 127.0.0.1:<port>: `, the
      system's reason and a newline.
  (36) A child process, `python -m dlwebui --root <dir> --port 0`, prints the serving line, answers a
      `GET` on the URL it printed, and exits 0 on `SIGINT` with nothing on standard error. The child
      starts with `SIGINT` at its default handling, even when the suite was started with it ignored.
  (37) In a child process, importing `dlwebui.cli` leaves `textual` out of `sys.modules`.
- **Browser files** (`tests/test_app.py`):
  (38) `/static/app.js` and `/static/style.css` give 200 in both modes, with §4.4 (1)'s content types
      and the package files' own bytes. On `/static/app.js` the response carries §4.2 (3)'s four
      headers, a host of `evil.example` gives 403, `POST` gives 405, and `HEAD` gives a `Response`
      equal to `GET`'s. `/static/`, `/static/nope.js`, `/static/../app.py` and
      `/static/%2e%2e/app.py` give 404.
  (39) Every `src` and stylesheet `href` in each of the three pages is one of those two paths, and no
      page holds an inline script, a `<style>`, a `style` attribute or an `on…` attribute.
  (40) Neither file holds `http:`, `https:`, `@import` or `url(`, and `app.js` holds no `eval(`,
      `new Function`, `document.write` or `setInterval`.

### 7.2 Verification Gate

Run by the Project Architect on a finished build whose suite is green. No milestone receives it.
A failure is fixed by amending this contract, never by editing the built code.

1. **Test names.** In every module under the build's `tests/`, an `ast` walk finds no name defined
   twice at module level or within one class. The gate script maps each of §7.1's 44 cases to at
   least one test the suite collects, read from the tests' bodies; a case with none is a FAIL.
2. **Packaging.** In a fresh virtual environment, a **non-editable** `pip install` of the build
   succeeds; `dlwebui --help` exits 0 and prints the five options; and a server started by that
   command serves both `/static/` files with the bytes the build's `dlwebui/static/` holds.
3. **Real builds, against `deltatui`.** Over every build under the framework's `data/` (this build
   is one), the cells of the builds view, of each rollup and of each feed equal the cells the
   installed `deltatui`'s own screens make from the same readers. The open milestone's times and
   status are compared with one shared `now`. Every stream file's bytes and mtime are unchanged
   afterwards.
4. **Local only.** While the installed command serves and every route is requested, the process
   listens on `127.0.0.1` alone and holds no connection to a non-loopback address; a connection to
   the port on the machine's own network address is refused.
5. **A growing stream.** On a temporary copy of one real build, note the feed's `Dlwebui-Seen`,
   then append three events to its streams, one of them a hook record marked
   `foreman_session: false`: the next feed update gives exactly the other two rows. A lone
   `MILESTONE_START` appended to the lifecycle stream shows that build as `(open)`.
6. **`Escape` in headless Chrome.** On the builds, rollup and feed pages of a served build, once the
   script has run, a cancelable, bubbling `keydown` whose `key` is `Escape`, dispatched on the
   focused element, or on `<body>` when none has the focus, has `defaultPrevented` true. The value is
   read as soon as the dispatch returns: the key also leaves the page.
7. **In Chrome (Operator).**
   - **Trigger:** steps 1–6 pass.
   - **Action:** run the build's `dlwebui --root <framework>/data` while another build runs, and open
     the printed URL in Chrome with the developer tools' Console and Network panels open.
   - **Success:** the running build is listed first, as `(open)`. The arrow keys move the
     selection, and it stays on its build across refreshes. `Enter` opens the rollup: the open
     milestone's duration and one time cell grow every second, and its status names that cell. `f`
     opens the feed on its newest row; it follows new rows at the bottom, and holds still once
     scrolled up. `Escape` goes back to the rollup, then to the builds with the same build
     selected, on the first press each time over five round trips; pressed several times on the
     builds page, it brings up no notice. `r` refreshes, and Cmd+R and Cmd+F do what Chrome does. A tab in the background
     sends no request, and refreshes at once when it is shown again. With the server stopped
     while a long feed is at its bottom, the rows stay and the notice is in view without scrolling,
     clear of the header row and of the last row; with it started again on the same port, the notice
     goes. In a builds list longer than the window, no row the arrow keys select is hidden by the header row, and a
     list scrolled with the mouse stays where it is across refreshes. With
     `--refresh-interval 0`, only `r` sends a request. After several quick presses of `r`, requests go
     on at one per interval. A feed that was scrolled up opens on its newest row when it is reloaded.
     On a finished build's rollup, text selected after the first refresh stays selected across later
     ones: unchanged rows are not replaced. The pages are readable in light and dark. The
     Console shows no error, and the Network panel no request to another origin.

## 8. Milestone Order

M1 rendering (§4.1), M2 the application (§4.2), M3 the server and the command (§4.3), M4 the
browser files (§4.4). Each builds only on the ones before it. Until M4, a page names two `/static/`
files that no route serves yet: no earlier test asserts their absence.

## 9. Interface: `deltatui` v0.3.2

The application reads builds only through these names, imported from the package `delta_tui` of the
distribution `deltatui`, pinned at `v0.3.2` in `pyproject.toml`. Their definitions are in the
installed `delta_tui/data.py`. The event streams' own format is `deltatui`'s to read, not this
package's.

| name | form |
|---|---|
| `list_projects` | `(root: Path) -> list[ProjectInfo]`, most recently active first; raises the `OSError` of a root it cannot list |
| `load_rollup` | `(project_dir: Path, thread: str \| None = None, now: datetime \| None = None) -> list[MilestoneRollup]`, in window order; raises `OSError` when a stream is missing or unreadable |
| `load_feed` | `(project_dir: Path, thread: str \| None = None) -> list[FollowEvent]`, in time order; raises as `load_rollup` does |
| `ProjectInfo` | fields read: `name`, `milestones`, `latest_status` |
| `MilestoneRollup` | fields read: `index`, `status`, `duration_s`, `tool_calls`, `errors`, `p1_llm_s`, `p1_test_s`, `p2_llm_s`, `p2_test_s`, `other_s`, `activity` |
| `FollowEvent` | fields read: `kind`, `ts`, `milestone`, `label`, `phase`, `is_error` |

From a build directory itself, the application reads one thing: whether it holds a `.claude/`
directory (§4.2 (5)).
