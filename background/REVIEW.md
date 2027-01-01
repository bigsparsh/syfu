# Background memory review

## Phase 1 implementation

Memory now has a separate **AI previews** switch, off by default. Enabling it allows a manual preview or a standalone worker invocation. The local summary scheduler remains independent. Set the same SYFU_HOME for the app and CLI. The CLI can use environment credentials when running outside the desktop app.

- Each run reads up to five eligible entries. Only allowlisted productivity action names and their frequencies go to Gemini. The model has no file tools. Titles, conversations, inputs, results and identifiers are excluded from its prompt.
- A valid reply becomes a local draft. Approval creates a new Markdown file under brain/Activity. Discarding a draft leaves existing notes unchanged. Turning previews off clears pending drafts and rejects late replies. It cannot recall a request already sent. Consent and drafts are excluded from exported backups.
- Manual and chat changes use document versions. A conflict requires a refresh and a new decision. Markdown changes use a writer lock, staged writes and saved originals. A failed multi-file operation attempts rollback. After a hard process interruption, inspect revision history for the original text. Recovery of a partially applied group can require manual repair.
- Revision history in memory.db retains prior contents until cleared. Preview a revision before restoring it. A removal is explicitly indicated. History stays out of recall. Workspace backups can contain history, original activity logs and conversations. Clearing history does not remove those other copies.

## Phase 2 implementation

Both processors use the outcomes table in the workspace-local .memory-ai.db. The key combines the processor and log_id. Legacy events without IDs use their filename and line. The ledger holds identifiers, source locations, outcomes and draft references. It does not copy event bodies. Like consent and drafts, this ledger is local to the workspace and is excluded from exported backups. The existing progress cursor and .sync_state.json remain compatible. Prior completed events are not backfilled.

- Local processing attaches memory.db to the ledger transaction. Notes, outcomes and progress commit together. Concurrent local writers serialize through SQLite.
- An AI run owns a separate SQLite write lock while it processes a batch. Concurrent runs return busy. A dead process releases its lock. Provider failure leaves eligible events pending. A draft and its event outcomes commit together before the cursor advances. A lost acknowledgement can replay a read without generating a second draft. A crash before draft commit can cause the next run to repeat the provider call.
- Malformed lines are isolated by location. In **Memory**, expand **Activity records needing repair**. Correct the indicated UTF-8 JSON object in logs/YYYY-MM-DD.jsonl in place, keeping the same line count and event ID. Keep a final newline. The corresponding processor rechecks repaired entries when a batch has space. Run additional previews if needed. A trailing partial write waits for completion, including across a day boundary.
- Markdown revisions have a pending journal with expected per-file hashes. Startup and subsequent writes reconcile interrupted changes. Completed writes are retained. Partial writes roll back where current content still matches the interrupted write. External edits are preserved and conflicted snapshots remain available in revision history. Applied draft IDs prevent republishing a note after a crash. Startup reconciles the matching inbox entry.

## Phase 3 implementation

Open **Jobs → Memory maintenance**. Each schedule shows last success and next due time in local time. Pending includes unread physical records before filtering and incomplete lines. Failed records include malformed entries and AI events awaiting a failed batch retry. A failed run can have zero failed records if it could not reach the log. Correct malformed lines in place as described above.

- Local summaries share the Memory switch. They run every minute and process at most 100 records per run. Enabling them permits reading existing and future local chat and activity logs.
- AI scheduling starts off. Enable previews in Memory, then resume the AI schedule in Jobs and confirm. It checks up to five records every 15 minutes and sends only eligible action counts, using the existing Gemini configuration. Results remain drafts. Disabling consent clears drafts and invalidates the schedule. Re-enabling consent does not restart it.
- Resume queues an immediate check. Run now and Retry queue the next batch and reset backoff. An active request can finish after Pause. Manual previews and the standalone CLI remain available with consent. A manual run does not enable recurring previews.
- A failed scheduled run retries after 30, 60 and 120 seconds. After four consecutive failed attempts use Retry. Gemini inference has a 60-second overall timeout in addition to the provider timeout. Schedule state is workspace-local. Startup resumes overdue work once and keeps pending retry deadlines. It does not replay every missed interval.
- Closing a browser tab leaves schedules running only while the backend runs. The packaged desktop service exits after about five minutes without authenticated client traffic. Quitting the SYFU service or shutting down the computer stops both schedules. There is no OS cron registration. Live reminder notifications need an open client with permission. The backend runs the two schedulers independently in worker threads, separate from reminder queries.

## Phase 4 implementation

Chat now retrieves at most four references. Each carries a title, note ID, last update, reason and link to Memory. The reference list describes the context supplied to the model. It cannot establish which statements the model relied on. The full-response API includes sources and the streaming API emits a sources event.

- **Pin for chat** includes a passage from a note in each request, with a limit of two pins to preserve space for matches. **Exclude from chat** takes the note out of retrieval and the chat notes tool. These settings are mutually exclusive and persist in memory.db. Changing them does not remove previous messages, logs, backups or independent copies of the same text. Context files follow the same relevance and pin rules as other notes.
- SQLite FTS5 ranks matches using BM25 with a fourfold title weight, English stemming, accent folding and a recency tie-breaker. It chooses query-centered excerpts. SQLite triggers update note entries. Markdown metadata is checked on lookup and only changed files are reread. The index is local and included in workspace backups. References open the current version of the original note.
- Both activity readers seek by byte offset. They check the file identity, length and a fingerprint of the previous 128 bytes. Replaced or truncated files restart at the beginning with event deduplication. Legacy line cursors upgrade on read. Backup restore drops machine-specific IDs and retains byte-boundary validation.

### Offline evaluation

Run the backend Python interpreter on [tests/benchmark_recall.py](../backend/tests/benchmark_recall.py) from backend/. The script compares the previous retrieval function and the new one using disposable SQLite libraries, one warmup and three passes over ten fixed questions. Nine cases require a marker in the selected excerpts and one requires no result. The fixture covers short terms, an accent, inflections, distractors and a match deep in a long note.

| Notes | Previous cases passed | Indexed cases passed | Previous median / p95 (ms) | Indexed median / p95 (ms) |
|---|---|---|---|---|
| 100 | 5/10 | 10/10 | 5.43 / 11.28 | 3.93 / 6.68 |
| 5,000 | 5/10 | 10/10 | 91.49 / 143.14 | 10.34 / 20.23 |

These are local, warm lookup timings from one comparison. They exclude initial indexing, model generation and large Markdown directory traversal. The small synthetic set does not measure general answer accuracy or synonym matching. With no remaining misses in this fixture, embeddings were deferred. Collect examples of real paraphrase misses before evaluating a semantic retriever.

## Local chat insights and the shared vault

The desktop **Open in Obsidian** button opens a Markdown note using the registered Obsidian URI handler. Open only the workspace's brain folder as a vault. Keep its parent directory, databases and activity logs outside the vault. The built-in reader remains available. Both apps use the same Markdown files. Refresh Memory to see external edits. A backup includes Markdown but does not include the Obsidian configuration.

The separate **Jobs → Local chat insights** schedule uses Ollama on 127.0.0.1:11434 with qwen3:4b installed locally. Install Ollama, run `ollama pull qwen3:4b`, then resume the schedule. It starts from the available conversation log, including older entries, and saves Markdown automatically. It does not read abandoned drafts, import chat UI transcripts or send conversations to a cloud fallback. Stopping the service suspends processing. After repeated failures, start Ollama and select Retry. This feature is independent of Gemini activity previews.

Points link from index.md to Thoughts/Decisions, Preferences, Ideas and Next actions, with per-thread source references under Thoughts/Chats. A blank index starts with all four categories when the first points are saved. Duplicate wording is suppressed and the model may flag contradictory statements for review. The local model can make mistakes. It receives bounded excerpts and omits turns matching common sensitive patterns. This heuristic does not guarantee removal of every sensitive detail. The generated Thoughts files default to excluded from cloud chat recall. Existing excerpts, logs, history and backups are retained. Use Memory to review or edit generated notes. No tasks or external actions are executed by the extractor.

## Original assessment before Phase 1

### How the two paths worked

| | Desktop activity summaries | Standalone background worker |
|---|---|---|
| Entry point | [FastAPI lifespan](../backend/src/syfu/main.py) starts [memory.schedule](../backend/src/syfu/memory.py) | [main.py](main.py) calls [process_batch](src/background/__init__.py) once |
| Trigger | Checks every minute while the server runs. Processing requires enabling summaries. | Explicit invocation. No recurring registration in the desktop Jobs tab. |
| Batch | Up to 20 groups of 5 eligible records per pass | At most 5 eligible records per invocation |
| Output | Rule-based summaries in memory.db | Gemini can use tools to change Markdown in brain/ and context/ |
| Progress | SQLite transaction covering notes and cursor | Separate .sync_state.json written after the graph returns |

The two paths share the [log reader](src/background/utils/log.py) but have independent progress. Running both can process the same activity twice. Set SYFU_HOME consistently when comparing them. Without it the standalone process uses the platform cache directory, while the desktop launcher chooses its workspace. The separate CLI also loads provider settings from the environment rather than the desktop credential store.

## What to keep

- SQLite commits local notes and progress together. Fingerprints suppress duplicate summaries.
- The log reader tracks physical lines, skips search tool records, defers incomplete final lines and limits each batch. A raised graph exception leaves the standalone cursor unchanged.
- [Brain tools](src/background/tools/brain.py) reject absolute and parent paths, protect the index from ordinary edits, and update matching index links on move and delete. Human-readable Markdown is useful for inspection and recovery.
- [Existing tests](../backend/tests/test_phase1.py) cover retry, offsets, path handling, note recall and file operations. Keep the local path usable without Gemini.

## Findings and phased work

### Phase 1 — Protect existing notes and private activity

[graph.py](src/background/graph.py) prints messages and tool results. The worker sends raw eligible records to Gemini, including conversations. The desktop summary switch does not gate an independently invoked worker. [The prompt](src/background/prompts.py) gives the model responsibility for preserving old content while [context tools](src/background/tools/context.py) directly overwrite files. Moving or deleting a file and updating the index are separate operations.

Remove content logging, require a separate AI processing opt-in, select only necessary fields and treat all logs as untrusted data. First run in preview mode. Let the model propose changes, then validate paths, enforce Markdown-only writes, check document versions and require review for replacement or deletion. Use staged writes and recoverable revisions.

**Exit test** — A synthetic private marker never appears in diagnostics. With consent off there are zero provider calls. Instructions embedded in a log cannot cause deletion. An interrupted update or a concurrent manual edit preserves the previous document.

### Phase 2 — Make processing recoverable

With disposable logs, a malformed newline-terminated JSON record caused the same exception on two consecutive reads. A mocked graph returning without edits acknowledged five of seven records. Skipping irrelevant events is legitimate, but the worker currently cannot distinguish an intentional skip from a missing result. A crash after a file edit and before acknowledgement can replay edits. Concurrent CLI runs also share one temporary checkpoint filename.

Validate each record, isolate malformed records with a repair path, and keep incomplete tails pending. Record per-log outcomes using log_id. Give each batch a single owner, recover stale work, and make applying an edit safe to repeat. Prefer a shared SQLite ledger with separate local and AI processing states.

**Exit test** — Valid records after a malformed line are processed. Two workers and a mid-write restart produce one applied revision per event. Every event has an explicit outcome or remains pending.

### Phase 3 — Expose scheduling in Jobs

Add a distinct maintenance section for memory processing. Show last success, next run, pending count, failed count, pause, retry and run now. Keep reminder delivery independent from model latency. Use the existing desktop provider and workspace configuration. Add bounded retries, timeouts and backoff. Document what runs while the app is closed.

**Exit test** — Pausing prevents new AI work. Restart resumes pending work without duplication. An unavailable provider leaves local summaries and reminders functional.

### Phase 4 — Improve recall after measuring it

[Recall](../backend/src/syfu/memory.py) reads the entire library on each lookup. It inserts short and long context and can include recent summaries without a query match. Reopening log files and skipping from the beginning also costs more as daily logs grow.

Add incremental indexing, source links, timestamps and user controls to pin or exclude notes. Start with SQLite full-text search. Evaluate semantic retrieval only if measured misses justify it. Use byte offsets with file identity checks for rotation and truncation.

**Exit test** — Compare relevance and latency on a fixed set of queries across small and large libraries. Verify deleted and excluded notes never return and every retrieved passage links back to its source.

## Scope

This review used source inspection, isolated tests and a mocked graph. No live background Gemini processing was run. The phases are recommendations, not changes to the worker.
