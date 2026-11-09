# ShipV1 — local conversation memory over MCP & HTTP companion API

One pipeline, two swappable owner detectors. The user compares the candidates;
the system never chooses a winner. All 4 prototype phases are built and verified:
Phase 1 (V4 + ECAPA Live Pipeline & MCP), Phase 2 (Memory/Actions & Trust Gate),
Phase 3 (Local HTTP API & Phone Simulator), and Phase 4 (Minimalist Android Relay App).

## Run on this machine

### Phase 4 Minimalist Android Companion App (`android_app/`)

Battery-first design: the ESP32-S3 pendant sends closed session files (`REC_*.wav` + `.csv`)
directly to the phone (`http://<phone-ip>:8080/upload`) and sleeps its radio immediately.
The phone stamps exact wall-clock time (`wall_start_ms`), queues chunks locally on the phone
(`pending_chunks/`), and forwards them to the PC server (`POST /api/v1/ingest-chunk`) with
automatic retry. It also provides a 1-screen UI for the Review Queue, `[ ▶ Play ]` audio clip
streaming, and 1-tap `[ ✓ Owner ] / [ Other ] / [ ✕ Noise ]` corrections.

Build the standalone APK 100% offline using the existing `D:\Android` toolchain:

```powershell
$env:JAVA_HOME="D:\Android\jdk17"
$env:ANDROID_HOME="D:\Android\sdk"
$env:GRADLE_USER_HOME="D:\Android\.gradle"
& "D:\Android\gradle-8.7\bin\gradle.bat" -p android_app assembleDebug --offline
```

Output APK (**28 KB**, zero external library bloat):
`D:\projects\brain2v2\ShipV1\android_app\app\build\outputs\apk\debug\app-debug.apk`

Install onto a USB-connected Android phone (or copy `app-debug.apk` to the phone):
```powershell
& "D:\Android\sdk\platform-tools\adb.exe" install -r android_app\app\build\outputs\apk\debug\app-debug.apk
```
*(When running the PC server for the phone over LAN, bind to `0.0.0.0`: `..\.venv\Scripts\python.exe -B main.py serve --host 0.0.0.0 --port 8765`.)*

### Local HTTP API & Phone Simulator (Phase 3)

The server and the permanent `brain2.mind2.xyz` tunnel are **not** auto-started
at boot. Manual start/stop/verify steps (and how to re-enable auto-start):
`..\MANUAL.md` §9.

Run the local server (pure Python standard library, zero extra dependencies):

```powershell
# Start local HTTP server on http://127.0.0.1:8765
..\.venv\Scripts\python.exe -B main.py serve --port 8765

# In another terminal, run the automated phone simulator selftest:
..\.venv\Scripts\python.exe -B simulate_phone_app.py --server http://127.0.0.1:8765 selftest
```

API endpoints:
- `GET /api/v1/status`: Local index counts, review queue size, memory counts, token usage.
- `GET /api/v1/review-queue?candidate=both&limit=20&grouped=true`: Paginated review turns with provenance and candidate views.
- `GET /api/v1/clip/<segment_id>`: Streams dynamic trimmed playable 48 kHz stereo WAV audio for the exact source spans of that turn. Pass `?format=json` for metadata only.
- `POST /api/v1/correct`: Applies one-tap human correction overlays (`label`, `status`, `text`).
- `POST /api/v1/ingest-chunk`: Ingests recording chunks via JSON or multipart form-data, supporting `wall_start_ms` (phone clock) so queries like *"Tuesday at 11 AM"* work.

Run Phase 3 verification (offline, zero cloud calls, preserves 554 protected files):
```powershell
..\.venv\Scripts\python.exe -B verify_phase3.py
```

### Natural-language recall — calling-AI workflow (MCP 0.4.1)

MCP guides the connected AI through its initialization instructions, the
`brain2://policy` resource and tool descriptions. Reconnect brain2v1 to reload
the guidance. MCP remains deterministic I/O: no internal LLM, synonym dictionary,
embedding search, automatic query rewrite or new paid call.

The AI is instructed to choose the right evidence store, try a bounded set of
separate synonym/singular/plural/Hinglish keyword queries (not AND the whole user
question), inspect pagination, deduplicate references without fusing A/B, open
session context, and cite exact quotes/spans. Empty derived memories must not stop
raw-transcript recall. Weak/no results require alternate wording before reporting
only that no matching evidence was found in the searches tried—not that an event
never happened. Unknown dates and review evidence stay explicitly uncertain.

Verified scripted example: “Was there a recording with dogs barking in the
background?” returns 0 as a literal AND query; `barking` and `dog` also miss, but
`dogs` finds session `5f8c1212362946b895aa`, recording `efd598ca31da74ec0764`,
46778–51428 ms: “I can hear some dogs outside the window, so that might get
recorded.” That supports reported hearing of dogs, not confirmed barking or an
audio-event detection. Calendar time is unknown. Quiet-room and loud-noise
paraphrase workflows were also checked with supplied query variants.

**132/132 tests pass**. `verify_recall_guidance.py` made **18 real stdio MCP calls**,
verified initialize/resource consistency and three scripted recall cases. Index
contents/correction/memory rows, 554 protected source/research files and paid
response hashes were unchanged. This is not an autonomous retrieval-agent
compliance test or a guarantee of general recall accuracy.

Live user test: after reconnecting, ask a fresh bot ONLY “Was there a recording
with dogs barking in the background?” It should independently try related
wordings, open the session, quote/cite the evidence, and not claim confirmed
barking, a listened clip, or an invented date. Report its actual tool calls and
answer; that is the next test of the calling AI, not another detector benchmark.

### Phase 2 memory/actions — live-test candidate (2026-10-28)

**Phase 1 is complete:** you listened to the source and approved only Candidate A;
MCP confirmed the correction, untouched Candidate B, and preserved provenance.

MCP is now **0.4.1 / ten read-only tools**, adding `list_open_tasks`,
`search_memories`, `get_item_provenance`. Reconnect brain2v1 to refresh schemas.
[PHASE2_CONTRACT.md](PHASE2_CONTRACT.md) specifies trust, dates and lifecycle.

```powershell
# Explicit semantic extraction for ONE candidate; fails on cache miss, no spend.
..\.venv\Scripts\python.exe -B main.py extract-signals <session-id> --candidate A
# To authorize a new Vertex TEXT extraction, explicitly add --paid.
# Alternative: supply proposals JSON (schema below), no model call:
..\.venv\Scripts\python.exe -B main.py extract-signals <session-id> <proposals.json> --candidate A
# Index the artifact path printed above. This always rechecks current source trust.
..\.venv\Scripts\python.exe -B main.py index-signals <signals-artifact.json>
..\.venv\Scripts\python.exe -B main.py memories "trying speak" --candidate A
..\.venv\Scripts\python.exe -B main.py tasks
# Human lifecycle change, never an automatic consequence of a model response:
..\.venv\Scripts\python.exe -B main.py item-state <item-id> done
```

Proposals format (all quoted evidence must exist in the selected session):
```json
{"items":[{"kind":"episodic","subject":"owner","content":"During the recording, the owner said they were trying to speak.","evidence":[{"segment_id":"2072074d418b762d60f05276","quote":"I'm trying to speak."}]}]}
```

Memory kinds: episodic/decision/preference/semantic. Important-now kinds:
dated_task/someday_task/goal/followup. Each item keeps candidate/session/recording,
quoted segment ids and exact source spans, extraction provenance and lifecycle.
Source review/uncertain/noise/changed evidence cannot yield an accepted item.
Later corrections immediately invalidate stale items on reads; re-extract to
refresh against approved evidence. No model decides speaker identity. Accepted
means evidence passed the gate, not independent proof the extracted claim is true.

**Phase 2 live test (no spending):** a supplied-proposal plumbing check created
two versions of the same real quoted episodic event, not any invented tasks:

- A item `d28cc8b1c6b0827a27431efed968d3aa`: accepted, from your approved turn.
- B item `f62ef4c5f6d387cc22b0d221c4544b8f`: needs_review; hidden by default.

Ask MCP to search_memories for `trying speak` separately for A and B. Default
search should return A only; include_review=true reveals B. Then ask
get_item_provenance for both ids: verify recording `0030405685a41fca1891`, source
5854–7594 ms, the exact quote, your A correction and B's unresolved status.
list_open_tasks should currently be empty: no real commitments were extracted
from the microphone tests. This demo uses supplied proposals, NOT a claim that
Vertex semantic quality was tested. A new model run requires --paid explicitly.

Unknown relative dates stay unknown. due_before in list_open_tasks uses literal
quoted ISO dates only and excludes undated items. List undated work separately;
do not infer a complete weekly schedule from recordings with no wall-clock time.
Done/superseded/dismissed are terminal human lifecycle choices; reindex never
resets them. Repeated identical proposals dedup; paraphrases are not semantic-deduped.

Reproduce local integration with `..\.venv\Scripts\python.exe -B verify_phase2.py`.
It preserves the user's correction and all 554 protected source/research files.
Transcription cache remains 10; signal paid responses remain 0. HTTP endpoints,
audio serving and the Python phone simulator wait for Phase 2 user verification.
**129/129 tests pass**, including correction invalidation, multi-turn trust gate,
idempotence, audited lifecycle and real stdio MCP checks without site packages.
Paid Vertex extraction quality is still untested; supplied-proposal local checks
must not be presented as automatic semantic extraction accuracy.

### MCP retrieval hardening (2026-10-28)

The retrieval hardening baseline was **0.3.0**, with seven read-only tools (Phase 2
above adds three). Reconnect `brain2v1`
through `/mcps` to reload the new tool schemas; no reindex or paid call is needed.

| Tool | Current behavior |
|---|---|
| `search_sessions` | Exact-token AND search; optional recording/session/owner-label/status/source-time filters; paginated candidate rows or grouped turns |
| `get_session` | Full session context; `grouped: true` returns one turn with separate `candidates` views |
| `list_sessions` | Recording filter; totals and offset pagination; per-candidate attribution summaries |
| `get_source_clip` | Local URI and exact spans plus selected duration, WAV sample rate/channel count/sample width, source duration and indexed source checksum |
| `list_review` | Keyword-free review queue with flags, provenance and correction commands; recording/session/candidate filters, pagination and optional turn grouping |
| `list_recordings` | Paginated source inventory, duration, known/unknown wall-clock time, session count and candidate/version/review counts |
| `get_status` | Index counts, candidate status counts and cached transcription usage; no inference |

**Paging contract:** search defaults to 10 items (maximum 50); listings/review
default to 20 (maximum 100). Each page returns `total`, `limit`, `offset`,
`next_offset`, `has_more` and `sort`. Follow `next_offset` until null. Totals are
computed after policy and requested filters, before paging; search has no hidden
500-match cap. An offset beyond the last page returns an empty page, while
`evidence_found` still reflects whether any matching evidence exists. Exact totals
currently scan the matching rows in this local prototype; large-corpus scaling
is not benchmarked. Concurrent corrections/ingests can change offset pages—these
are not snapshot cursors.

**Search contract:** escaped token AND only, not fuzzy/transliteration/semantic/
phrase search. Lower `rank` is SQLite FTS5 BM25's better match, NOT confidence or
correctness. Sort/ties are explicit. Empty queries have the same response keys
as other searches. Unknown arguments are rejected. `status: needs_review` does
not bypass the policy: supply `include_review: true` too. Noise and rejected
turns remain excluded from search; use `list_review`/session context to inspect.

`from_ms`/`to_ms` are half-open **original recording time**, not calendar dates.
They require `recording_id` or `session_id`. A hit must overlap an actual source
span, not just the broad start/end envelope across removed gaps. Missing wall
time remains unknown; these filters cannot answer “last Tuesday” for old captures.

**Grouping is presentation, not fusion.** Default row mode remains compatible.
With `grouped: true`, `total`/paging count unique turns. Each object has `turn_id`,
recording/session ids, source spans, and `candidates` containing distinct evidence
rows. There is no group-level owner label or automatic winner. Search/review groups
include ONLY candidate rows that pass their query/filter/policy, not an implicit
endorsement by the other candidate. Use full session context to inspect both.

Try asking the bot:
- “Use list_recordings and get_status; report the index size and unknown dates.”
- “Use list_review with grouped=true and limit=10; show the flags and next page.”
- “Search for `the` with grouped=true, include_review=true; show total and rank.”
- “Open a session with grouped=true, then retrieve a turn's clip metadata.”

Clip `duration_ms` sums the returned disjoint spans, NOT their enclosing interval.
`source_sha256` is the indexed checksum; `checksum_verified: false` explicitly
means this call did not rehash the file. Source availability/header parsing is
not checksum proof or proof that a person listened. Consumers must parse WAV,
never assume a fixed 44-byte header. Audio streaming/trimmed export is Phase 3.
Session `maps[].tier` is a conservative VAD selection/merge property (any uncertain
part makes a merged region uncertain), not an ownership or transcript confidence.

Verification: **111/111 tests pass**, plus `verify_retrieval.py` made **158** real
MCP subprocess calls, checked all **80 clips**, paged **92 review candidate rows /
48 grouped turns**, and checked filtered/grouped search. **554 source/research
files unchanged**, paid cache **10 ->10**, database counts unchanged. Source
recordings, frozen evaluations and attribution rules were not modified.

### Phase 1 live prototype (2026-10-28)

**The default is now V4 + ECAPA**, not preparation-only/V2. Existing transcription
caches are reused without spending; a cache miss fails unless `--paid` is supplied.
The frozen spatial model and ECAPA registration are reused automatically by
`ingest-dir` (or set `SHIPV1_MODEL_BUNDLE` for an explicit spatial bundle).

```powershell
# Run from ShipV1. Show health and unresolved evidence for either independent view.
..\.venv\Scripts\python.exe -B main.py status
..\.venv\Scripts\python.exe -B main.py review-queue --candidate A
..\.venv\Scripts\python.exe -B main.py review-queue --candidate B

# SD/capture folder: matching REC_*.wav + .csv, original sources stay in place.
# No --paid = cached transcription only; new recordings require explicit consent.
..\.venv\Scripts\python.exe -B main.py ingest-dir E:\captures
# Optional explicit bundle: ingest-dir E:\captures <bundle.json> --candidate A

# After listening to the exact source spans, approve or flip ONE candidate:
..\.venv\Scripts\python.exe -B main.py correct <segment-id> --status accepted --candidate A
..\.venv\Scripts\python.exe -B main.py correct <segment-id> --label other --status accepted --candidate A

# Repeatable local integration proof (seven cached recordings; no new paid calls):
..\.venv\Scripts\python.exe -B verify_phase1.py
```

Review output includes source spans, raw `spatial_wearer_label`, resolved
`owner_label`, flags/text and copyable `main.py correct ...` command tails. Prefix
those commands with `..\.venv\Scripts\python.exe -B`. `--label`/`--status` avoid
PowerShell JSON escaping; the original JSON patch argument still supports text
corrections. Corrections are durable overlays, never edits to recordings/artifacts.

On this machine: **7 recordings, 10 sessions, 160 candidate-segment rows** (80
transcript turns × 2), review queue **A 48 / B 44** across ALL turns, including
mixed/noise/setup-unknown cases. Those counts are not the 55-turn benchmark's
review counts. Both candidate views remain selectable; no automatic winner.
MCP search/session/clip responses now expose the V4 projection and attribution
provenance. `list_sessions` includes per-candidate segment attribution summaries.
Research evaluations were not overwritten. SQLite backup: `.runtime/backups/pre_phase1.db`.
Verification: **102/102 tests pass**, **554 research/source files unchanged**, paid
response cache **10 ->10**, and all **160** candidate segments checked through a
real MCP subprocess. Reindexing is idempotent and preserves correction overlays.

**User live check:** ask the configured MCP to list sessions, open one, search an
actual spoken phrase (use review inclusion when needed), and retrieve a source
clip. Inspect/listen, then try one correction using the queue's command. Confirm
the corrected candidate changes while the other stays unchanged. Report any
missing source or wrong attribution; model acceptance is not guaranteed accuracy.

Phase 1 live verification is complete; Phase 2 is now ready for its live check. Phase 3 adds
the HTTP ingest/review API plus a **Python phone-relay simulator** before any
Android work. Phase 4 Android app is last, after live verification of Phases 1–3.
There is no HTTP/mobile endpoint or phone simulator yet in Phase 1.

From `D:\projects\brain2v2\ShipV1`, using the existing parent virtualenv:

```powershell
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
..\.venv\Scripts\python.exe -B main.py fit ..\captures\field_20261021
```

`fit` prints the content-addressed frozen model-bundle path. Use that path below:

```powershell
# Full V4 pipeline using cached transcription only. Inputs stay in place.
..\.venv\Scripts\python.exe -B main.py run ..\captures\field_20261021\REC_0008_2657.wav <bundle.json>

# Explicit paid transcription, then joins and indexing. A/B share this call.
..\.venv\Scripts\python.exe -B main.py run ..\captures\field_20261021\REC_0008_2657.wav <bundle.json> --candidate both --paid

# Same pipeline, select a detector. Completed transcription is reused.
..\.venv\Scripts\python.exe -B main.py run <recording.wav> <bundle.json> --candidate A --paid
..\.venv\Scripts\python.exe -B main.py run <recording.wav> <bundle.json> --candidate B --paid

..\.venv\Scripts\python.exe -B main.py list
..\.venv\Scripts\python.exe -B main.py status
..\.venv\Scripts\python.exe -B main.py search "mobile" --include-review
..\.venv\Scripts\python.exe -B main.py session <session-id>
..\.venv\Scripts\python.exe -B main.py compare <session-id> A --note "my manual verdict"
```

PowerShell placeholders such as `<bundle.json>` must be replaced with actual
paths (quote paths containing spaces). No installation is needed in this
environment. For a fresh environment, requirements.txt lists dependencies.
Do not put heavyweight caches on C:; runtime/cache writes are confined here.

## OpenCode MCP (the current product surface)

Open OpenCode **in this directory**, not the parent. `opencode.json` defines a
local stdio server; no HTTP service, public URL or MCP hosting is involved.

```powershell
opencode D:\projects\brain2v2\ShipV1
```

Use `/mcps` to check `brain2v1`. A session moved into this directory loads the
same configuration. The command paths are machine-local; adjust them when moving
the project or virtualenv. No global or parent OpenCode configuration is modified.

Tools: `search_sessions`, `get_session`, `list_sessions`, `get_source_clip`,
`list_review`, `list_recordings`, `get_status`, `list_open_tasks`, `search_memories`,
`get_item_provenance`.
Search may select A, B or both full candidate names. Both means **separate
results**, not a fused label. Default search excludes needs_review/rejected/noise.
`include_review` exposes unresolved evidence explicitly. `get_session` shows both
pipelines and the user's manual verdict. Exact source intervals accompany every
result. Clip lookup returns a local original-audio URI and intervals, not an
audio blob or a publicly hosted clip. This is sufficient for local source audit;
dedicated playback UI is deferred.

If this OpenCode session already had `brain2v1` running before the promotion,
use `/mcps` to disconnect and reconnect it once to reload the Python code. The
existing process can read the updated database already, but new list/clip
provenance fields require a fresh process. No configuration change is needed.

Try: “Search my recorded sessions for mobile, show which candidate supplied each
label, and cite the source times. If there is no supporting record, say so.”

## Architecture and isolation

### V4 ECAPA uncertain-only resolver (promoted in Phase 1)

[ECAPA_VOICEPRINT_REPORT.md](ECAPA_VOICEPRINT_REPORT.md) records measured loader
parity, scale tests, cluster scores and scoped results. Protocol:
[ECAPA_EXPERIMENT_PROTOCOL.md](ECAPA_EXPERIMENT_PROTOCOL.md).

```powershell
..\.venv\Scripts\python.exe -B replay_join_v4_ecapa.py
```

The pure-Torch loader uses the existing local checkpoint; no SpeechBrain or
torchaudio install is required. A new four-source registration is cached under
ignored `.runtime/models/ecapa_owner_gallery.npz`, never over the old gallery.
Only uncertain/short-other decisions request operational cluster evidence;
confident owner/long-other labels stay locked. All-cluster comparisons are
separate offline diagnostics. Physical wearer and account identity remain distinct.

Outputs are under `evaluation_v4_ecapa_20261027/`, friend `review_v4_ecapa_20261027/`
and `evaluation_005.json`. Those research outputs and V1–V3 are unchanged;
the live orchestrator and MCP projection now use the same V4 policy.
Standalone commands: `ecapa-enroll`, `ecapa-evidence` (diagnostics), `ecapa-resolve`.
Waveform gain invariance is not noise/clipping/distance immunity or authentication.

### Experimental V3 + registered voice (not promoted)

[JOIN_V3_VOICEPRINT_REPORT.md](JOIN_V3_VOICEPRINT_REPORT.md) contains the measured
four-column ablation, including the failed narration-review gate and borrowed-
pendant identity failure. Protocol: [V3_VOICEPRINT_PROTOCOL.md](V3_VOICEPRINT_PROTOCOL.md).

```powershell
..\.venv\Scripts\python.exe -B replay_join_v3_voiceprint.py
```

This offline experiment writes `evaluation_v3_voiceprint_20261027/`, the friend
`review_v3_voiceprint_20261027/` and `evaluation_004.json`. It never changes
V1/V2 artifacts or the live projection. At the time of that experiment only
installed Resemblyzer ran. V4 subsequently added the pure-Torch ECAPA loader.
No packages/models were installed/downloaded in either experiment.

Standalone paths-only CLI stages: `main.py join-v3`, `main.py voiceprint`,
`main.py fuse-voiceprint` (use `--help` for inputs). Spatial owner_label remains
wearer; registered voice and fused account hypothesis are separate. Front is the
predeclared primary voice channel; top is diagnostic, never max-selected.
Neither a high cosine nor a Gemini speaker label establishes registered identity.
The experiment is NOT exposed as an account-owner decider through MCP.

### V2 join replay (2026-10-27)

The new orchestration passes cached Silero probabilities into attribution.
The VAD-weighted/tapered join preserves raw shares and flags overlapping STT
timestamps, voiced-only disagreement, low-VAD noise and short other-labelled
utterances. These are heuristics, not calibrated confidence or a speech oracle.
See [JOIN_V2_REPORT.md](JOIN_V2_REPORT.md) for measured gains AND regressions.

Original evaluations are untouched. The entirely offline comparison is:

```powershell
..\.venv\Scripts\python.exe -B replay_join_v2.py
```

It writes `.runtime/reviews/batch_six_20261027/evaluation_v2_20261027/` and the
friend-wearer `review_v2_20261027/` folder plus `evaluation_003.json`. It calls
neither Vertex nor the detector and does not update the existing MCP database.
Phase 1 has now deliberately reindexed the live MCP projection as V4.
Standalone `main.py join ... --speech <speech.vad artifact>` still uses V2;
omitting `--speech` deliberately keeps the legacy unweighted join for comparison.

### Shared capture and processing graph

`import -> VAD -> sessions -> transcription -> attribution -> index -> MCP`

The owner-detector stage runs alongside VAD/transcription, on the ORIGINAL
48 kHz stereo. It is joined to words afterward. A uses
`argon_t8_edge_bilateral_0ms`; B uses `argon_anchored_lookahead150ms`.
Neither requires firmware changes to process existing recordings. A is causal,
but ESP32 performance/porting is NOT validated and no firmware has been flashed.

- Sessions are separated on original time BEFORE removing silence. A 30-minute
  gap creates two independent contexts and two transcription requests, never one
  concatenated conversation. Short sessions are not folded across long gaps.
- Long continuous sessions are bounded parts with one context_group. Each part
  is transcribed independently; cross-part context propagation is not built.
- Every stage has a standalone CLI (see `main.py --help`) and immutable versioned
  JSON artifacts. `orchestrator.py` only chains these same functions.
- Normal pipeline runs never copy, modify or delete raw source audio. The user
  explicitly requested an isolated REC_0008_2657 review copy on 2026-10-27;
  it lives only under ignored `.runtime/reviews/`. Derived audio exists in
  memory only when needed. Content hashes and piecewise source maps preserve
  evidence; citations never pretend removed pauses were speech.
- Code-decided owner labels are not voice separation or proof of identity.
  Scores/time shares are uncalibrated evidence, not confidence percentages.
- No LLM owner arbiter, embedding fallback, loudness gate or auto-training.
- `.runtime/` holds ignored models, JSON artifacts, raw API responses and SQLite.
  No recordings, data dumps, cache weights or credentials belong in source control.
  The original research and separate ship project remain untouched.

## Configuration, API costs and replay

Copy `.env.example` to `.env` if settings need changing. Only this directory's
`.env` is loaded; process variables win. The parent `.env` is not read. Vertex
uses existing Application Default Credentials with an explicit per-request quota
project. Model defaults to `gemini-3.8-flash`, global endpoint; there is no silent
model/provider fallback. If credentials fail, authenticate from a real terminal:

```powershell
gcloud auth application-default login
```

Each session call is keyed by actual audio bytes, prompt, model/project/location,
schema and generation settings. Raw response and usage land before parsing.
Reruns reuse it, including after a parser fix. Two candidate selections do not
mean two paid transcriptions. Retry only configured 429/503 responses. Billing
after network/server failures cannot be guaranteed to be zero.

An interrupted call can leave `.runtime/calls/<id>.lock`. Inspect whether the
process is still running and whether its response exists before removing that
specific lock; do not blindly retry paid calls. SQLite/index writes are replayable.

## Manual evaluation and corrections

### Listening review export

The requested WAV/CSV review copy and both outputs are under
`.runtime/reviews/REC_0008_2657_20261027/`. Open `RESULTS.md` for the full
side-by-side transcript. `manual_review.csv` has blank `your_label`,
`your_text_correction` and `your_notes` fields. Import `A.audacity_labels.txt`
and `B.audacity_labels.txt` as separate Audacity label tracks against the copied
original stereo WAV. Labels use original audio time, not merged time.

`A/B.frames.csv` contain every detector frame score, threshold and owner-presence
prediction. These are not VAD speech labels. `A/B.transcript.json` preserve each
pipeline's complete segment evidence, review flags and status. Model agreement
is not human-verified accuracy. No winner is selected automatically.

To export another completed both-candidate run into an ignored review folder:

```powershell
..\.venv\Scripts\python.exe -B export_review.py <run-manifest.json> .runtime\reviews\<review-name>
```

This exporter does not itself copy recordings or rerun cloud calls. It refuses
to overwrite differing evidence files and NEVER regenerates an existing manual
review CSV, so your edits survive re-exporting.

### Six-recording batch review

The 2026-10-27 batch lives under `.runtime/reviews/batch_six_20261027/`.
Each recording has its own `RESULTS.md`, `manual_review.csv`, context/source
references, separate A/B JSON/CSV outputs and Audacity tracks. Originals are
referenced in place (not copied). An `INDEX_*.md` links all recordings together.
`ALL_RESULTS.md` contains all 63 turns grouped by recording, with original-WAV
links. `ALL_RECORDINGS_manual_review.csv` combines the 63 blank human-label rows
with recording name and turn number. Use this combined sheet OR the per-recording
sheets; edits are not automatically synchronized between those separate files.

`A/B.audacity_labels.txt` shows transcript-turn attribution. In contrast,
`A/B.frame_labels.txt` covers EVERY scored 50 ms frame, including silence/noise
outside VAD/STT. Frame labels are wearer-like/not-wearer-like spatial evidence,
not proof that speech is present. Use `manual_intervals.csv` to mark original-time
wearer/other_speech/noise/silence/overlap/uncertain intervals, including speech
the transcriber missed. Both manual CSVs are preserved on re-export.

The user descriptions are saved for review only, never injected as correct
answers into the detector/transcriber. REC_0004's newly reported wearer hellos
conflict with the old benchmark's all-other assumption; the batch does not
automatically grade against that old assumption. Reference recordings use their
recording-held-out frozen bundles. No model changes or automatic winner selection.

The resumable single-process runner (the same functions are safe to invoke from
per-recording parallel workers, with paid-request locks) is:

```powershell
..\.venv\Scripts\python.exe -B batch_review.py <spec.json> <model-bundle.json> .runtime\reviews\<batch-name>
```

It reports blocked stages explicitly, never fabricates a completed result, and
writes immutable per-run summaries. There is no destructive retry or lock removal.

### Correction overlay

Full run manifests point to separate candidate frame streams and attributed
transcripts. Use `session` or MCP `get_session` for side-by-side evidence.
Record your judgment with `compare`: A, B, tie, neither or not_evaluated.
This is a manual preference, not a calculated accuracy score.

Before the app exists, the correction overlay is accessible from the CLI:

```powershell
..\.venv\Scripts\python.exe -B main.py correct <segment-id> '{"owner_label":"other","status":"accepted"}'
```

The default correction applies to both views; `--candidate A` or B targets one.
Returned corrections identify the human-decided fields and retain model text/labels.
Transcript text and status are editable too. Original model outputs stay intact;
corrections survive re-indexing and immediately affect search. Segment IDs depend
on transcription revision: changing the transcript model/segmentation can create
new IDs, and automatic correction migration across such revisions is NOT built.

Review flags include mixed/boundary presence, faint transcription, insufficient
coverage and unverified capture health. Candidate disagreements live in a separate
comparison sidecar (and MCP session view), never changing either candidate's
labels/status. A candidate's result is identical whether run alone or alongside B/A.
Agreement is not proof: manual review may correct apparently confident sessions.

## Honest limits / next work

- Existing-screen reproduction does not validate new environments or wearers.
  Reference captures use hash-selected held-out models; new recordings use the
  full reference fit. Evaluation data is never added to training automatically.
- VAD is fallible. Low-confidence speech is retained, no level gate is used and
  originals remain available, but we do not guarantee zero missed words.
- No semantic topic-boundary detector, cross-file conversation stitching or
  wall-clock editing UI yet. File/time anchors are unknown, not guessed.
- Keyword-first FTS5 is literal, not semantic/translated Hinglish search. A keyword
  hit is not an answerability proof. The chatbot must read supporting context.
- Loud music remains a tracked failure, not an optimization target.
- No automatic retention/deletion job, remote MCP, background scheduler, phone
  sync, correction app or new firmware. Next priority is manual pipeline evaluation
  on real conversations, then the correction app.

Stage contracts: `CONTRACTS.md`. Current measured evidence: `TRACKER.md`.
