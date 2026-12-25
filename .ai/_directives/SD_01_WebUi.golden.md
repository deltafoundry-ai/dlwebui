# Plan: SD-01 WebUi

**Source:** `SD_01_WebUi.contract.md`, the source of truth for every prescription. This overlay
carries the milestone structure; where the two disagree, follow the contract.

**Starting Number:** 1

**Global sections:** §1 + §2 + §7.1 + §8 + §9

**Gate sections:** §7.2

**Milestones:**

1. **M1 - Rendering (Covers Contract §4.1).**
   Write `dlwebui/render.py`, beside the `dlwebui/__init__.py` the template holds: the column
   constants and `PHASE_NAMES`, `cell_row`, `message_row`,
   `build_url`, `build_rows`, `rollup_rows`, `feed_rows` and `page`. Pure functions: no file, no
   clock, no socket. All escaping happens in `cell_row` and `page`; a caller passes plain text.
   `PHASE_NAMES` is defined here, NEVER imported from `delta_tui.app`. The markup of `page` is an
   interface: M4's script reads its ids and `data-` attributes, so it is written exactly.
   *Must-carry:* the ids `rows`, `back`, `feed`, `keys` and `notice`; the attributes `data-view`,
   `data-rows-url`, `data-refresh-interval`, `data-seen` and `data-failing`; the row classes `open`,
   `error` and `message`. The tests are `tests/test_render.py`, §7.1's Rendering cases, on data
   models they build themselves.
   *Carry:* §2 (1)–(7); §4.1 (1)–(8); §7.1 [Rendering] (1)–(9)
   `@produces: WebUi/render.cells` `@produces: WebUi/render.tables` `@produces: WebUi/render.feed_rows`
   `@produces: WebUi/render.page`

2. **M2 - Application (Covers Contract §4.2).**
   Write `dlwebui/app.py`: `Config`, `Response`,
   `FeedUpdate`, `resolve_build`, `feed_update` and `respond`, which turns one request into one
   response with no socket. It reads builds only through `list_projects`, `load_rollup` and
   `load_feed` (§9), and renders only through M1. The host is checked first, then the method, then
   the route. A build's name is one path segment, split off BEFORE it is decoded, and is checked by
   `resolve_build` on each of the build's four routes, NEVER joined to the root unchecked.
   `resolve_build` gives back `root / name` as joined. A stream that cannot be read is one
   `message` row and status 200; only a build that does not exist is a 404. The feed's `seen` never
   decreases, and a run of failures shows one row.
   *Must-carry:* the headers `Dlwebui-Seen` and `Dlwebui-Failing`, which M4's script reads; the
   bodies `Forbidden host`, `Method not allowed`, `Not found`, `Bad request` and
   `No such build: <name>`, each with a newline; `errors="replace"` when text is encoded. The
   `/static/` routes are M4's: a test here says nothing about them. The tests are
   `tests/test_app.py`, §7.1's Application cases; none opens a port.
   *Carry:* §2 (1)–(7); §4.2 (1)–(10); §7.1 [Application] (10)–(25), (44)
   `@produces: WebUi/app.respond` `@produces: WebUi/app.resolve_build` `@produces: WebUi/app.views`
   `@produces: WebUi/app.feed_update` `@produces: WebUi/app.feed_state`

3. **M3 - Server and Command (Covers Contract §4.3).**
   Write `dlwebui/server.py`
   (`DashboardServer` and its request handler, over the standard library's `ThreadingHTTPServer`),
   `dlwebui/cli.py` (`interval_seconds`, `port_number`, `parse_arguments`, `main`) and
   `dlwebui/__main__.py`. The handler decides nothing: it hands the request to M2's `respond` and
   sends what comes back. The server binds `127.0.0.1` and no option changes that. `server_bind`
   is overridden so that `socket.getfqdn` is NEVER called. `main` is sync.
   *Must-carry:* the default port `8765`; the line `dlwebui: serving <url> (Ctrl+C to stop)`,
   flushed; the line `dlwebui: cannot serve on 127.0.0.1:<port>: <strerror>` with exit code `1`; the
   handler's `timeout` of `10`. `pyproject.toml` already declares the `dlwebui` command: this
   milestone does not edit it. The tests are `tests/test_server.py` and `tests/test_cli.py`, §7.1's
   Server and Command cases: the only ones that open a port, on `127.0.0.1`, with a timeout on every
   client call and child process.
   *Carry:* §2 (1)–(7); §4.3 (1)–(8); §7.1 [Server] (26)–(31), (41)–(43); §7.1 [Command] (32)–(37)
   `@produces: WebUi/server.http` `@produces: WebUi/cli.arguments` `@produces: WebUi/cli.command`

4. **M4 - Browser Files (Covers Contract §4.4).**
   Write `dlwebui/static/app.js` and
   `dlwebui/static/style.css`, and extend `respond` in `dlwebui/app.py` with the two fixed
   `/static/` routes, matched before the mode's own. `app.js` is one plain script that reads M1's
   markup and M2's two feed headers, and computes no value it shows: it fetches rows, places them,
   and handles the keys, the selection and the scrolling. The builds and rollup rows are replaced;
   the feed is only ever appended to. On every view the script calls `preventDefault` for `Escape`,
   whether or not the page has a `#back` to follow: the browser's own action for that key stops the
   load the script has just started. The interval is a `setTimeout` set after each refresh ends,
   NEVER `setInterval`, and a hidden tab fetches nothing. A key held with Ctrl, Alt or Cmd is left to
   the browser.
   Three readings are ruled out. New rows are compared with the last text the script itself placed,
   NEVER with `innerHTML`, which the browser rewrites. `sessionStorage` keeps the build last opened,
   NEVER the one merely selected. The feed opens at its bottom whatever position the browser
   remembers, so the script sets `history.scrollRestoration` to `manual` there. A shown notice is in
   view wherever the page is scrolled and leaves the feed's last row clear at the bottom, and
   giving the focus back after a refresh NEVER scrolls the page. At most one timer is
   pending, and with an interval of `0` only `r` refreshes. The two routes pass M2's host and method
   checks and carry its four headers.
   *Must-carry:* the notices `Refresh failed: no answer from the server` and
   `Refresh failed: HTTP <status>`; `color-scheme: light dark`. No test runs the script, and none is
   to be added that needs Node or a browser: the gate checks its behaviour in Chrome, so each of
   §4.4's items is built as written and re-read against the code before the milestone ends. The tests
   are §7.1's Browser files cases, added to `tests/test_app.py`.
   *Carry:* §2 (1)–(7); §4.2 (2)–(3); §4.4 (1)–(9); §7.1 [Browser files] (38)–(40)
   `@produces: WebUi/static.routes` `@produces: WebUi/static.refresh` `@produces: WebUi/static.interaction`
