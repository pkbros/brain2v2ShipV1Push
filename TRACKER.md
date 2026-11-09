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
