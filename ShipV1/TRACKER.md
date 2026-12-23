# ShipV1 tracker

## Product transition — 2026-10-28 (supersedes research-only scope below)

### Phase 2 user verification complete; post-MVP embedding decision (2026-10-30)

- [x] Phase 2 natural-language recall & memory/trust gate verified live by user in connected bot.
- [x] Architecture decision: MVP uses calling-AI multi-query token expansion (English/Hindi/Hinglish); semantic/vector embedding search is deferred to post-MVP as an optional fallback when keyword search is not confident.
- [x] Item lifecycle, trust gating, provenance, literal date enforcement, and correction invalidation verified.

2026-10-30: User tested live MCP 0.4.1 natural language recall prompt ("search for a memory where i was talking about whether the audio got recorded or not"). The calling AI automatically generated 6 variant keyword searches, checked the accepted memory d28cc8b1c6b0827a27431efed968d3aa, recognized it was not an exact match, fell back to raw session search, retrieved session 5f8c1212362946b895aa, and cited the exact transcript quote with timestamps. Confirmed working.

### Phase 3 — Local server API & phone relay simulator (complete & user-verified)

- [x] Lightweight local HTTP server (`brain2/server_api.py`):
  - `GET /api/v1/status`: Index counts, review queue size, memory counts, token usage.
  - `GET /api/v1/review-queue`: Paginated unresolved turns with flags, candidate views, and exact source spans.
  - `POST /api/v1/correct`: Human correction overlay (`label`, `status`, `text`).
  - `GET /api/v1/clip/<segment_id>`: Trimmed playable WAV audio streamed dynamically from exact `source_spans`.
  - `POST /api/v1/ingest-chunk`: Accepts audio + telemetry + phone wall-clock time (`wall_start_ms`), runs V4 pipeline, indexes into store.
- [x] Python Android-relay simulator (`simulate_phone_app.py`):
  - Simulates phone app uploading recording chunks with wall time, checking status, fetching review queue, downloading trimmed clip audio, and submitting corrections.
- [x] Automated regression tests (`tests/test_server_api.py`) and live verification script (`verify_phase3.py`).
- [x] Live end-to-end user verification on `REC_0001_2618.wav` (`recording_id: d03552f03132f8a4b263`) with `wall_start_ms = 1793079000000` (`phone_clock`), plus compact MCP payloads (`verbose=false` default) and direct native tool exposure (`codemode: false`).

### Phase 4 — Minimalist Android Companion App (complete & built offline)

- [x] Battery-first architecture: Pendant only sends raw session data (`REC_*.wav` + `.csv`) directly to the phone; the phone handles wall-clock stamping (`wall_start_ms`), local offline queueing, background retries, and forwarding to the server (`/api/v1/ingest-chunk`).
- [x] Minimalist zero-bloat Android app (`ShipV1/android_app/`) built 100% offline with existing local `D:\Android\jdk17`, `D:\Android\gradle-8.7`, and `D:\Android\sdk` (android-34, AGP `8.5.2`):
  - Local Pendant HTTP receiver endpoint on the phone (`POST /upload` on port `8080`, matching the ESP32-S3 uploader wire protocol `X-Filename` + raw stream) + local WAV file picker so the ESP32-S3 pendant can offload directly to the phone over local hotspot/Wi-Fi direct and sleep its radio immediately.
  - Durable on-phone chunk queue (`pending_chunks/`) that stamps `wall_start_ms` at receive time and auto-syncs to `POST /api/v1/ingest-chunk` on the PC server, deleting from the phone only after HTTP 200.
  - 1-screen UI: Server & Pendant Relay status, Sync Queue -> Server / Pick WAV File controls, and Review Queue with `[ ▶ Play ]` (streaming `/api/v1/clip/<id>` via Android `MediaPlayer`) and 1-tap `[ ✓ Owner ] / [ Other ] / [ ✕ Noise ]` corrections.
- [x] Compiled standalone APK (`android_app/app/build/outputs/apk/debug/app-debug.apk`, **28,481 bytes = 28 KB**, zero external library bloat) and verified phone <-> server connection via Cloudflare Tunnel (`cloudflared tunnel --url http://127.0.0.1:8765`).
- [x] Built and compiled the ESP32-S3 firmware (`ShipV1/firmware/pendant_v1/pendant_v1.ino`) — **Wi-Fi 60 s gapless-chunk edition (MVP transport)**:
  - **Why Wi-Fi, not BLE:** raw 48 kHz stereo is 192,000 B/s. BLE delivers ~30-80 KB/s, so continuous capture cannot fit — a 50 ms chunk costs 160 ms to transmit, i.e. an unbounded backlog. Bluetooth Classic/A2DP only manages continuous audio via lossy compression at 25-40 KB/s, which would destroy the inter-channel cross-spectrum ARGON's frozen model depends on (bands to 14 kHz). Wi-Fi gives 1-2 MB/s (~19% duty cycle). A future custom-Bluetooth board can revisit this; the BLE implementation remains in git history.
  - **Dumb recorder:** no voice gate, no TDoA, no CSV, no session logic. Every semantic decision (speech vs noise, session boundaries, owner identity) happens on the server where it can change without reflashing hardware. Also satisfies `AGENTS.md` (no loudness gating, no on-device owner decisions).
  - **Byte-exact gapless 60 s chunks:** `CHUNK_BYTES = 60 × 192,000 = 11,520,000 = 1200 × 9,600` (one 50 ms window), so every boundary lands on a whole window. **The SD writer owns the cut** — the earlier design had Core 1 block on an ack for up to 5 s while the I2S read buffer is only 2.7 ms, silently dropping real audio at every boundary. Core 1 now only captures.
  - **Real drops are counted, not inferred:** `ringDropBytes` accumulates `WIN_BYTES - xStreamBufferSend(...)`. A file can be a perfect 11,520,000 bytes and still contain holes, so this counter is the only honest proof of integrity. Verified **`0 B dropped`** across consecutive chunks with the phone unreachable.
  - **Upload never starves the recorder:** 32 KB write slices via a state machine, gated on `ringAvailable < PCM_RING_BYTES/4`; 1200 ms connect timeout with exponential backoff (1→30 s) because a failed connect blocks the SD writer.
  - **Real wall-clock per chunk:** filename `REC_<seq>_<epoch_ms>.wav`. Clock fetched from the phone at boot (`GET /hello` → `epoch_ms`) and re-synced from the epoch echoed in every upload response, so crystal drift never accumulates.
  - **Fresh test every boot:** SD wiped after mount (user directive — each restart is a clean test environment), then **2 quick green blinks = ready**. Blue LED while uploading.
  - **Mount failure retries forever** (slow red blink) instead of halting, so a transient SD glitch cannot brick the device until a manual power cycle.
  - Verified: `978,703` bytes flash (31%), `89,244` bytes static RAM (27%).
  - Android `PendantReceiverServer` updated: new `GET /hello` clock endpoint, and `wall_start_ms` now parsed from the filename instead of estimated as `now - duration` (which was wrong for any chunk that waited on SD).

### Phase 4.1 — Wi-Fi end-to-end pipeline verified (2026-10-31)

- [x] **Pendant → phone proven live:** `# shipped /REC_00001_1793435973143.wav (11520044 B) ok=1 fail=0`. Chunks 1–4 shipped with `0 B dropped` each; chunk 4 in flight at 18% while recording continued.
- [x] **MCP verified end-to-end:** `get_status` → 57 recordings, 33 sessions, 274 segments, 102 corrections, 0 pending review. Review queue cleared (0 unresolved). `search_sessions("RTX")` returned session `9f12ce30c6ddb979b484` with transcript: "But since I know this is an insanely expensive graphics card, as all RTX 2080 Tis are these days..." — clip playback and transcription sync confirmed perfect by user. Human corrections (random marks for flow testing) landed and are reflected in candidate_status.
- [x] **Clock sync proven:** `# clock from phone: 1793435973066`; filenames carry real epoch (`REC_<seq>_<epoch_ms>.wav`); wall time no longer estimated from duration.
- [x] **Observability added (both ends):** pendant logs Wi-Fi status transitions, upload starts, 2 MB progress heartbeats, abort reasons; phone app has a live timestamped event log, "LISTENING on ip:8080" status, and a "Last chunk" line that flags non-11,520,044-byte chunks.
- [x] **Robustness fixes:** SD mount retries forever (slow red blink) instead of halting; Core 0 owns all network work so the audio core never blocks; uploads use 1200 ms connect timeout + exponential backoff (1→30 s); a file that fails 6× after connect is quarantined as `STUCK_*` so one poisoned chunk can never block the FIFO forever; wake lock + Wi-Fi lock keep the phone relay alive with the screen off.
- [x] **Tunnel:** Named Cloudflare tunnel `brain2` → `https://brain2.mind2.xyz` → `127.0.0.1:8765`. APK default URL locked to `brain2.mind2.xyz` with auto-migration of stale URLs. APK `60,445` bytes. Quick tunnel retired. **Auto-start at boot removed 2026-11-05** — see Phase 5.1.
- Verified: `983,040` bytes flash (31%), `89,236` bytes static RAM (27%); APK `60,398` bytes.

### Phase 4.2 — Full pipeline verified end-to-end (2026-10-31, final)

- [x] **Phone queue drained to 1** (from 28); server ingest count **32 → 53 recordings** (+21), **18 → 29 sessions**, **208 → 266 segments**, 133 pending review rows.
- [x] **Transcription confirmed live:** Vertex STT ran on ingested chunks (`saved_paid_responses: 31`, 26,122 input / 11,008 output / 29,038 thinking tokens). Review queue returns real transcripts (`"We got, when I do number two, I need to wash my butt..."`).
- [x] **ARGON detectors ran:** `argon_anchored_lookahead150ms` and `argon_t8_edge_bilateral_0ms` both scored; 65 + 68 turns flagged `needs_review`, 68 + 65 `accepted`.
- [x] **Memory extraction ran:** 2 memories (1 accepted, 1 needs review).
- [x] **Review queue API live:** `GET /api/v1/review-queue` returns segments with text, candidate views, source spans, and flags; `GET /api/v1/clip/<id>` streams playable WAV from exact spans.
- Pending: Phase 5 Smart Review Triage (reduce 133 review rows to only task/follow-up/important-memory gating). Hosting resolved (named tunnel on mind2.xyz).

### Phase 5 — Autonomous Zero-Nag Triage & Auto-Extraction (complete, 2026-11-01)

- [x] **Frozen V1–V4 pipeline preserved:** Reverted earlier direct edits to `attribution.py`, `attribution_v4.py`, `voiceprint_fusion.py`, `ecapa_resolution.py`, and `tests/test_ecapa_v4.py`. Fixed Windows UTF-8 stdio encoding in `mcp_server.py`. All **144/144 tests pass**.
- [x] **Autonomous Zero-Nag Triage (`brain2/triage.py`):**
  - Resolves every speech segment to a definite speaker (`owner`, `other`, or `noise`) with `status = 'accepted'`, preserving `pre_triage_owner_label`, `pre_triage_status`, `spatial_wearer_label`, and `flags`.
  - Uncertain turns are resolved via composite acoustic tiebreak (`0.50 * turn_share + 0.30 * cluster_share + 0.20 * ecapa_similarity`).
  - Wired into `ingest_file()` and `main.py auto-triage`: new recordings automatically triage to `0` pending review and trigger session signal extraction (`auto_extract_session_signals`).
- [x] **Measured accuracy on hand-tagged ground truth (55 scored turns across 5 reference recordings):**
  - V4 baseline: `53/55` (**96.4%**), `1` wrong, `1` uncertain, `27/55` (**49%**) nagged in manual review queue.
  - Phase 5 autonomous: **`54/55` (98.2%)**, `1` wrong, `0` uncertain, **`0/55` (0%) manual review queue**.
- [x] **Holistic session prompt (`brain2/signals.py`):** Updated prompt to evaluate sessions holistically across turn boundaries. Embeddings deferred per user instruction.
- [x] **Live store cleaned:** Purged the 25 Oct 31 test recordings and 101 random test clicks; applied autonomous triage across all 32 remaining recordings (`208` segments: `104` accepted A + `104` accepted B, `0` pending review).

### Phase 5.1 — Server auto-start disabled, manual run documented (2026-11-05)

- [x] **Removed the Windows Startup shortcut:** `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Brain2.lnk` was moved (not deleted) to `ShipV1\.runtime\startup_disabled\Brain2.lnk`. Nothing now starts the server or the tunnel at boot.
- [x] **`MANUAL.md` §9 added** (repo root): manual start of `main.py serve` (`127.0.0.1:8765`) and `cloudflared tunnel run brain2`, the `start_brain2.bat` shortcut for both at once, the local-vs-public `/api/v1/status` verification table, port-conflict check, safe stop, and the exact command to re-enable auto-start.
- Note: `start_brain2.bat` is unchanged and still works; it is simply no longer registered at login. MCP (`main.py mcp`) is unaffected — it reads SQLite directly and needs no server.

### Phase 5.2 — Research Paper Data Collection Mode (2026-11-15 / 2026-11-16)

- [x] **Server (`brain2/server_api.py`):** Added `POST /api/v1/research-chunk` (saves raw `.wav` + `.csv` + `.meta.json` into `ShipV1/research_data/<subject>/<mode>/` without touching `brain2.db`, VAD, or Gemini). Added server-side filename regex parser (`REC_<seq>_<epoch>_<subject>_<mode>.wav`) and a safety-net redirect in `/api/v1/ingest-chunk` so any research-tagged WAV is automatically routed to `research_data/<subject>/<mode>/` even if an older phone APK sends it to `/api/v1/ingest-chunk` or splits `sub_01` into `sub/01`. Added `research_data/` to `ShipV1/.gitignore`. Verified with `test_server_api.py` (**9/9 pass**).
- [x] **Android App (`MainActivity.java`, `PendantReceiverServer.java`, `ServerApiClient.java`, `AndroidManifest.xml`):**
  - **Fixed partial-upload race condition (`PendantReceiverServer.java`):** Incoming Wi-Fi uploads from the pendant now stream into `safeName + ".part"`, write `.meta`, and only atomically rename `.part` → `.wav` after all `contentLength` bytes arrive.
  - **In-flight instant command push (`PendantReceiverServer.java`):** When `Apply` or `⏸ Pause / ▶ Resume` is tapped on the phone while the pendant is mid-upload (`UP_SENDING`), the phone immediately writes the updated JSON state line onto `activeUploadOut` so the pendant reacts in `<50 ms` without waiting for the 11.5 MB transfer to finish. Increased socket read buffer to `64 KB`.
  - Added **Normal Mode | Research Mode** tabs at the top, **Subject ID + Apply**, **⏸ Pause Pendant / ▶ Resume Pendant** button, **Enroll (Phone Mic)** (`AudioRecord` 16 kHz mono WAV saved to `Android/data/com.brain2.relay/files/enroll_preview/` with a **Review Enroll Recording** dialog (`▶ Play`, `✓ Confirm & Save`, `✕ Discard`) before queuing for upload + **▶ Play Last Enroll** button), and **PC Save Path** display. Persisted `research_enabled` and `research_subject` in `SharedPreferences` across app restarts.
  - Fixed `PendantReceiverServer` and `MainActivity` filename parsers so subjects containing underscores (e.g. `sub_01`) parse cleanly as `subject=sub_01, mode=test`; stopped spamming `clock sync requested` on 3s `/hello` polls.
  - Always-visible **Pendant: CONNECTED / UNREACHABLE** heartbeat badge + **Pendant Live Logs (over Wi-Fi)** (`POST /pendant-log`).
  - Rebuilt clean APK: `ShipV1/android_app/app/build/outputs/apk/debug/app-debug.apk` (`51,425` bytes, 2026-11-16 00:36:47).
- [x] **Firmware (`firmware/pendant_v1/pendant_v1.ino`):**
  - **5–8× faster Wi-Fi uploads:** Raised SD SPI clock from `4 MHz` to `20 MHz`, enabled `upClient.setNoDelay(true)` (`TCP_NODELAY`), and burst up to `4 × 32 KB` (`128 KB`) per `writerTask` cycle while ring buffer is `<25%` full (`8 × 32 KB` when paused).
  - **Hardware Button (`PIN_BTN`) + Remote Pause/Resume:** Short-pressing the physical button on the pendant (or tapping `⏸ Pause Pendant` on the phone) immediately drains `pcmRing`, closes the open WAV, blinks **2 red blinks**, stops recording handover noise between subjects, and drains queued uploads at full speed. Pressing the button again (or tapping `Apply` / `▶ Resume Pendant`) fetches `/hello`, blinks **2 green blinks**, and opens a fresh WAV with the new subject tag.
  - **In-flight command reader:** During `UP_SENDING`, checks `while (upClient.available())` on every chunk so `Apply` or `Pause` from the phone takes effect in `<50 ms` mid-upload.
  - Fixed 64-byte `wavName` buffer truncation (`96` bytes) and boot-time `forceRotateChunk` race. Flashed to `COM3` (`984,019` B flash, `89,468` B RAM).

2026-10-30: Phase 3 implementation complete. Added `brain2/server_api.py` (pure standard library HTTP server, zero extra dependencies), `simulate_phone_app.py`, and `tests/test_server_api.py`.
Full regression suite: **141/141 tests pass** in 41s.
`verify_phase3.py` verified live endpoints over background server process:
- `GET /api/v1/status`: 7 recordings, 10 sessions, 160 segments.
- `GET /api/v1/review-queue`: 48 unresolved turns with flags, candidate views, and exact source spans.
- `GET /api/v1/clip/<turn_id>`: streamed 220,844 bytes of playable 48 kHz stereo WAV audio directly from source spans without downloading the full recording.
- `POST /api/v1/correct`: candidate-isolated correction overlays.
- `POST /api/v1/ingest-chunk`: supports phone wall-clock time (`wall_start_ms`) and idempotent deduplication.
- Pre-Phase 3 DB backup created at `.runtime/backups/pre_phase3.db`.
- All 554 protected source/research files unchanged. Paid responses unchanged at 10.
- Evidence: `.runtime/verification/phase3_ec6872c577c3fd010618aea5ed6d270e4ed1987e58de03cd1bfd43be17328a80.json`.

### Retrieval hardening after user MCP audit (completed implementation)

- [x] Exact recording/session/label/status and source-time filters, complete totals/pages.
- [x] Optional turn grouping (no candidate fusion), stable ordering and search semantics.
- [x] Read-only MCP review queue, recording inventory and clip format metadata.
- [x] Unit/subprocess/live-corpus verification; preserve source/research/call hashes.

User authorized proceeding after another session successfully opened a conversation
and located its audio. This work fixes confirmed retrieval gaps, not detector
retuning or an assumption that the audit's unsupported claims are true. No memory
extraction, HTTP service, trimmed-audio writes or Android in this increment.

2026-10-28 measured retrieval hardening: MCP 0.3.0 has seven read-only tools;
added list_review/list_recordings/get_status. Search accepts exact record/session/
corrected-label/status and scoped source-time filters; half-open overlap checks
each real source span, never removed gaps. Removed hidden 500-match cap, added
filtered totals/offset/next_offset/has_more and documented sort/raw BM25 rank.
Empty query response keys now match other searches. Optional grouped=true pages
unique turns with separate matching candidate rows, never a winner/merged label.
Session grouping is chronological; old row-mode remains compatible. Full matching
rows are scanned for totals in this prototype; no large-corpus benchmark claimed.

Clip calls parse WAV headers for sample rate, channels, sample width and source
duration; selected duration sums spans. Indexed checksum is returned explicitly
unverified (no hashing/listening claim). Missing-source and >500-match tests added.
Existing unknown-argument rejection retained; two old tests hardcoded tool count
4 -> failed after adding tools -> updated count 7, all behavior tests retained.

**111/111 tests pass**; verify_retrieval.py executed **158 real -S MCP subprocess
calls**, checked 7 recordings / 10 sessions / 80 clips, review pagination 92
candidate rows ->48 grouped turns. Search `the` with review inclusion pages 22
candidate rows ->11 grouped turns. All 554 prior source/research hashes unchanged,
paid response hashes/count 10 ->10; live counts unchanged 7/10/160, corrections 0.
Evidence: .runtime/verification/retrieval_179e1b5b6960a9594ac792c2c3766fea22a5bb995ad3ec206ee3b84ab9896ba4.json.
Reconnect brain2v1 to refresh schemas. No detector/join retuning, no new calls,
no source copies, no indexing/correction changes. Phase 2–4 remain unimplemented;
listening and human correction live checks are still for the user, not fabricated.

Ordered delivery: Phase 1 live V4 pipeline/MCP and user verification, then Phase 2
memory/actions/trust gate and user verification, then Phase 3 HTTP ingest/control
with a Python phone simulator and user verification. Android is Phase 4, LAST.
No Phase 2–4 implementation before the preceding live verification gate.

- [x] Phase 1: V4 orchestrator, resolved/provenance-preserving SQLite projection.
- [x] Phase 1: cache-only transcription by default, ingest-dir and review queue.
- [x] Phase 1: seven cached sources reindexed, zero paid responses added, tests.
- [x] Phase 1: real MCP subprocess and CLI checks; instructions for user live test.
- [x] Phase 1: user live verification (user confirmed playback and correction).
- [x] Phase 2: memory/actions/trust gate and calling-AI natural-language recall verified by user.
- [x] Phase 3: HTTP endpoints and Python Android-relay simulator (implemented & verified).
- [ ] Phase 4: Android pendant relay/control app (blocked; build last).

Promotion is explicitly user-authorized. Research folders remain immutable;
wearer=account assumption and uncertainty/review provenance remain visible. New
audio with no transcription cache requires explicit --paid; no silent spending.

### Phase 1 signed off by user; Phase 2 authorized (2026-10-28)

User listened to REC_0019_2744 at 5854–7594 ms, confirmed their own voice and
approved turn 2072074d418b762d60f05276 for A. Their independent MCP session confirmed
A owner/accepted with human_corrected_fields owner_label/status; B remains review,
original spatial_wearer_label other and exact spans preserved on both; only B
remains in the turn's review group. This is human live verification, not an agent
substitute. Earlier pending-user notes above/below are historical and superseded.

Phase 2 implementation checklist:
- [x] Structured session-scoped semantic extraction, cached/explicit paid boundary.
- [x] Separate memories/important_now tables, exact provenance and deterministic trust gate.
- [x] Idempotent import, lifecycle audit and correction/stale-evidence invalidation.
- [x] CLI and read-only list_open_tasks/search_memories/get_item_provenance MCP.
- [x] Tests + live local evidence using supplied semantic proposals.
- [ ] User Phase 2 live verification and actual model semantic-quality check.

No automatic model calls from indexing/MCP; extraction is a standalone explicit
stage. No heuristic keyword task/identity classification. No Phase 3/Android work.

2026-10-28 Phase 2 implementation: signals.py snapshots one candidate/session,
accepts exact-quote supplied proposals or cached/explicit --paid Vertex TEXT calls
in separate signal_calls/. Raw outputs saved before parsing, no automatic calls
from indexing/ingest/MCP. memories stores episodic/decision/preference/semantic;
important_now stores dated_task/someday_task/goal/followup. Separate A/B ids,
source snapshot/quote/spans and extraction artifact retained. Hard gate checks
ALL current corrected evidence; uncertain/overlap/noise/review/rejected/missing/
changed turns yield needs_review. Reads recheck trust in a consistent DB snapshot;
later corrections cannot leave public stale accepted items. Accepted source trust
is not independent semantic truth, model identity confidence or promise accuracy.

Item lifecycle pending ->done/superseded/dismissed is human-only/audited and never
reset by re-extraction. Exact proposal reindex is no-op; paraphrases may produce
distinct items (no semantic dedup claim). Relative dates remain unresolved;
due_date requires a literal quoted ISO date. MCP 0.4.0 adds three read-only tools;
status now names human_corrections/manual_comparison_verdicts/pending_review rows
explicitly, and reports effective memory trust and separate signal usage.

**129/129 tests pass** including blocked-trust combinations, multi-source gate,
quote/session validation, correction invalidation, lifecycle preservation, empty
extraction, literal dates and -S MCP subprocess reads. verify_phase2.py ran twice
idempotently on live index: supplied episodic event from user's approved quote
is accepted for A, review for B, zero invented tasks. Item ids A
d28cc8b1c6b0827a27431efed968d3aa / B f62ef4c5f6d387cc22b0d221c4544b8f.
One user correction retained unchanged, 554 source/research hashes unchanged,
transcription responses 10 ->10, signal responses 0. Backup pre_phase2.db;
evidence .runtime/verification/phase2_c9a29d982afeebb52b952b50fb111df0b0dd686fc211dbd6f09be69a524ac2ff.json.
Paid Vertex semantic extraction was NOT exercised; no semantic accuracy claim.
User live Phase 2 check plus real semantic extraction confirmation are next.
README and PHASE2_CONTRACT.md document the stages, limits and live-test steps.

2026-10-28 measured Phase 1 verification: all seven source pairs run through the
live orchestrator, both arms match the prior V4 label/status/source-span outputs.
Database now 7 recordings / 10 sessions / 160 candidate-segment rows; review A 48,
B 44 across all 80 turns. Reindex leaves counts/corrections unchanged. Real stdio
MCP subprocess checked 160 candidate segments, list/search/session/clip and exact
source spans; review CLI works with -S (no numerical/site packages). First review
CLI check failed due to unnecessary Argon/NumPy import -> removed that dependency
and verified again. Existing correction overlays retained; none fabricated.

Paid response hashes/count unchanged **10 ->10**; **554 research/source files
unchanged**. Pre-promotion SQLite backup at .runtime/backups/pre_phase1.db.
Replayable verifier: verify_phase1.py; immutable result under .runtime/verification/
phase1_5903f2326461af77b46c879201d2b7140e453a50ef686e81d3e024f5e3899412.json.
Direct ingest-dir against the approved friend review WAV/CSV recognizes the
already-indexed source SHA and skips it. Missing pairs are reported, failed
ingests remain retryable. New recording transcription requires --paid. Shell-safe
correction flags --label/--status preserve original JSON patch support. Physical
wearer attribution, resolved decision rule/flags and review status remain visible;
the wearer=account assumption is not authentication. User live test still pending.

Final Phase 1 regression: **102/102 tests pass** (including cache-only misses,
shared transcription/candidate routing, resolved projection, correction survival,
ingest dedup/retry, and -S subprocess review/correction). Repeated verify_phase1.py
passes with identical counts, 160 checked candidate segments, 554 unchanged
research/source files and paid cache 10 ->10. ShipV1-scoped git diff --check clean;
unrelated existing parent TRACKER.md whitespace was not edited. The currently
connected OpenCode MCP also returned V4 fields from get_session; its already-
running process still has the old list_sessions response shape, so disconnect/
reconnect brain2v1 via /mcps to load new list/clip summaries and policy text.

## Goal / agreed scope (2026-10-26)

Local OpenCode MCP over cited, owner-tagged sessions. Two independent Argon
candidates, shared transcription, manual comparison. Correction app last. No
memory taxonomy, task engine, music cancellation or firmware changes needed yet.
Vertex calls authorized for build/testing, conserve credits and cache responses.

## Build checklist

- [x] Read parent context and ship Markdown only; agree scope and isolation.
- [x] Standalone stage contracts/configuration and regression tests (33 initial tests).
- [x] Freeze/reproduce Argon algorithms and calibrated artifacts.
- [x] Import, recall-first VAD, pre-merge session separation and source maps (unit-tested).
- [x] Cached per-session Vertex transcription and two attribution outputs.
- [x] SQLite retrieval, review flags and correction overlay.
- [x] Local stdio MCP and OpenCode configuration/wire verification.
- [x] Orchestrator and real-audio smoke, idempotence/cost checks.
- [ ] Correction app (deferred).

## Decisions / evidence (append-only)

- 2026-10-26: All implementation and generated writes stay here. Existing data
  is referenced read-only. `.runtime/`, credentials and caches are git-ignored.
- 2026-10-26: Candidate A `argon_t8_edge_bilateral_0ms`, candidate B
  `argon_anchored_lookahead150ms`. Separate outputs and MCP views; no winner or
  fused prediction. Gemini transcript/diarization shared, no duplicate paid call.
- 2026-10-26: Segment sessions on original time BEFORE concatenating speech;
  separate transcription context for unrelated sessions. Argon is local DSP,
  Gemini Vertex is the paid transcription provider. No research agent at runtime.
- 2026-10-26: User clarified ONE pipeline graph; detector choice A/B/both at
  orchestration, separate tagged outputs, manually evaluated. Shared transcript.
- 2026-10-26: Numerical parity tests and initial regression suite: 33/33 pass.
  Frozen nested-OOF replay on 5,500 reference-selected frames exactly matches
  exp06: A tp=1501 fp=173 / owner=1619 other=3881 (92.7116% recall/4.4576% FPR),
  B tp=1520 fp=149 (93.8851%/3.8392%). This reproduces the existing screen,
  not independent real-world validation. Known sources use hash-selected held-out
  bundles; unseen recordings use the full reference fit. No automatic training.
- 2026-10-26: Import reproduced REC_0007 telemetry-tail mismatch: final CSV frame
  extends beyond partial WAV tail. Validate full frames and explicitly report
  partial tail, never shift samples or fabricate missing audio. Regression added.
- 2026-10-26: Vertex model listing initially 403 (ADC lacked quota project).
  Request-scoped google.auth quota project fixes listing; 3.7/3.8-flash both
  available. No global credential edits; no paid transcription yet.
- 2026-10-26: Real smoke on read-only REC_0008_2657.wav: 1 session, 52.768 s
  merged audio, 17 shared transcript segments, 34 candidate-specific rows.
  Exactly ONE saved Vertex 3.8-flash response: 1,768 prompt tokens, 1,263 output
  tokens, 1,238 thinking tokens. Cost is unknown until account rates are supplied,
  not falsely reported as zero. Original WAV was not copied into ShipV1.
- 2026-10-26: Moved this session into ShipV1 to load its scoped OpenCode config.
  `opencode mcp list` -> `brain2v1 connected`. Actual OpenCode Code Mode calls
  successfully listed/read the real session, returned two candidate-tagged mobile
  evidence hits, returned no evidence for an unrecorded password, and resolved
  a local source-audio URI with exact intervals. Not merely a protocol mock.
- 2026-10-26: Candidate independence strengthened: join NEVER reads the peer.
  Disagreements live in an immutable comparison sidecar and the MCP session view,
  not either pipeline's decisions/status. Live A-only/B-only/both runs produced
  identical respective joined artifact paths. No winner selected automatically.
- 2026-10-26: Paid replay / candidate swap check: both -> A -> B -> both kept
  1 recording, 1 session, 34 candidate rows and 1 saved paid response; both-run
  manifest identical. No duplicates and zero additional calls on those replays.
- 2026-10-26: Final regression command `..\.venv\Scripts\python.exe -B -m unittest
  discover -s tests -v`: **44/44 pass**. Covers original-equation parity, causal/
  bounded-lookahead filters, 30-minute gaps, short-session preservation, source
  maps, capture/tail checks, source mutation, immutable artifacts, raw-before-parse
  paid caching, independent orchestration, correction persistence/provenance,
  revision cleanup, FTS escaping and real MCP subprocess calls. MCP also starts
  with `python -S` (no site-packages / model dependencies).
- 2026-10-26: Reference isolation verification: 17/17 training WAV/CSV/marks
  hashes unchanged and both reproduced pooled TP/FP counts still match exp06.
  Git ignore confirms runtime DB/model bundles excluded. Zero WAV copies in
  ShipV1; implementation/tests/docs about 105 kB, ignored runtime under 1 MB.

## Next / honest residuals

### V4 ECAPA / uncertain-only resolver experiment (2026-10-27)

- [x] Reconstruct/load cached ECAPA strictly and measure legacy-embedding/scale checks.
- [x] Build versioned four-source gallery; preserve old registrations and all prior stages.
- [x] Add separate pause-guard adapter and uncertain-only ECAPA resolver.
- [x] Replay into V4-only folders with unchanged confident spatial labels.
- [x] Report actual scores, ablations/caveats, hashes and tests; no promotion or paid calls.

New user proposal changes backend, normalization, enrollment, primary channel and
fusion policy together. Improvements cannot be attributed to volume normalization
alone. Gain normalization is not a loudness gate, but does not guarantee immunity
to music, clipping, impostors or microphone response. The never-override-owner
rule retains a wearer=account assumption; borrowed-pendant identity is separate.

- 2026-10-27: Pure-Torch ECAPA strict-loaded 231/231 tensors. First legacy
  embedding cosine 0.999821; rebuilt legacy-three-source centroid 0.999898;
  new four-source centroid vs old 0.997849. New 639-window registration (Hindi
  79 + other sources 214/255/91) under ecapa_owner_gallery.npz; old registrations
  unchanged. Actual cached 3 s waveform scale .1x max embedding delta 3.71e-7;
  5x delta 0. Separate synthetic scale tests pass absolute 1e-6. No general
  noise/clipping/mixture immunity follows from these scale checks.
- 2026-10-27: V4 pause adapter removes owner-dominant internal-gap flags without
  changing labels or V3 code. REC_0013 nine speech turns correct with zero review;
  REC_0015 mixed turn remains reviewed. Same 72 pure spatial labels 58/4/10 each;
  review A 46 ->42, B 45 ->38. Default orchestration/MCP not changed.
- 2026-10-27: Uncertain-only Top ECAPA resolver with Front cross-check on 55
  same-wearer/account turns: both A/B **53 correct / 1 wrong / 1 uncertain**,
  account-owner detected 27/28, false account owner 0/27, wrong accepted 0;
  review A 27/55, B 25/55. Remaining wrong REC_0015 turn 2 is a policy-locked
  other decision; turn 10 remains overlap-blocked uncertain. Every locked
  owner/long-other label and original spatial owner_label was asserted unchanged.
- 2026-10-27: Separately labelled all-cluster diagnostics confirm stronger
  separation in these examples: REC_0015 wearer Top .6655 vs others .3184/.2459;
  friend/wearer Top .3565 vs likely account user beside .4416. The latter is below
  owner threshold .55: ranking improvement is not authentication. Borrowed
  conditional-account score A 3/14/0, B 3/13/1 with accepted errors 2/4, because
  locked friend-as-wearer labels are not overridden. Never present that policy
  as a solved registered-identity borrowed-pendant detector.
- 2026-10-27: **96/96 tests pass**, **523 protected files unchanged**, paid cache
  10 ->10. No installs/downloads, source/human edits, retraining or promotion.
  Outputs: evaluation_v4_ecapa_20261027/, friend review_v4_ecapa_20261027/ and
  evaluation_005.json. Full measured report ECAPA_VOICEPRINT_REPORT.md; protocol
  ECAPA_EXPERIMENT_PROTOCOL.md. Old V3/voice code remains untouched; new adapters
  avoid invalidating prior stage-code hashes. Historical mask energy-floor
  provenance recorded; no new energy gate applied.

### V3 + additive registered-voice experiment (2026-10-27)

- [x] Inspect offline model availability and gallery formats; no installs/downloads.
- [x] Add isolated V3 adapter without editing V1/V2 implementation or old replay.
- [x] Add standalone front/top turn/within-session-cluster voiceprint evidence.
- [x] Compare proposed fusion with spatial-only; separate wearer from account identity.
- [x] Replay in new folders, verify hashes/zero paid calls and run regressions.
- [x] Update reports/handoff with actual outcomes, not projected gains.

Resemblyzer loads offline on CPU. ECAPA/WeSpeaker checkpoint cache directories
exist, but speechbrain/pyannote.audio/wespeaker/torchaudio packages are absent;
cached weights alone are not a runnable backend. Existing 256-dim Resemblyzer
gallery has 623 windows from three source WAVs, separate from these evaluations.
192-dim ECAPA gallery cannot be used with a 256-dim Resemblyzer encoder.
Competitor architecture/EER and projected ~95% claims remain unverified. Proposed
thresholds are retrospective development heuristics, not biometric calibration.
No automatic MCP promotion; no person identity inferred from a spk_N label.

- 2026-10-27: V3 spatial A/B both **58 correct / 4 wrong / 10 uncertain** on 72
  scored turns; wearer detections A 28/39, B 30/39; false wearer 1/33 each; wrong
  accepted 0. Review load A 46/72, B 45/72, not proposed 38/35. Both fail the
  clean-narration zero-review gate (REC_0013 turns 7/9 flagged internal gap).
  Mixed REC_0015 turn 14 now reviewed; no timing split invented. REC_0004 excluded.
- 2026-10-27: Primary-front additive account fusion on 55 same-wearer turns:
  A **52/2/1**, B **51/2/2** (correct/wrong/uncertain), 26/28 account-owner turns
  detected, 0/27 false account owner, 35/55 reviewed each. Top diagnostic is
  46/3/6 each. Original spatial owner_label not overwritten. Exploratory voice-
  only cluster control: 42/9/4 with nine false account owners on 27 other turns.
- 2026-10-27: Borrowed-pendant hypothesis NOT solved: REC_0008 front pooled
  friend/wearer score 0.8168 > account user's 0.7910, both above 0.78. Proposed
  fusion calls all 17 turns account owner. Under conditional two-known-speaker
  identity truth: 6 correct / 11 wrong, with accepted identity errors A 2 / B 3.
  Conditional account truth is not independent named-speaker annotation. No
  automatic cross_wearer_detected claim or biometric verification asserted.
- 2026-10-27: **83/83 tests pass**; repeated full offline replay idempotent;
  **363 protected files unchanged**, paid cache 10 -> 10. No installs/downloads,
  retraining, audio copies, human-label edits or MCP/default-pipeline promotion.
  V1/V2 attribution/replay files untouched. Registered gallery/checkpoint hashes
  and all per-turn output paths are in JOIN_V3_VOICEPRINT_REPORT.md. Root output
  evaluation_v3_voiceprint_20261027/, friend evaluation_004.json. Added 5-second
  REC_0015 frame diagnostic for user listening verification. ARGON_HANDOFF updated
  with the gains, failed gate, identity confusion and next research scope.
- 2026-10-27: Final docs/CLI audit passed: local report links, all 363 protected
  hashes, paid count 10, explicit failed gate and unchanged V1/V2 handoff ledgers.
  `python -S -B main.py --help` lists standalone V3/voice stages without model
  packages. git diff --check clean. No default-pipeline or identity promotion.

### V2 join implementation / separate replay (2026-10-27)

- 2026-10-27: Updated ARGON_HANDOFF.md to make implemented V2 the first-read
  continuation point. Added current report/artifact reading order, full V1/V2
  comparisons, all 80 V2 prediction rows, exact join rules, reproduction/integrity
  evidence and targeted next research on new false wearer, false acceptance,
  mixed speech and low-VAD false noise. Clearly marks retained V1 sections as
  historical and warns MCP still holds V1; no automatic promotion occurred.
  Existing quarantine/label limitations remain. Docs checker verified both V1
  and V2 ledgers, join/model hashes, new artifact paths and metric deltas;
  git diff --check clean. Docs-only update: no inference, API calls or data edits.

- [x] Reproduce padding dilution, overlap and triage regressions with synthetic inputs.
- [x] Implement probability-weighted/tapered independent join with explicit provenance.
- [x] Replay cached artifacts only into new v2 folders; do not index/promote results.
- [x] Compare v1/v2 per recording, special cases and false-accepted/review burden.
- [x] Verify protected-file hashes, zero new paid responses and full regression suite.

User supplied ARGON's proposed rules/results. Treat them as hypotheses until this
implementation reproduces the local replay. No changes to detector/calibration
code, frozen models, source WAV/CSV or human labels. No Vertex calls or retraining.
New heuristics are not statistically calibrated uncertainty estimates. V1 evidence
and existing MCP projection must remain available unchanged during evaluation.

- 2026-10-27: Implemented VAD-weighted/tapered join V2, no changes to argon.py,
  calibration.py, detectors.py, model bundles, audio or human truth. Synthetic
  regressions first failed (8 missing-VAD-interface errors), then passed after
  implementation. Full suite now **69/69 pass**, including 20 V2-specific cases.
- 2026-10-27: Zero-cloud cached replay written separately to
  batch_six_20261027/evaluation_v2_20261027/ and friend-wearer review_v2_20261027/
  plus evaluation_003.json. Existing MCP DB was not indexed or promoted. Replay
  hashes confirm **246 protected files unchanged**, paid cache 10 -> 10 with
  identical response hashes, and identical deterministic replay outputs.
- 2026-10-27: Same 72 scored speech turns: A 45 correct/13 wrong/14 uncertain ->
  57/6/9; B 47/13/12 -> 57/6/9. Wearer detections A 14/39 -> 28/39; B 18/39 ->
  30/39 (ARGON's claimed 29 each not exactly reproduced; no tuning to force it).
  False wearer A 1/33 -> 2/33; B 2/33 -> 2/33. Review load A 51/72 -> 35/72,
  B 43/72 -> 32/72. False-accepted speech decisions 2 -> 1 in each.
- 2026-10-27: Retained regressions/residuals: friend REC_0008 turn 6 becomes a
  new false wearer; turn 9 remains false wearer and is now accepted. REC_0015
  mixed turn 14 still other/accepted. REC_0013 noise-as-words first turn remains
  other (max VAD ~0.546), now review-flagged. REC_0020 turn 1 becomes noise despite
  wearer truth, flagged review; turn 3 remains other, review-flagged. REC_0004 is
  replayed but not scored. These are retrospective heuristic improvements on
  reviewed data, not proof of universal acoustic correctness or new calibration.
  Full measured report: JOIN_V2_REPORT.md and versioned SUMMARY.md/V1_VS_V2.csv.

### Six-recording evaluation request (2026-10-27)

- 2026-10-27: Created `ShipV1/ARGON_HANDOFF.md` as the self-contained research
  continuation brief: exact frozen-model/parity evidence, inference vs join/STT/
  triage separation, all seven compact per-turn ledgers (80 rows), human label
  provenance, ambiguous mounting/anomaly/mixed/noise exclusions, artifact/code
  paths, no-repeat commands and prioritized diagnostic hypotheses. Records that
  prior development exposure and B-assisted blank labels are not blind test data.
  Docs-only checker `.runtime/handoff_docs_check.py` passed all seven ledgers /
  80 rows against original predictions and interpreted truth, model/code hashes,
  key paths and unchanged authoritative human CSV hashes. No model, firmware,
  evaluation labels or paid calls changed. No follow-up research launched here.

- 2026-10-27: Read all six per-recording manual CSVs and all six interval CSVs
  manually. Combined CSV remained blank; per-recording edits are authoritative.
  User explicitly says blanks mean B correct. Manually interpreted REC_0019
  turn 9 typo 'onwer' as owner. REC_0015 turn 14 'me (haan be) rest is other'
  means mixed-speaker content, with no exact boundary supplied—not simultaneous
  overlap inferred or an entire turn forced to owner. Original edited CSVs kept
  byte-identical; source hashes recorded in evaluation_20261027/summary.json.
- 2026-10-27: User retracts definite-worn setup for REC_0004: may have been
  hanging, user speaking close rather than wearing. Supersedes earlier definite
  wearer-hello failure interpretation; setup is UNKNOWN, so five turns excluded
  from worn-attribution scores. REC_0019 remains in results; user suspects an
  anomaly, but that is not established and not a reason to silently exclude it.
- 2026-10-27: Saved explicit hand-interpreted 63-row mapping, normalization audit
  and SUMMARY.md in batch_six_20261027/evaluation_20261027/. Arithmetic verified:
  55 single-speaker speech turns (exclude 5 unknown-mount, 1 mixed and 2 noise).
  Both A/B: 38 correct / 11 wrong / 6 uncertain. A wearer detection 12/28 and
  false-wearer 0/27 other-speech turns; B 14/28 and false-wearer 1/27. On REC_0015
  A 11 correct/1 wrong/3 uncertain; B 10/2/3 (plus one separate mixed turn).
  REC_0019 A 1/7/1, B 1/6/2; REC_0020 A 0/3/2, B 2/3/0. Do not compare these
  small turn metrics directly with legacy selected-frame research percentages.
- 2026-10-27: Separate errors retained: REC_0013 first turn is user-labelled
  noise but returned words and other attribution; this is STT/noise handling,
  not a false wearer-positive. REC_0015 turn 14 misses wearer 'haan be' inside
  an otherwise other-speaker turn. REC_0020 also misses three wearer turns, so
  music failures cannot safely be dismissed as only a REC_0019 anomaly. No
  automatic winner, retraining, threshold changes, MCP corrections or API calls.

- [x] Confirm all six WAV/CSV pairs exist (100.0, 56.8, 24.65, 29.9, 116.65, 42.55 s).
- [x] Preserve user context; note REC_0004's wearer hellos contradict old other-only truth.
- [x] Run frozen A/B with recording-held-out bundles for reference captures.
- [x] Export per-recording transcripts, full-frame tracks and blank human review files.
- [x] Verify source hashes, paid-call accounting and export regression tests.

- 2026-10-27: At user's request launched six parallel general-agent workers,
  one per recording, using the existing pipeline/export scripts only. Shared
  paid-call cache + exclusive locks prevent duplicate submissions for overlapping
  work with the already-started batch. No model changes or answer injection.
- 2026-10-27: Export/batch regression suite **49/49 pass**. New tests verify full
  frame-track coverage, preservation of interval ground truth, user-context
  isolation, unchanged sources and honest blocked-stage reporting.
- 2026-10-27: All six parallel workers completed; outputs compiled under
  `.runtime/reviews/batch_six_20261027/`. Per-recording transcript turns /
  A-vs-B label disagreements: REC_0013 10/0, REC_0015 16/2, REC_0019 9/1,
  REC_0020 5/2, REC_0003 18/1, REC_0004 5/0. Total 63 shared turns / 126
  candidate derivations, nine sessions, 12 detector streams / 14,822 frame rows.
  Held-out status verified for REC_0013/0003/0004. Others use frozen full fit.
- 2026-10-27: Source integrity: all 12 original WAV/CSV hashes unchanged.
  No recording copies, model fitting, prediction overrides, or automatic truth.
  Paid responses 1 -> 10 (nine new session calls, shared by A/B); worker replays
  left total at 10. Total across initial smoke + batch: 11,727 input / 6,218
  output / 9,233 thinking tokens. Prices unset, so actual dollars not claimed.
- 2026-10-27: Saved ALL_RESULTS.md, combined ALL_RECORDINGS_manual_review.csv
  (63 blank labels), per-recording manual_review.csv and manual_intervals.csv,
  plus full-timeline frame tracks for noise/silence/missed-speech review. Human
  edits remain protected; combined and individual sheets are not auto-synced.
- 2026-10-27: Visible residual, not fixed to fit expectations: REC_0004 hello
  turns 3/4/5 are transcribed but both models label them other/accepted; REC_0019
  has zero wearer-labelled turns in either model (A 8 other/1 uncertain, B 7
  other/2 uncertain). REC_0003 has zero wearer-labelled transcript turns, but full
  frame tracks still need negative/noise audit. Await human timing/turn labels;
  no accuracy scores or winner selected from descriptions alone.

### Current manual-review request (2026-10-27)

- [x] Confirm REC_0008_2657 WAV (11,289,644 bytes) and CSV (70,415 bytes) exist.
- [x] User explicitly authorizes copying this WAV/CSV into an isolated ignored
  review folder (exception to the prior no-recording-copies default).
- [x] Run both candidates on copied inputs, export inspectable results and
  confirm original/copy hashes plus no additional paid transcription.

- 2026-10-27: Copied the specifically requested WAV/CSV pair to
  `.runtime/reviews/REC_0008_2657_20261027/`. Both copies SHA-256-identical to
  originals, which remain unchanged (`source_hashes.json`). Re-ran the same
  pipeline with both detector selections on this copied input. Shared cached
  Vertex response reused: saved paid responses 1 -> 1, zero additional calls.
- 2026-10-27: Review export has 17 shared transcript segments, separate A/B
  transcript JSON, detector JSON, 1,176 frame rows per candidate, Audacity label
  tracks, side-by-side RESULTS.md, comparison.json and blank manual_review.csv.
  Two segment-label disagreements (rows 2 and 15: A uncertain/B owner).
  No manually scored accuracy or selected winner. Manual CSV never overwritten.
- 2026-10-27: Regression suite **46/46 pass**, including review export isolation
  and preservation of a modified manual CSV across repeated exports. Parent
  captures/code and the sibling ship project were not modified.
- 2026-10-27: IMPORTANT user ground-truth context correction: REC_0008_2657 was
  recorded with the FRIEND wearing the pendant and the user walking beside him.
  Neither pipeline uses registered voice, embeddings, gallery.npz or voiceprint.
  Their Gaussian spatial templates ARE fitted on earlier labelled recordings;
  cross-wearer transfer is not validated. This is a cross-wearer manual-evaluation
  condition, not evidence of identifying the account owner. Earlier chat table's
  "Me" shorthand was misleading: wearer-positive refers to the friend here.
  Saved recording_context.json alongside the immutable review outputs. No
  segment truth or speaker-cluster mapping guessed; no model outputs changed.
- 2026-10-27: User manually labelled turns 4/5/8/11/14/15/16/17 as wearer and
  turn 9 as other. Recorded these nine in manual_review.csv and immutable
  human_labels_001.json; other eight turns remain unverified. Checked row-ID/
  turn mapping and computed partial_evaluation_001.json: A 0 correct binary
  decisions / 2 wrong / 7 abstentions; B 1 correct / 2 wrong / 6 abstentions.
  Both reverse turns 4 and 9; B correctly labels turn 15. Every one of these
  nine had needs_review in both pipelines. This is a user-selected partial
  subset, NOT whole-recording accuracy or evidence of a general winner.
  Human labels kept evaluation-only: no model tuning, retraining or changes
  to original candidate outputs / MCP correction overlay.
- 2026-10-27: User confirms unmentioned turns were correct. Completed all 17
  transcribed-turn truth labels in manual_review.csv and human_labels_002.json,
  preserving the earlier partial snapshot. Explicit interpretation for turn 2:
  confirms B's definite wearer label, while A abstained. Verified truth totals
  11 wearer / 6 other. evaluation_002.json: A 7 correct / 2 wrong / 8 abstentions;
  B 9 correct / 2 wrong / 6 abstentions. Both wrong decisions remain turns 4/9.
  These are turn counts on one cross-wearer clip, not frame-level benchmark
  accuracy, full-audio coverage or proof of general superiority. No training or
  original predictions changed; no paid calls.

- User manually compares the real outputs; no accuracy/winner claim for the smoke.
- Current triage is deliberately conservative: A has 2 accepted/15 needs_review,
  B 3 accepted/14 needs_review on 17 shared street segments. These are triage
  counts, NOT measured accuracy. Review policy needs real-use evaluation.
- App remains deferred. CLI correction overlay exists; no HTTP correction API or
  phone UI yet. MCP tools are read-only. Local audio URI + spans, not hosted clips.
- No semantic search, wall-clock editing, cross-file stitching, scheduler,
  retention/deletion job or firmware port/flash. No need to change capture firmware
  for current server processing. Loud-music work stays deferred.
- Parent tracker/spec deliberately NOT updated: user's writes-only-in-ShipV1 rule.

---

### Phase 5.3 - First real multi-subject capture session (2026-11-23)

- Captured 9 real subjects, `sub_00011` .. `sub_00019`, all with one phone-mic
  enroll file (`research_data/<subject>/enroll/`, 16 kHz mono PCM16,
  17.1-40.1 s each). Pendant test recordings are 48 kHz stereo PCM16.
- Test recordings received for 7 of 9 subjects (`sub_00012`, `14`, `15`, `16`,
  `17`, `18`, `19`); `sub_00011` and `sub_00013` have enroll only, no test WAV
  exists anywhere on the PC (checked `research_data/`, `.runtime/ingest_chunks/`).
- Test durations: 27.9 s, 36.8 s, 40.3 s, 42.8 s, 46.2 s, 54.7 s, 55.3 s
  (total 304 s). All RIFF sizes consistent, no `.part` leftovers, no truncated
  transfer, filename tag == `.meta.json` subject/mode in every case.
- `brain2.db` untouched by research ingest (32 recordings / 18 sessions /
  208 segments / 0 review / 1 correction before and after).
- Measured level/saturation (samples >= 32700, i.e. the +18 dB soft limit rail):

  | subject | rms dBFS | samples at rail | 100 ms frames with rail |
  |---|---|---|---|
  | sub_00012 | -10.8 | 1.2 % | 40 % |
  | sub_00014 | -10.6 | 1.5 % | 34 % |
  | sub_00015 | -9.6 | 4.4 % | 36 % |
  | sub_00016 | -6.7 | 10.5 % | 63 % |
  | sub_00017 | -4.5 | 21.8 % | 89 % |
  | sub_00018 | -6.7 | 9.6 % | 69 % |
  | sub_00019 | -4.0 | 24.0 % | 93 % |

  Frozen `captures/field_*` corpus for comparison: median rms -24.3 dBFS,
  median sample-at-rail 0 %, worst file 6.9 %. So the last four subjects are
  hotter than anything in the training/eval corpus.
- `WAV_GAIN = 8.0f` (+18 dB with tanh soft limit) in `pendant_v1.ino` is the
  frozen training chain and must not change without breaking ARGON parity, so
  the only lever is wear position / speaking distance. No code change made.
- Mean |ILD| in the new files is 0.26-0.62 dB, in the same range as the field
  corpus (median 0.20 dB), so the spatial cue is not collapsed by the
  saturation at frame level - but the saturating files should be flagged in any
  accuracy table.
- Items still missing for a paper-grade set: >=60-120 s of test audio per
  subject, test audio for `sub_00011` / `sub_00013`, and a re-take or explicit
  caveat for the four saturating subjects.

### Phase 5.4 - Isolated evaluation of the first real set (2026-11-23)

- Verified the 9-subject set read-only, then ran the real stage graph in isolation:
  per-subject `SHIPV1_RUNTIME=research_eval/2026-11-23/<subject>/runtime`, no
  `store.index`, no paid calls, main `.runtime/` untouched. New ignored dir
  `research_eval/` (added to `.gitignore`).
- Scripts: `research_eval/run_eval.py` (import -> VAD -> sessions -> both ARGON arms
  -> V3 -> V4 -> comparison), `research_eval/ecapa_id_all.py` (9-way closed-set
  identification), `research_eval/score_spatial.py` (ARGON score vs ECAPA proxy, 3 s
  windows / 1.5 s hop, AUC). Report: `research_eval/2026-11-23/REPORT.md`.
- Closed-set ECAPA identification against the 9 enroll galleries: **front 6/7,
  top 7/7**. Only error is `sub_00018` on the front channel, a 0.0001 tie
  (0.5422 vs 0.5423 with `sub_00011`) on the shortest enrollment (17.4 s).
  Cosines to the true subject 0.46-0.69, runner-up 0.34-0.44.
- Spatial physics vs ECAPA proxy per file: AUC 0.62, 0.74, 0.79, 0.89, 0.96, 0.96,
  0.99. Pooled over 191 windows with the consensus proxy: arm A (t8_edge) 0.759,
  arm B (anchored 150 ms) 0.766 - the two arms are within 0.007.
- Negative but important: Silero VAD marks **100 % of every campus recording as
  speech** (0 silence gaps), so sessions = 1 and turns = 1 per file and both arms
  return `uncertain` with `speaker_boundary_or_mixed_presence` and
  `multi_utterance_merged_turn`. Turn-level attribution is impossible without ASR;
  the turn boundaries and clusters come from the Gemini transcript stage.
- `sub_00011` / `sub_00013` missing test audio explained: (a) a 44 B stub chunk is
  deleted by `uploadStep()` before upload, and (b) `wipeAllRecordings()` at boot
  destroys anything not yet shipped. The reset chunk sequence proves three boots
  (`REC_00001` appears for 00012, 00014 and 00017), so 00013's file existed and was
  wiped. No copy exists on this machine.
- Side effect to decide on: two untagged 60 s / 58 s chunks recorded at 10:02:24Z and
  10:02:54Z (just before `sub_00011`) went through the **normal** ingest path when
  the phone flushed at 12:46-12:48Z. `brain2.db` went 32/18/208 -> 34/20/268 and the
  server made 2 cached Vertex transcription calls for them. Not research-tagged, so
  the research redirect correctly did not fire. Nothing deleted; purge pending a
  user decision.

### Phase 5.5 - Full pipeline with real ASR on 3 files (2026-11-23)

- Ran the complete normal graph (import -> VAD -> sessions -> **paid Gemini
  transcription** -> both ARGON arms -> V3 -> V4 -> ECAPA voiceprint clusters ->
  ECAPA resolution -> comparison sidecar) on `sub_00012`, `sub_00014`,
  `sub_00018`, each with its own `SHIPV1_RUNTIME`. 3 Vertex calls total, cached
  under each subject's runtime. `brain2.db` untouched (34/20/268 before and
  after), main `.runtime` untouched.
- Output per subject in `research_eval/2026-11-23-full/<subject>/`:
  `lines.md` (readable table), `lines.csv` (same + empty `your_verdict` /
  `actually_wearer` columns for human marking), `lines.json` (everything,
  including per-line front/top ECAPA cosines), plus the raw stage artifacts.
  Combined `all_lines.csv` has all 51 lines.
- Script: `research_eval/full_run.py`. Uses the subject's own enroll gallery as
  the ECAPA reference, not the legacy 4-source owner gallery.
- Results: 16 / 19 / 16 lines. A/B disagreements only on `sub_00014`
  (3 raw, 2 after ECAPA resolution) - the 150 ms lookahead arm differs on 2 of
  51 lines in total. ECAPA resolution changed 1 / 3 / 2 lines.
- Found and fixed a bug in my own exporter: both arm columns were read from arm
  A, hiding every A/B difference. Re-ran from cache, no extra cost.

### Phase 5.6 - Human-scored accuracy on the 3 full runs

- Owner marked, by ear, the lines that were wrong or that the system abstained on but
  a human could still resolve: `sub_00012` owner 10,13 / other 1,9,14; `sub_00014`
  owner 7,18; `sub_00018` owner 5,6,9 (10 lines of 51). Unmarked lines are accepted as
  "correct or too mixed to resolve".
- `research_eval/score_marks.py` -> `2026-11-23-full/SCORING.md`, `scored.csv`,
  `scoring.json`.
- Arm A (`t8_edge_bilateral_0ms`): 29/34 decided correct = **85.3 %**, 5 confident
  errors of 51 lines, 17 abstentions (33 %), right-or-abstained 46/51 = 90.2 %.
- Arm B (`anchored_lookahead150ms`): 30/34 decided correct = **88.2 %**, 4 confident
  errors, 17 abstentions, right-or-abstained 47/51 = 92.2 %.
- All 5 arm-A errors are speaker-cluster problems, not spatial-score problems:
  `sub_00012` lines 10/13 are `spk_4`, the same cluster the system calls owner on
  lines 5-8 (an intra-cluster majority vote would fix both); `sub_00018` lines 5/6 are
  `spk_3`, almost certainly the same person as `spk_2` (a cluster merge would fix
  both); `sub_00014` line 7 is genuine wearer-over-bystander overlap.
- Correction to Phase 5.4: the ECAPA closed set has **10** galleries, not 9 -
  `sub_00011..sub_00019` plus `sub_01` (an earlier enrollment). File-level ID was
  7/7 on the top channel against those 10. Per-line "is this the wearer", however,
  is only 3/8 (top) and 2/8 (front) on the 10 marked lines, so the voiceprint column
  in the line tables is a weak hint, not evidence.

### Phase 5.7 - ECAPA is owner-only, and per-cluster is the right granularity

- Owner rule confirmed and enforced: ECAPA compares a recording to ONE registration - the
  participant who wore the pendant. No other participant is ever scored. `other` simply
  means "not this wearer". The 10-way argmax that produced labels like `sub_00019` was a
  diagnostic in my eval scripts only; it is no longer used for any decision and is no
  longer reported as a metric.
- Fixed the latent gallery bug: `orchestrator.run` no longer calls
  `ecapa_enrollment.build()` unconditionally. New `brain2/research.py`
  (`subject_from_source`, `enroll_wav`) and `ecapa_enrollment.build_subject(subject)`
  give a per-participant registration; `orchestrator.owner_gallery(source)` picks the
  participant's own enrollment for research files and the account-owner gallery for
  everything else, and raises if a research subject has no enrollment instead of
  silently scoring them against the account owner. `run()` now records
  `owner_gallery` and `owner_subject` in the manifest, and accepts an explicit
  `gallery=` override. All 144 unit tests pass.
- Re-ran 12/14/18 with owner-only ECAPA on every line (`research_eval/full_run.py`) and
  added `research_eval/cluster_ecapa.py` for the per-cluster view. New columns:
  `ecapa_owner_sim_front/top`, `ecapa_voiced_s`, `ecapa_owner_verdict_A/B`. No
  multi-person column remains.
- Key finding: **per-line ECAPA is the wrong granularity.** The same lines that score
  0.07-0.47 per line score 0.64-0.70 when pooled over their diarized cluster
  (`sub_00012` spk_4 22.95 s -> 0.697/0.640; `sub_00014` spk_2 21.8 s -> 0.641/0.680;
  `sub_00018` spk_2 19.54 s -> 0.591/0.554). Short cross-channel segments (phone
  enrollment vs pendant capture) are simply too thin to embed. The shipped pipeline
  already pools by cluster, so it was already right; my per-line diagnostic was not.
- Scoring variants against the owner's 10 marks (`research_eval/score_marks.py`):
  V1 as shipped 5 wrong / 85.3 % decided (A), V3 per-line ungated 6 wrong on the marked
  lines (worse - its 76.5 % aggregate is an artefact of assuming unmarked lines correct),
  V4 cluster-level owner verdict applied to every line **3 wrong / 93.2 % decided (A) and
  2 wrong / 95.5 % decided (B)**. On the 10 marked lines V1 is 0 correct / 5 wrong /
  5 abstained and V4 is 4 correct / 3 wrong / 3 abstained.
- Remaining errors are diarization, not voice or physics: `sub_00018` lines 5/6 are
  `spk_3` (2.9 s, 0.202 -> other) but the owner says they are the wearer, and `spk_3` is
  almost certainly the same person as `spk_2` (line 7 says "hum log" as `spk_2`);
  `sub_00014` line 7 is `spk_1` (cluster 0.46 -> uncertain) where the owner says wearer.
- Not changed: `ecapa_resolution.eligible()` still only overrides `uncertain` segments,
  because "never changes locked spatial labels" is a standing rule. V4 requires widening
  that scope - a design decision for the owner, not a bug fix.

### Phase 5.8 - Missing-recording fixes, 5s button SD wipe & full pipeline on all 7 subjects (2026-11-24)

- **Firmware (`firmware/pendant_v1/pendant_v1.ino`, compiled clean: `988,583` B flash, `89,876` B RAM)**:
  - Removed unconditional `wipeAllRecordings()` and `prefs.putUInt("seq", 0)` at boot so unshipped recordings survive power cycles, brownouts, or watchdog resets.
  - Added `repairUnclosedWavsAtBoot()`: patches RIFF/data sizes on any WAV interrupted by a reset before `closeChunk()`, removes 0-sample (<=44 B) stubs, and logs `esp_reset_reason()` to Serial + phone log (`BOOT reset=... seq=... pending=... repaired=...`).
  - Added **5-second hold on `PIN_BTN` (GPIO 7)** to manually wipe the SD card (`REC_*` and `STUCK_*`), reset `seq=0`, and blink **5 red indications** (`blinkWipeDone()`). Short press (<5 s, on release) still toggles Pause/Resume.
  - Prevented 0-sample stub creation by only calling `openNextChunk()` when `pcmRing` has audio ready, and immediately removing a 0-byte chunk if closed before any audio arrived.
  - Fixed `uploadStep()` status check to use `resp.indexOf("HTTP/1.1 200") >= 0` so an in-flight JSON state line preceding the status line never causes a false rejection; restricted `noteUploadFailure()` (`STUCK_*` quarantine) to SD read failures rather than Wi-Fi drops; gated all state fields on `cmd_seq >= lastPhoneCmdSeq`.
- **Android App (`PendantReceiverServer.java`, `MainActivity.java`, rebuilt -> `brain2-relay-latest.apk`, `97,106` B)**:
  - Prevented filename collision overwrites on the phone (`destFile.exists() && destFile.length() != received` now appends `_${nowMs}` before `.wav` / `_<subject>_<mode>.wav` while keeping same-length retries idempotent).
  - Auto-schedules queue sync in `onCreate()` when pending WAVs exist on startup; stopped deleting local WAVs on `HTTP 400:`.
- **Server (`brain2/server_api.py`, `brain2/research.py`, 11/11 `test_server_api.py` pass)**:
  - Fixed `parse_multipart()` binary truncation bug (`part.strip()` was stripping trailing `0x20`/`0x09`/`0x0a`/`0x0d` bytes from WAV payloads).
  - Added safety-net redirect in `/api/v1/ingest-chunk` for research-tagged filenames (`parse_research_filename`) and collision disambiguation (`_<sha256[:8]>.wav`) in `_save_research_payload()`.
  - Updated `research.enroll_wav()` to pick the latest `.wav` when a subject has multiple enrollments instead of raising.
- **Full pipeline on all 7 subjects (`sub_00012`..`sub_00019`, 120 lines total in `research_eval/2026-11-23-full/all_lines.csv`, `brain2.db` untouched)**:
  - Clipping (`sub_00019` 15.2%, `sub_00017` 14.0%, `sub_00016` 5.9%) did **not** break Gemini ASR (coherent Hinglish transcripts, 0 faint lines on `sub_00019`).
  - Clipping **did** compress cluster-level ECAPA similarities: clean/mild files (`12, 14, 15, 18`) all have a clear owner cluster (`0.591-0.697`), whereas heavily clipped `sub_00016` (max `0.532`) and `sub_00019` (max `0.522`) fall just below the `0.55` top threshold (`sub_00017` is marginal at `0.587`).
  - Kept `ecapa_resolution.eligible()` at V1 (`uncertain`-only) as agreed.

### Phase 5.9 - Second field batch (2026-12-07): 16 new subjects, parallel runner

- Finder's `full_run.py` was fixed for multi-chunk subjects: it hardcoded the
  2026-11-23 gallery folder and took only `glob(...)[0]` of each subject's test
  files, so 11 subjects with two chunks each would have silently lost one.
  Galleries now come from `ecapa_enrollment.build_subject(subject)` and every
  `test/*.wav` is processed; outputs are named `<stem>.lines.csv|.md|.json`.
- ECAPA crash fixed: a line with >= 400 samples passed the old guard but its
  feature map (4 frames) was smaller than the conv padding, raising
  `Padding size should be less than the corresponding input dimension`.
  Floor raised to `MIN_EMBED_SECONDS = 0.5`, measured not guessed: truncating
  below 0.5 s gives an embedding that disagrees with its own full-length version
  (cos 0.64-0.78 at 0.05-0.25 s vs 0.93+ from 0.5 s).
- `brain2/ecapa.py` thread cap raised 2 -> 6 (`SHIPV1_TORCH_THREADS` override):
  119 -> 70 ms per 1 s embed, and **bit-identical output** (max |delta| 0.0).
- `full_run.py` gained `--parallel N`. It must be PROCESSES, not threads, because
  `SHIPV1_RUNTIME` lives in `os.environ` and threads would write one subject's
  transcript cache into another's folder. Each child sets its own runtime and a
  divided thread budget; `all_lines.csv` is rebuilt sorted so output order is
  independent of scheduling.
- Verification: re-ran 4 subjects/8 files with `--parallel 4` and diffed against
  the serial run. All 26 shared columns identical on all 171 rows; the only
  change is the new `source` column. Parallel path is byte-identical.
- Run: 16 subjects (`sub_00020`-`sub_00040`), 27 test files, **536 lines** onto
  `research_eval/2026-12-07/all_lines.csv`. `brain2.db` untouched, no
  `store.index`, transcripts cached per subject.
- Cluster-level ECAPA health (pooled, the metric the pipeline actually uses):
  wearer cluster 0.59-0.82 on all 16 subjects, i.e. the December batch separates
  better than the November one. ECAPA's best cluster matches ARGON's owner
  cluster on 12/16; the exceptions to scrutinise when marking are `sub_00021`,
  `sub_00028`, `sub_00030` (and `sub_00022`/`sub_00031` have a narrow gap between
  the top two clusters, so a split may hide the wearer).
- CORRECTION: an intermediate check reported "58 lines where ARGON says owner but
  ECAPA says other". That was computed from the per-line `ecapa_owner_sim_top`
  column, which systematically understates (short lines drag it down). With the
  pooled per-cluster value the same clusters score 0.68-0.78. Per-line similarity
  is a diagnostic only; the pipeline's decision uses the pooled value.
- Not yet done: human marking and scoring. Label/tag verification lands after
  the pipeline run, as agreed.

### Phase 5.10 - Exhaustive ground-truth evaluation on 16 subjects / 536 lines (2026-12-07)

- Owner exhaustively marked all 536 lines in `research_eval/2026-12-07/all_lines.csv`
  (`231` owner, `303` other, `2` mixed; human marking tolerance ~+-2%). Backed up
  verbatim to `all_lines.human_marked.backup.csv`.
- Corrected the earlier model's cross-file summary bug: `spk_1..spk_4` are numbered
  per session/file, not across two files of the same subject. Evaluated per file,
  the joint session-cluster score (`0.70 * ECAPA_top_sim + 0.30 * ARGON_owner_share`,
  plus split-cluster merge when two clusters in the same session are within 0.05 of
  max_ts with `ts >= 0.55` and `share >= 0.45`) identifies the true wearer cluster in
  **27 / 27 recordings (100 %)**.
- Theoretical ceiling (`speaker_raw` oracle cluster purity on Gemini diarization):
  **91.4 %** (`488 / 534` lines).
- Results across all 534 non-mixed lines (`research_eval/score_batch2.py` ->
  `research_eval/2026-12-07/SCORING.md`, `scoring.json`):
  - `ARGON_raw_A` (spatial physics alone): **75.4 %** decided accuracy (`69.3 %`
    coverage, `83.0 %` non-error rate).
  - `Shipped_V1_A` (ARGON + owner-only ECAPA on uncertain turns): **78.5 %** decided
    accuracy (`77.3 %` coverage, `83.3 %` non-error rate).
  - `Cluster_Override_A` (fixed 0.55/0.40 cutoffs per cluster): **84.1 %** decided
    accuracy (`91.8 %` coverage, `85.4 %` non-error rate) - suffers from calling
    two clusters `owner` in the same session when a bystander has ~0.56 similarity.
  - `SingleWearer_Cluster` (enforcing the physical constraint of 1 wearer per
    session + split-cluster merge): **90.5 %** decided accuracy (`466 / 515`),
    **96.4 %** coverage (only `19` abstentions of `534` lines = `3.6 %`),
    **90.8 %** non-error rate, and **87.3 %** overall accuracy (`88.0 %` with ARGON
    fallback) - within **0.9 %** of the 91.4 % diarization ceiling.

### Phase 5.11 - Final Unified Research Conclusion Across All 25 Enrolled / 23 Active Subjects (2026-12-07)

- Unified all project evaluation data into `research_eval/FINAL_RESEARCH_CONCLUSION.md`:
  - Original field corpus (`brain2.db`): 32 recordings, 18 sessions, 208 segments.
  - Multi-subject campus dataset (`research_data/`): 25 enrolled subjects, 23 active
    wearers with test audio, 34 noisy campus recordings, 656 spoken lines (573
    human-verified clean lines across Batch 1 + Batch 2).
- Head-to-head comparison on all 573 human-verified campus lines:
  - 1-Mic Per-Line Voiceprint (Competitor A, front ECAPA per turn): **71.7 %** decided
    accuracy, **59.2 %** overall accuracy, misses 60.8 % of owner lines (`121` FN).
  - 1-Mic Cluster Voiceprint (Competitor B, front ECAPA fixed `.50/.40`): **83.7 %**
    decided accuracy, **68.1 %** overall accuracy, `59` False-Owner errors (`2x` worse
    than Brain2) and `107` abstentions.
  - Brain2 Layer 1 (`2-Mic ARGON Physics Only`, 0 enrollment): **75.8 %** decided
    accuracy, **83.1 %** non-error rate from 50 ms stereo geometry alone.
  - Brain2 Layer 2 (`Shipped V1`, ARGON + uncertain-only ECAPA): **79.0 %** decided
    accuracy, **78.0 %** coverage.
  - Brain2 Layer 3 (`Joint 2-Mic ARGON + Dual-Mic Cluster ECAPA + Split-Merge`):
    **90.0 %** decided accuracy across all 573 lines (**90.5 %** on Batch 2), **86.7 %**
    overall accuracy (**87.8 %** with line ARGON fallback), **96.3 %-98.6 %** coverage,
    and **100 %** primary-wearer identification across recordings - within **~1 %** of
    the **91.4 %** theoretical Gemini diarization ceiling.

### Phase 6.0 - ShipV2 Production Milestone Built & Verified (`ShipV1/ShipV2/`, 2026-12-07)

- Created standalone production pipeline folder `D:\projects\brain2v2\ShipV1\ShipV2\` with:
  1. **Unified Blended Spatial Stream (`brain2_v2_blended` in `ShipV2/brain2/detectors.py`)**:
     Blends the 0 ms bilateral edge margin and 150 ms anchored lookahead margin at the
     frame level (`0.5 * m0 + 0.5 * m1`, threshold `0.0`) into a single canonical
     candidate (`brain2_v2_blended`), eliminating the duplicate A/B pipeline runs,
     halving SQLite segment storage, and cutting downstream LLM signal-extraction calls
     in half (`50 %` savings).
  2. **Layer 3 Joint Session-Cluster Biometric + Spatial Resolution
     (`ShipV2/brain2/ecapa_resolution.py`)**:
     Pools all diarization clusters in the session (`0.70 * ECAPA_top_sim + 0.30 *
     cluster_spatial_share`), enforces the physical single-wearer constraint
     (`v2_primary_wearer_cluster`), automatically merges diarization splits of the wearer
     (`v2_split_wearer_cluster_merged`), resolves non-wearer clusters to `other`
     (`v2_non_wearer_cluster`), and falls back cleanly to blended line-level spatial
     physics (`spatial_line_fallback`) on short/unenrolled turns.
  3. **End-to-end verified** on `sub_00031/REC_00030` (`14/14` decided lines = **100 %**
     decided accuracy, 0 false owners, 0 missed owners, single `brain2_v2_blended`
     candidate indexed cleanly into SQLite).
