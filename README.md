# dlwebui

A read-only web UI, served on localhost, for monitoring Directive Loop builds.

It is the browser counterpart of [deltatui](https://github.com/deltafoundry-ai/deltatui), the
terminal UI for the same builds, and reads them through that package's own data readers.

**Status:** version 0.1.0.

## What it shows

- **Builds:** every build under a directory, most recently active first, with its milestone count and
  latest status.
- **Rollup:** one build's milestones, with their status, duration, tool calls, errors, and the time
  spent in each phase.
- **Feed:** one build's events in time order, following new ones as they arrive.

The view on screen refreshes every second. It never writes to a build and never controls one. The
server listens on `127.0.0.1` only, and neither it nor its pages connect to anything else.

## Install

Requires Python 3.11 or later, and Git to install the pinned `deltatui` release. From a checkout:

```bash
python3 -m venv .venv && .venv/bin/pip install .
```

## Use

```bash
.venv/bin/dlwebui --root <directory of builds>
```

Open the address it prints, `http://127.0.0.1:8765/` by default, in Chrome. Ctrl+C stops the server.

| option | what it does |
|---|---|
| `--root` | the directory of builds to browse (default: the current one) |
| `--project` | open this build's rollup directly |
| `--thread` | read this named thread stream, with `--project` |
| `--refresh-interval` | seconds between refreshes, from 0.2 to 3600; `0` turns them off (default: 1.0) |
| `--port` | the port to serve on, from 1024 to 65535; `0` picks a free one (default: 8765) |

| key | what it does |
|---|---|
| `↑` `↓` | select a build |
| `Enter` | open the selected build |
| `f` | open the feed, from a rollup |
| `Escape` | go back |
| `r` | refresh now |

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

## License

Apache License 2.0. See [LICENSE](LICENSE).
