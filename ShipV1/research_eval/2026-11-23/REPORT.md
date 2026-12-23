# Research-set evaluation - 2026-11-23 (9 subjects, college campus)

Everything here was computed **read-only** from `research_data/`. Each subject run got its own
stage cache (`SHIPV1_RUNTIME=research_eval/2026-11-23/<subject>/runtime`), so the main
`.runtime/` and `brain2.db` were not written by this evaluation. `store.index` was never
called. No paid calls, no network.

Scripts:

| script | what it does |
|---|---|
| `research_eval/run_eval.py` | full stage graph per file: import -> Silero VAD -> sessions -> both ARGON arms -> V3 -> V4 -> comparison |
| `research_eval/ecapa_id_all.py` | closed-set identification of every subject against all 9 enroll galleries |
| `research_eval/score_spatial.py` | ARGON spatial score vs ECAPA proxy, 3 s windows, AUC |

## 1. Coverage

| subject | enroll | test | test duration |
|---|---|---|---|
| sub_00011 | yes (22.4 s) | **missing** | - |
| sub_00012 | yes (22.8 s) | yes | 40.3 s |
| sub_00013 | yes (26.4 s) | **missing** | - |
| sub_00014 | yes (17.1 s) | yes | 42.8 s |
| sub_00015 | yes (19.3 s) | yes | 28.0 s |
| sub_00016 | yes (39.9 s) | yes | 54.7 s |
| sub_00017 | yes (32.9 s) | yes | 46.2 s |
| sub_00018 | yes (17.4 s) | yes | 36.8 s |
| sub_00019 | yes (40.1 s) | yes | 55.3 s |

304 s of pendant audio over 7 subjects. Why 11 and 13 are missing: see section 5.

## 2. Closed-set identification (the strongest result so far)

One embedding per file (voiced intervals only), compared against all 9 enroll centroids.
This is what "does the voiceprint actually recognise the enrolled person" looks like.

| subject | front predicted | cos(true) | runner-up | top predicted | cos(true) |
|---|---|---|---|---|---|
| sub_00012 | correct | 0.604 | sub_00017 0.409 | correct | 0.691 |
| sub_00014 | correct | 0.579 | sub_00013 0.339 | correct | 0.586 |
| sub_00015 | correct | 0.615 | sub_01 0.389 | correct | 0.610 |
| sub_00016 | correct | 0.476 | sub_00015 0.345 | correct | 0.463 |
| sub_00017 | correct | 0.484 | sub_00012 0.437 | correct | 0.578 |
| sub_00018 | **wrong** (sub_00011, 0.5423 vs 0.5422) | 0.542 | sub_00011 | correct | 0.569 |
| sub_00019 | correct | 0.484 | sub_00012 0.386 | correct | 0.532 |

**front 6/7, top 7/7.** The single error is a 0.0001 tie on `sub_00018`, the subject with the
shortest enrollment (17.4 s) and the least self-speech (5 of 23 windows). That is a
tie-break artefact, not a confident mistake - and it is exactly the case a longer enroll fixes.

Closed-set caveat: with 9 enrolled subjects a stranger is still forced to one of the 9. This
number says "the right enrolled person wins", not "an unknown speaker is rejected".

## 3. Spatial physics vs voiceprint

Proxy label per 3 s window (1.5 s hop) = ECAPA argmax over the 9 enrolled subjects.
The ARGON score is then measured against that proxy with AUC. The two paths are independent
(TDoA/ILD vs spectrum), so this is a discrimination measure, not ground truth.

| subject | windows | AUC arm A | AUC arm B |
|---|---|---|---|
| sub_00012 | 25 | 0.972 | 0.979 |
| sub_00014 | 27 | 0.961 | 0.961 |
| sub_00015 | 17 | 0.788 | 0.788 |
| sub_00016 | 35 | 0.994 | 0.997 |
| sub_00017 | 29 | 0.624 | 0.624 |
| sub_00018 | 23 | 0.889 | 0.878 |
| sub_00019 | 35 | 0.739 | 0.748 |

Pooled over 191 windows with the consensus proxy (front and top must both pick the wearer):

| arm | AUC |
|---|---|
| argon_t8_edge_bilateral_0ms | **0.759** |
| argon_anchored_lookahead150ms | **0.766** |

So on real campus audio the spatial path ranks the wearer's own windows above other-speaker
windows about three times out of four, and reaches 0.96-1.00 on the calmest subjects. It is
not a clean separation, and the two arms are within 0.007 of each other - the 150 ms lookahead
does not buy anything measurable here.

## 4. Full pipeline on three files (sub_00012, sub_00016, sub_00019)

| subject | VAD voiced | sessions | turns | arm A | arm B | agreement |
|---|---|---|---|---|---|---|
| sub_00012 | 40.3 s (100 %) | 1 | 1 | uncertain | uncertain | 1/1 |
| sub_00016 | 54.7 s (100 %) | 1 | 1 | uncertain | uncertain | 1/1 |
| sub_00019 | 55.3 s (100 %) | 1 | 1 | uncertain | uncertain | 1/1 |

This is the important negative finding: **Silero VAD flags 100 % of every campus recording as
speech.** No silence gap ever opens, so the whole clip is one span, one session and one turn.
Turn-level attribution then has nothing to work with - both arms return `uncertain` with
`speaker_boundary_or_mixed_presence` and `multi_utterance_merged_turn`, which is the correct
answer for a 40-55 s mixture of wearer plus bystanders, but it is not a usable output.

The missing ingredient is speaker diarization from ASR: in the normal pipeline the turn
boundaries and `spk_1`/`spk_2` clusters come from the Gemini transcription, and the spatial
stage only labels those turns. Without ASR there is exactly one turn.

Also flagged on every turn: `capture_health_unverified`, because the research WAVs have no
`.csv` telemetry sidecar, so `telemetry.status == missing`.

## 5. Why sub_00011 and sub_00013 have no test recording

Two separate mechanisms, both visible in the firmware and in the chunk sequence numbers:

1. `openNextChunk()` only runs when `wavOpen == false`; `uploadStep()` deletes a file whose
   size is `<= sizeof(WavHeader)` (44 B) as an "empty stub". A pause that lands before any
   sample reaches the file leaves a 44 B stub that is silently removed and never uploaded.
2. `setup()` calls `wipeAllRecordings()` on every boot - by design, "fresh test every boot".
   Anything not yet shipped is destroyed. The chunk sequence is persisted and reset to 0 at
   boot, so the filenames prove three boots happened inside the session:

   `REC_00001` for sub_00012, then `REC_00001` again for sub_00014, then `REC_00001` again for
   sub_00017. Three boots, two of them mid-collection.

   That fits: sub_00011 = 44 B stub, sub_00013 = written but not yet uploaded when the pendant
   rebooted, wiped by the boot wipe, next file restarts at `REC_00001`.

Nothing can be recovered locally - I checked `research_data/`, `.runtime/ingest_chunks/` and
the whole ShipV1 tree. If the pendant is still holding those files, they would only survive
until the next reboot, and nothing in the current firmware keeps them across a boot.

## 6. Side effect found while checking

Two 60 s untagged recordings (`8e9167c7...`, `a6715479...`, wall times 10:02:24Z and 10:02:54Z,
i.e. just before sub_00011's enroll) flew the **normal** ingest path when the phone flushed its
queue at 12:46-12:48Z and landed in `brain2.db`: recordings 32 -> 34, sessions 18 -> 20,
segments 208 -> 268. They are not research-tagged, so the research redirect did not catch them.
Nothing was deleted; they can be purged if they are just setup chatter.

## 7. What this set still needs

- `sub_00011` and `sub_00013` test audio (re-record).
- 60-120 s per subject instead of 28-55 s.
- A re-take or an explicit "saturated" flag for sub_00016-19 (10-24 % of samples at the rail).
- ASR for these 7 files if turn-level accuracy is the target. That is a paid Vertex call per
  session (one call per file here, since VAD never splits them).
