# Screen activity and accountability

Windows desktop phases 1 through 3 await user testing. The roadmap below reconstructs the planned work. Later phases remain proposals.

## Operating principles

- Choose one or more monitors and save the allowed hours, app exclusions and retention under Settings → Screen privacy. Start a manual session or choose Start every 5 minutes. Capture and local OCR default to off. Under When SYFU starts, choose either feature or Enable both at startup once. Settings persist in the private archive and apply on desktop launch, including Windows sign-in.
- Store all successful original frames, including repeats, in an encrypted local archive outside the workspace backup and Obsidian vault. Group similar frames only for presentation and inference.
- Eight hours of five-minute intervals gives 96 slots a day. At 1 MB per frame this is about 2.9 GB per monitor over 30 days before thumbnails. Actual disk use depends on the display and content.
- Never send images, OCR, summaries or scoring evidence to cloud models. Keep these out of telemetry, diagnostics, general search and chat tools. Treat screen content as untrusted data. Never execute instructions found in it or automatically change tasks.
- Missing observations provide no evidence of activity or inactivity. Never create synthetic observations for gaps.

## Phase 1 — Consent, capture boundaries and storage

Use a visible indicator, Windows tray and global Ctrl+Alt+F10 pause. Allow a timed pause, stop and manual capture with a five-second countdown. Avoid hidden startup.

Skip locked, disconnected, sleeping and secure desktops. Reject the entire frame if an excluded window overlaps the monitor or eligibility is uncertain. Recheck conditions before storing. Browsing the archive leaves the capture schedule unchanged. Screenshots can still contain sensitive information.

Use an owner-only folder, a Windows DPAPI-protected key and authenticated encryption for the catalog, screenshots and thumbnails. Serve only authenticated local image requests by capture ID with caching disabled. Record UTC timestamps, local offsets, monitor, application, digest, version and slot. Use atomic writes and reconcile interrupted work at startup.

Keep images until manual deletion or configured expiry. Pause under storage pressure. Preview deletion of one image, a range or the full archive. Cascade to related indexes, evidence, scores and jobs. Use tombstones to prevent deleted work from returning.

### Suggested observations

Use disposable content. Observe privacy gates, mixed DPI, secondary monitors, storage limits, pause timing, archive isolation, interrupted writes and deletion recovery.

## Phase 2 — Five-minute collector and job recovery

Automatic sessions continue in the tray after closing the dashboard. Reopen SYFU from the tray, pause for 15 minutes, pause indefinitely, stop capture or quit SYFU. Quit stops all capture. Stop and pause apply to the current session. Disable startup separately to prevent resumption.

Use five-minute wall-clock boundaries and UTC slot identifiers. Lease the selected display and serialize archive writes. Log skipped slots, interruptions and sleep gaps. Never capture missed images retroactively. Keep collection separate from OCR, chat processing and reminders.

Jobs shows Screen capture and Screen processing, including next check, last saved image, recent gaps, queue depth and failures. Keep at most 512 active processing items. Defer overflow in the archive. Support expiring work leases and bounded retries with backoff. The Phase 3 worker consumes this queue after opt-in.

### Suggested observations

Observe an eight-hour day with 96 eligible slots on one monitor, competing writers, daylight-saving transitions, clock changes, sleep, restart and unresponsive inference. Confirm reminders stay independent.

## Phase 3 — Local OCR and summary-only memory

Use local Windows OCR and Qwen3 4B through Ollama. Keep OCR transient. Group repeated frames and summarize activity with time ranges and evidence IDs. Store only sanitized summaries, safe metadata and references in a separate screen-context/YYYY/MM/YYYY-MM-DD.md folder. Exclude raw text, private window titles, full URLs and images.

Provide a read-only Memory → Screen context view. Keep this folder separate from brain and other context files, outside Obsidian sync, general indexing and cloud retrieval. Plaintext summaries need explicit protection and deletion propagation. Support independent processing pause and recovery.

## Phase 4 — Dashboard timeline and search

Provide a dedicated chronological activity view with date, time and application filters, grouped frames, accessible thumbnails and local full-image viewing. Show gaps and processing states. Search summaries and safe metadata. Words visible only in images may be unavailable. Preserve the original images behind groups and support deletion previews.

## Phase 5 — Analytics and accountability

Compare summarized sessions with planned tasks, agendas and timetable windows. Explain the score with evidence links, coverage, confidence and unmatched time. Separate unknown intervals from confirmed distractions. Allow corrections, exclusions and independent pause. Recompute after edits and deletion. Keep scoring local and avoid automatic task updates.

## Rollout

Use disposable test images through Phase 2. Start a visible opt-in pilot on one monitor after safety checks pass. Review summaries and false matches before enabling scores. Keep collection, local summarization and accountability independently controllable.

## Phase 3 desktop operation

Open Memory → Screen context or Jobs and select Start local processing. This authorizes the entire pending archive and future screenshots for the current SYFU process. Keep SYFU open or run an automatic capture session in the tray. The Start local OCR preference resumes the queue at the next desktop launch. Pausing discards pending results, although a local request already underway can finish. Requeue failed work after fixing Windows recognition languages or making qwen3:4b available in Ollama at 127.0.0.1:11434.

The worker reuses exact duplicate frame classifications. Windows OCR runs in memory. Lines matching sensitive patterns are skipped before local inference. The model picks an activity, subject and topic from a closed vocabulary. This deliberately limits detail. Interpret the result as an estimate of visible content. Adjacent matching samples on the same display up to six minutes apart share a time range. Empty OCR yields an explicit no-text observation.

Daily Markdown files live in the private screen archive under screen-context, outside the vault and workspace. These are plaintext, including timestamps and evidence IDs, and inherit Windows account protections. Anyone with access as the same user may read them. The generated directory is managed by SYFU. Manual changes to dated files can be overwritten. Removing captures regenerates affected notes. A sync warning means older files may remain until permissions are restored and sync succeeds. Copies outside this directory are outside SYFU's control.

## Phase 4 desktop operation

Choose Timeline under Knowledge & insights. Browsing Timeline leaves capture running. Pause manually to avoid capturing visible archive images. Images load through authenticated local requests with caching disabled.

Search uses all typed words against saved summaries, foreground executable, display, local date and time, capture mode, processing state and evidence ID. Image-only text is unavailable. Date bounds include both days. Time bounds apply each day and may wrap past midnight. Gap records use the current time zone and have no foreground application. Clearing application filters reveals them.

Consecutive identical frames within six minutes can share one card. Expand individual frames to inspect each original. Use arrow keys within the page, Escape to close and 100% for full resolution. Selection is per page. Deletion previews the exact selection and updates related notes. Use Screen privacy for whole-archive or continuous time-range removal.

## Phase 5 desktop operation

Open Analytics → Accountability to inspect one day or a Monday–Sunday week. Preview uses local saved observations and current planner records. Enable scoring to see the percentage for this SYFU session. Pause scoring independently of capture and OCR. No task is changed and no evidence is sent to the weekly AI review.

Tasks are eligible on the interval between their associated date and deadline, on a single available date, or on the date of a linked slot or quarter. Agenda eligibility starts on creation and ends at the corresponding calendar period boundary. Quarter matching uses the current weekday or weekend template. Editing a plan can change historical matches.

Each sample has one attribution. Shared title terms plus another matching term, or a sufficiently long title term inside a scheduled window, can count automatically. Ambiguous results remain unresolved. Confidence is a rule-based label. Override a sample by linking it to a plan, confirming alignment or off-plan activity, marking it unresolved or excluding it. Choose automatic matching to reset. These decisions live in the encrypted catalog and are removed with the capture.

Score = 100 × aligned samples / (aligned + explicitly off-plan samples). Without scored samples there is no percentage. Read this alongside the fraction of classified observations and coverage. Unknown and missing time is never a penalty. Automatic captures estimate five-minute windows clipped to elapsed, non-overlapping fixed-slot minutes. Manual samples contribute to the sample score only. Time is estimated, not a continuous record. The timeline link narrows the archive to one evidence ID.


## Multiple monitors

Select the Windows displays under Settings → Screen privacy. Both manual and scheduled capture save one image per eligible display. Disconnected or excluded displays are skipped independently. Capture always ignores From and Until for the current session without bypassing pause, lock, app exclusions or startup preferences. Previously saved equal times migrate to that setting. Recheck your display selection after a Windows display configuration change.

Filter the Timeline by monitor. Each screenshot is a separate evidence sample. Estimated timetable minutes count simultaneous captures once and mark conflicting results as unresolved.

## Synchronized timeline

Timeline opens on the latest recorded day. The top previews share a playhead across one track per display. Drag along a track, use the arrow keys, or play through observations. Playback advances by sample. Empty time spans remain visible on the ruler. Select a preview for full size. The Search screenshots tab retains the gallery filters and deletion controls. Show on timeline jumps to the matching observation across displays.

Automatic frames share the UTC schedule slot. New manual captures share a batch ID. Older manual images on different monitors within two seconds are paired approximately. A missing monitor has a placeholder instead of a frame from another time.
