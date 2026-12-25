# Strategic Directive: SD-01 WebUi

The directive for `dlwebui`: a **read-only web UI**, served on `127.0.0.1`, over Directive Loop
builds. It is the browser counterpart of `deltatui`: the same three views (the builds under a
root, a per-milestone rollup of one build, a chronological feed of its events), read through
`deltatui`'s own data readers, rendered as HTML by a Python server, and refreshed by one small
plain JavaScript file. It never writes and never controls a build.

The prescription lives in the sidecars, which the planner finds from this file's path:

- **`SD_01_WebUi.contract.md`**: the source of truth. The scope, the four components with their
  signatures, markup and routes, the acceptance cases, the gate, and the interface to `deltatui`.
- **`SD_01_WebUi.golden.md`**: the milestone structure. M1 rendering, M2 the application, M3 the
  server and command, M4 the browser files.

`SD_01_WebUi.architect.md` holds the directive's history and the reasons for its rules. No code
reads it.
