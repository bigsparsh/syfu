# SYFU local API

Run `uv sync --locked` from this directory with the sibling `background/` package present.
Run `uv run python -m syfu.main` to serve the API on 127.0.0.1 port 8000.
Chat requires a Gemini key in the environment or backend/.env. The library and
local summaries work without a key.

## Memory

Open Memory in the dashboard. Add a personal note, search by title or content,
or edit the short-term and long-term Markdown files. Relevant passages and
context can be included in messages to the configured model. The library is
shared across all conversations on this local installation.

Enable summaries to import existing and future JSONL activity. Every minute
while the API runs, the local worker processes up to 100 eligible records,
keeping short excerpts of completed conversations and selected productivity
changes. Sync now runs an extra pass. Pause stops ingestion and keeps existing
notes. No additional provider calls are made by this scheduler. The separate
background Gemini worker remains a manual command with its own cursor.

The API stores personal notes, generated notes and the ingestion cursor in
memory.db and LangGraph checkpoints in conversations.db next to main.db.
The most recent six turns remain in the model input along with a bounded
extract of older turns. Older checkpoints remain on disk until thread deletion.
Browser transcripts still use localStorage. Old browser-only transcripts
cannot restore checkpoints lost before this upgrade.

Markdown, context and JSONL logs remain under the platformdirs syfu cache.
Back up both locations with the app stopped. Deleting a chat removes its
checkpoints and local transcript. Deleting a memory removes it from retrieval.
Neither operation erases the source activity logs or copies in other records.
Generated-note deletion keeps a content fingerprint to prevent identical
replays. Deleting a context or index document clears the reserved file.

## Tests

Run `uv run python -m unittest discover -s tests -b`. After building the
frontend, run `uv run python ../frontend/tests/workflows.py` with Chrome
installed. Both suites use temporary databases and cache directories.

## Planning and automation

Tasks default to 30 minutes. Associate a date to set the earliest start.
A reminder requires a deadline. The dashboard checks every 30 seconds while
open. Snooze and dismissal apply on the current browser for that deadline.

Completing a recurring task creates the next future daily, weekly or monthly
occurrence. Missed periods are skipped. Monthly dates clamp to the end of
shorter months and recover their original day when possible. Reopening a
completed occurrence leaves its successor intact.

Suggestions generates a local-time preview using one timetable per date or
the working hours in Settings. It fills uninterrupted gaps in deadline order
and uses priority to break ties. Apply checks the preview again in one
transaction. Overdue tasks require a new deadline. No background schedule
changes are made.

Analytics computes Monday-to-Sunday reports on demand using current records.
Scheduled time adds slot durations, including overlaps. Existing completed
tasks without a completion timestamp cannot be dated retroactively.
In Chat, save a reply to a project to retain the full Markdown text. From
Projects you can turn its title and excerpt into a task. Deleting a project
also removes its research.

## Building the desktop package

Build on the target operating system with uv, Bun and a clean staging folder.
From the repository root, run these commands in order.

```sh
cd frontend
bun install --frozen-lockfile
bun run build
cd ..
uv sync --project backend --locked
uv run --project backend python desktop/build.py
uv run --project backend python desktop/verify.py
uv run --project backend python desktop/smoke.py
```

The builder downloads a standalone Python runtime and uses a filtered export of
the backend lockfile. The output lives in release/. Use a fresh checkout for
release builds. For local source-only testing with an already built runtime,
run the builder with `--refresh --stage` and the smoke test with `--staged`.
Smoke tests use headless Chrome or the channel named by BROWSER_CHANNEL.
Desktop distribution CI runs each OS separately and retains its archives as
workflow artifacts. It does not publish a GitHub release.

The packaged launcher starts one loopback service and serves a compiled client
on the same origin. An initial one-use URL establishes a browser session.
Credential management, recovery downloads and shutdown are registered only
by this launcher. The normal development API does not expose those routes.
See [the desktop guide](../desktop/README.md) for installation and recovery.
