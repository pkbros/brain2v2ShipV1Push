# ARGON research handoff — V4 ECAPA uncertain-only resolution

**Date:** 2026-10-27  
**Audience:** ARGON / Gemini continuing the two-microphone wearer-detection research.  
**Purpose:** Start from the evidence below, not from scratch. Distinguish failures of
the detector, transcript segmentation, time joining, noise transcription and review
policy. This document records completed work; its proposed experiments are NOT results.

## START HERE — V4 ECAPA is implemented and measured; do not repeat the loader work

Newest report: `D:\projects\brain2v2\ShipV1\ECAPA_VOICEPRINT_REPORT.md`.
Protocol: `D:\projects\brain2v2\ShipV1\ECAPA_EXPERIMENT_PROTOCOL.md`.
Current results: `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v4_ecapa_20261027\summary.json`.
Read section 15 for the self-contained current findings; V1–V3 below are preserved
baselines, not the latest resolution profile.

- Pure PyTorch ECAPA loads **231/231 state tensors strictly** from the cached
  checkpoint, without SpeechBrain/torchaudio/install/download. First legacy
  embedding cosine **0.999821**, three-source centroid **0.999898**, new four-source
  centroid versus old **0.997849**. Tensor matching alone is not frontend parity;
  these are measured numerical compatibility controls.
- New four-source registration: 639 windows (Hindi 79 + 214/255/91 from the three
  earlier sources). Old galleries unchanged. Per-interval gain normalization plus
  whole-wave frontend normalization is local, not a loudness acceptance gate.
- On 55 same-wearer/account-owner speech turns, **both A/B 53 correct / 1 wrong /
  1 uncertain**; 27/28 owner turns identified, 0/27 false owners observed. One
  wrong long-other remains locked (REC_0015 turn 2); overlap turn 10 stays uncertain.
- Only uncertain/short-review other decisions request operational ECAPA clusters.
  Owner and long-other labels are asserted unchanged. Separate all-cluster
  diagnostics support backend comparison, not a hidden identity veto.
- Pause refinement clears REC_0013 narration reviews while preserving the known
  mixed-turn flag. Pure spatial labels remain 58/4/10 on 72; review load A 42,
  B 38. V3 code/outputs were not modified: this is a new V4 adapter.
- **Borrowed-pendant account identity is still NOT solved by this policy.** ECAPA
  separates friend/wearer Top .3565 from likely account user beside .4416, but the
  latter is below .55. Locked friend-as-wearer owner labels are not consulted or
  overridden; this is a logical limit of the wearer=account precondition.
- **96/96 tests pass**, **523 protected files unchanged**, paid cache **10 ->10**.
  No installs, downloads, training, original/human edits or MCP/default promotion.

The controlled .1x/5x waveform tests pass absolute 1e-6 embedding tolerance. They
do NOT prove immunity to clipping, mixtures, noise, distance or impostors. Backend,
normalization, enrollment, channel and decision policy change together; do not
attribute all gains to a newly “proven loudness bug” without controlled ablations.

Current output directory:
`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v4_ecapa_20261027\`

Open `ALL_COMPARISONS.csv`, `CLUSTER_SIMILARITIES.csv`, each `COMPARISON.md` and
`A/B.resolved.json`. Friend output is `review_v4_ecapa_20261027/` under the original
REC_0008 review directory, with separate `evaluation_005.json`. Original truth is
unchanged and the existing MCP projection is still V1; default orchestration is
still V2. This is an isolated research profile, not a verified identity service.

## V3 + Resemblyzer snapshot — completed before V4

**Newest report:** `D:\projects\brain2v2\ShipV1\JOIN_V3_VOICEPRINT_REPORT.md`.
Protocol: `D:\projects\brain2v2\ShipV1\V3_VOICEPRINT_PROTOCOL.md`.
Full results: `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v3_voiceprint_20261027\summary.json`.
Read section 14 below before starting more research. Older V1/V2 sections are
preserved baselines, not the latest implementation/results.

- **Spatial V3:** both A/B 58 correct / 4 wrong / 10 uncertain on 72 scored speech
  turns, with zero wrong spatial turns marked accepted on this development set.
  Wearer detections remain A 28/39, B 30/39; false wearer drops to 1/33 each.
- **Not all predeclared gates pass:** the internal-gap guard flags two correct
  REC_0013 narration turns. Review burden is A 46/72, B 45/72, not the proposed
  38/35. No tuning was made to force the expected count.
- **Registered voice, primary front channel:** on 55 same-wearer turns the
  experimental fused account hypothesis reaches A **52 / 2 / 1**, B **51 / 2 / 2**.
  Front was predeclared primary; top diagnostic gives 46 / 3 / 6 on both.
- **Borrowed pendant NOT solved:** in REC_0008 both pooled voices exceed 0.78.
  Friend/wearer front score **0.8168**, account user beside him **0.7910**. The
  proposed fused front hypothesis calls ALL 17 turns account owner. Under a
  conditional two-known-human-voices mapping this is 6 correct / 11 wrong; do not
  describe it as verified identity or a proven borrowed-pendant detector.
- Voice-only cluster labels have 9 false account-owner calls on 27 other-speech
  turns in the same-wearer batch. High cosine is not identity verification.
- **83/83 tests pass. 363 protected files unchanged. Paid cache 10 -> 10.**
  No installs, downloads, retraining, original-label edits or MCP promotion.

V3 is a separate adapter (`brain2/attribution_v3.py`), keeping the original
`attribution.py`, V1/V2 behavior/evaluations and `replay_join_v2.py` unchanged.
Voice evidence (`brain2/voiceprint.py`) and experimental fusion
(`brain2/voiceprint_fusion.py`) are standalone. Neither changes the pure spatial
owner_label. The default orchestration stays V2; existing MCP stored results
remain V1. V3/voice results are isolated files, not a production identity service.

Current output root:
`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v3_voiceprint_20261027\`

Read `ALL_COMPARISONS.csv`, `CLUSTER_SCORES.csv`, per-recording `COMPARISON.md`,
and `REC_0015_47p50_52p50_diagnostic.csv`. Friend-wearer output is under
`D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\review_v3_voiceprint_20261027\`
with separate score `evaluation_004.json`. Original truth remains unchanged.

## Join V2 snapshot — completed before V3, preserved for comparison

**V2 state at implementation:** ARGON's VAD-weighted/tapered join was implemented in ShipV1
and replayed offline on the same cached recordings. **69/69 tests pass**, no new
Vertex calls occurred, and **246 protected files remained unchanged**.

For the V2 baseline specifically, read:

1. `D:\projects\brain2v2\ShipV1\JOIN_V2_REPORT.md` — implementation, full measured
   comparisons and regressions. This is the primary new report.
2. `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v2_20261027\SUMMARY.md`
   — per-recording before/after scores, review burden and special cases.
3. In that same V2 folder: `V1_VS_V2.csv` and `comparison_summary.json` — exact
   per-turn changes, shares, flags, source hashes and integrity verification.
4. Section 13 of this document — self-contained V2 facts, paths and open issues.
5. Original human truth from section 1, then cached probabilities/scores for the
   remaining failure turns. **Do not repeat the already-completed broad P0 replay.**

| Historical V2 comparison on 72 speech turns | A V1 -> V2 | B V1 -> V2 |
|---|---|---|
| Correct | 45 -> 57 | 47 -> 57 |
| Wrong | 13 -> 6 | 13 -> 6 |
| Uncertain | 14 -> 9 | 12 -> 9 |
| Wearer detected / 39 | 14 -> 28 | 18 -> 30 |
| False wearer / 33 other turns | 1 -> 2 | 2 -> 2 |
| Scored speech turns needing review / 72 | 51 -> 35 | 43 -> 32 |
| Wrong speech turns marked accepted | 2 -> 1 | 2 -> 1 |

Both reach **57/72 = 79.2%**, but this is a retrospective replay on data already
reviewed and used to motivate the change, **not fresh independent validation**.
ARGON's reported 29/39 wearer detections per candidate were not reproduced
exactly: measured A is 28/39 and B 30/39. Do not tune to force the claimed count.

**Safety regressions remain:** friend-wearer REC_0008 turn 6 is now a new false
wearer in both candidates; turn 9 remains false wearer and is now **accepted**.
The mixed-speaker turn is unresolved. Low-VAD noise handling can itself mislabel
real wearer speech. The statement "the detectors were already working and the
join was the entire problem" is therefore too strong for the measured evidence.

**Version distinction:** sections 3.3, 6 and 7 preserve the **V1 baseline** rules
and prediction ledgers; section 13 and the new reports describe V2. Original human
labels in those baseline sections remain authoritative; V2 predictions do not
replace truth. Frozen detector algorithms, model bundles, audio and STT are unchanged.

**MCP caution:** the existing SQLite/MCP projection was NOT re-indexed by the V2
test. It still exposes V1 stored results. Read the versioned V2/V3 files directly;
do not interpret MCP's old labels as a failed research replay. Future full
orchestration passes VAD into the new join, but offline evaluation did not promote it.

## 0. Read this first: what changed since your report

1. We implemented **one modular pipeline**, with your two candidates selected at
   orchestration. They remain independent; no fused label or automatic winner.
2. The numerical port **exactly reproduced your original pooled TP/FP counts**.
   Do not start by rewriting or re-running all six original experiments.
3. We then ran actual session transcription, joined detector frames to transcript
   turns, and obtained manual labels for seven recordings, with important caveats.
4. The headline research recall is **not an end-to-end transcript-turn accuracy**.
   The new metrics use a different unit, label source and inclusion policy.
5. The frozen spatial A/B paths use **no registered voice, enrollment, embedding,
   voiceprint or LLM owner arbiter**. The new registered-voice experiment is
   additive and separate (section 14). Spatial Gaussian templates and broadband
   classifier ARE learned from prior labelled recordings, not universal identity.
6. **REC_0008_2657 was worn by the USER'S FRIEND**, with the user walking beside
   him. A positive means wearer-like acoustics, not the account owner's identity.
7. **REC_0004_2638 has UNKNOWN mounting.** The user initially described wearer
   hellos, then clarified it may have been a hanging-pendant test with him close
   to it. Do not claim it proves missed wearer speech, or score it as a definite
   all-other success in a worn-device benchmark.
8. **REC_0019_2744 is a possible anomaly, not a proven invalid recording.** Keep
   its reviewed failures visible. REC_0020 also misses wearer speech with music;
   failure is not isolated to REC_0019.
9. We found a real **mixed-speaker transcript turn**, a **noise-as-words STT error**,
   and **wrong labels marked accepted**. These are distinct failure mechanisms.
10. No **detector** thresholds/templates were tuned to the new human feedback.
    The **join and triage** were deliberately changed to ARGON's proposed V2 rules,
    with measured gains and regressions above. No firmware was changed or flashed.
    Everyday reliability remains first; extreme-music cancellation stays lower priority.

## 1. Exact local paths and source-of-truth order

All paths below are on this Windows machine. `.runtime` is ignored by Git: these
files exist locally but will NOT appear in a source-only clone. If an artifact is
missing, say so; do not recreate human truth from model predictions.

| Item | Path |
|---|---|
| This self-contained handoff | `D:\projects\brain2v2\ShipV1\ARGON_HANDOFF.md` |
| **Newest V4 ECAPA report** | `D:\projects\brain2v2\ShipV1\ECAPA_VOICEPRINT_REPORT.md` |
| V4 protocol | `D:\projects\brain2v2\ShipV1\ECAPA_EXPERIMENT_PROTOCOL.md` |
| V4 results and all protected hashes | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v4_ecapa_20261027\summary.json` |
| V4 turn/backend comparisons | In that V4 folder: `ALL_COMPARISONS.csv`, `CLUSTER_SIMILARITIES.csv` |
| Friend V4 physical/conditional-account result | `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\evaluation_005.json` |
| **Newest: V3 + registered voice report** | `D:\projects\brain2v2\ShipV1\JOIN_V3_VOICEPRINT_REPORT.md` |
| Predeclared experiment protocol | `D:\projects\brain2v2\ShipV1\V3_VOICEPRINT_PROTOCOL.md` |
| V3/voice complete results | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v3_voiceprint_20261027\summary.json` |
| V3/voice per-turn comparisons | In that same folder: `ALL_COMPARISONS.csv`, `CLUSTER_SCORES.csv` |
| Friend V3 spatial / conditional account score | `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\evaluation_004.json` |
| Preserved V2 implementation report | `D:\projects\brain2v2\ShipV1\JOIN_V2_REPORT.md` |
| Preserved V1/V2 comparison | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v2_20261027\SUMMARY.md` |
| V2 per-turn comparison | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v2_20261027\V1_VS_V2.csv` |
| V2 metrics / verification | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v2_20261027\comparison_summary.json` |
| Friend-wearer V2 score | `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\evaluation_003.json` |
| Friend-wearer V2 exports | `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\review_v2_20261027\` |
| Your original research report | `D:\projects\brain2v2\ARGON_AREA\REPORT.md` |
| Original master benchmark / results | `D:\projects\brain2v2\ARGON_AREA\exp06_unified_master.py` and `exp06_unified_master.json` |
| Original features/templates | `D:\projects\brain2v2\ARGON_AREA\exp03_regularized_physics.py` |
| Original causal bilateral decoder | `D:\projects\brain2v2\ARGON_AREA\exp04_causal_bilateral_and_mixtures.py` |
| Parent project history / old spec | `D:\projects\brain2v2\TRACKER.md`, `D:\projects\brain2v2\brain2v2.md` |
| Current integration memory / operator docs | `D:\projects\brain2v2\ShipV1\TRACKER.md`, `README.md`, `CONTRACTS.md` |
| Original recordings and CSV telemetry | `D:\projects\brain2v2\captures\field_20261021\` |
| Six-recording batch | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\` |
| Full batch transcript comparison | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\ALL_RESULTS.md` |
| **Human truth interpretation / V1 scores** | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_20261027\SUMMARY.md` |
| Explicit hand-interpreted truth, with notes | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_20261027\human_interpretation.json` |
| Per-row interpretation audit | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_20261027\NORMALIZED_REVIEW.csv` |
| Detailed numerical results and manual-source hashes | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_20261027\summary.json` |
| Arithmetic-only reproduction script | `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_20261027\build_summary.py` |
| Separate friend-wearer test | `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\` |
| Final friend-wearer truth / V1 score | In that folder: `human_labels_002.json`, `evaluation_002.json`, `manual_review.csv`; V2 score is `evaluation_003.json` |

**Precedence:** latest user clarification / hand-interpreted truth > older context
descriptions > old scene/protocol assumptions. Original model outputs are evidence,
never ground truth. The parent tracker/spec contains superseded architecture and
geometry claims; do not resurrect voiceprint fusion or LLM owner arbitration.

For the six-recording batch, the user edited the **individual recording CSVs**.
`ALL_RECORDINGS_manual_review.csv` was still blank when evaluated and is NOT the
authoritative updated truth. Combined and individual sheets are not auto-synced.

## 2. Hardware and terminology: do not confuse wearer with a person ID

- Current pendant geometry stays fixed: front port `(-15, 0, 0) mm`, top port
  `(0, +29, 0) mm`, baseline about 32.6 mm, both ports on the same depth plane.
- WAV is **48 kHz, stereo PCM16: left/front = world-facing, right/top = mouth-facing**.
- `owner` in stored outputs means the **current pendant wearer**, not necessarily
  the account holder. In this document `wearer` is preferred to avoid confusion.
- The detector stage operates on both original 48 kHz channels. A's 8-band
  decision uses 100–6,000 Hz; B's full-spectrum bank extends to 14,000 Hz.
  **Do not downsample detector input to the transcription audio.**
- Front-only transcription is a separate anti-aliased 16 kHz derivative. Mics are
  not mixed for transcription. This follows the earlier channel comparison.
- There is no absolute loudness/energy gate in inference. Sub-band inter-channel
  level ratios remain part of your spatial feature bank; this is not a claim that
  level ratios are universal or unaffected by environment/mounting.
- A means **0 ms future lookahead**, not zero computation or guaranteed MCU fit.
  Both candidates ran server-side Python. ESP32 CPU/RAM/power/float-port parity
  are NOT measured by this work. Neither detector was flashed onto the pendant.

Primary geometry reference: `D:\projects\brain2v2\mic_position.md`.
Firmware reference: `D:\projects\brain2v2\firmware\dual_mic_rec_v4\` (read-only).

## 3. What was actually built and tested

### 3.1 One graph, not two divergent implementations

Original WAV/CSV -> import/health validation -> two parallel logical paths:

- **Detector path:** original stereo -> frozen selected detector -> 50 ms scores.
- **Speech path:** front channel -> recall-first Silero -> original-time sessions
  -> per-session speech concatenation + map -> Gemini transcription/diarization.

Then: deterministic frame/word-time join -> candidate-specific transcript ->
SQLite/FTS projection -> read-only local MCP in OpenCode. The app is deferred.
Current orchestration passes the cached `speech.vad` artifact into Join V2.
The V2 research replay skips database indexing entirely and leaves the stored
MCP baseline unchanged; see START HERE and section 13.

Selecting A, B or both changes only detector selection. A candidate's joined
artifact is identical when run alone or with its peer. A separate comparison
sidecar records disagreements and cannot alter either candidate's predictions
or review status. Human comparisons do not automatically choose a winner.

**Gemini 3.8-flash on Vertex** supplies words, local speaker-cluster IDs and
audibility, never wearer identity. A/B share the same paid transcript. ARGON the
research agent is not called at runtime; Argon's detectors are local algorithms.

### 3.2 Timing, VAD and sessions

- Original file timestamps / wall clock are unknown unless supplied; evaluations
  use original sample time. Telemetry alignment validates `a_ms`, not `t_ms` or a
  blindly assumed row-index mapping after dropped audio.
- Silero defaults: enter 0.5, exit 0.2, retain low-confidence probabilities down
  to 0.15, padding 300 ms, merge 1,000 ms. No minimum-turn energy discard.
- Session separation happens **before silence removal**, on original-time spans:
  gap greater than 10,000 ms separates contexts. Short sessions are not folded
  across long gaps. Continuous sessions are capped in 480,000 ms parts with an
  explicit shared context-group ID.
- Each session is transcribed separately. A 30-minute silent gap cannot make two
  unrelated conversations adjacent in one transcription context. This was tested.
- Source mapping is piecewise: a transcript turn can cover several disjoint
  original intervals after VAD concatenation. Joining uses those exact intervals,
  not the bounding box that includes removed silence.
- VAD and STT are fallible. The originals are retained. No review here establishes
  completeness of speech outside the returned transcript.

### 3.3 Historical V1 join rule — baseline, now superseded by V2 when VAD is supplied

The following is the rule used to produce the ORIGINAL evaluation tables in
sections 6/7. Do not mistake this for the current VAD-aware implementation.
V2 retains the unweighted value as `raw_owner_share`; section 13 gives new rules.

For a transcript turn, code intersects its piecewise source intervals with 50 ms
detector frames. It computes:

`owner_share = duration of frame-positive evidence / detector-covered duration`

If covered duration is less than 90% of the turn's mapped duration -> uncertain.
Otherwise:

- share >= 0.65 -> owner/wearer;
- share <= 0.35 -> other;
- between -> uncertain;
- Gemini `audibility=noise` -> noise (not evidence of successful spatial rejection).

This is an **uncalibrated time share**, NOT a probability. These integration
thresholds and STT boundaries can change a turn label even when many relevant
frames are correct. The research screen's selected-active-frame operating point
does not directly validate this layer. Raw scores are available for all frames;
inference does NOT gate them by firmware `active` or by transcript ownership.

V1 triage added review flags for uncertain attribution, faint transcript,
insufficient coverage, unverified capture health and ANY within-turn positive/
negative frame-label transition. That last rule is conservative and uncalibrated:
it flags many correct turns and is not a calibrated uncertainty estimator.

**Accepted is not a ground-truth confidence guarantee.** REC_0020 turns 1/3 are
false-other predictions marked accepted; REC_0015 turn 14 misses a wearer fragment
and is accepted; REC_0013 noise-as-words turn is also accepted. The correction
queue alone does not catch every failure.
Those are V1 statuses. V2 now flags the REC_0020 short misses and REC_0013 noise
example for review, but still misses the mixed fragment and makes the wrong
REC_0008 turn 9 accepted. The unsafe-acceptance problem is reduced, not solved.

## 4. Frozen algorithms, fitting, parity and leakage boundaries

### 4.1 Candidates and frozen artifact

- **A:** `argon_t8_edge_bilateral_0ms` — 8-band spatial template, mean band LLR,
  exact causal edge-aware bilateral smoothing (window 10, sigma 1.2).
- **B:** `argon_anchored_lookahead150ms` — 8-band plus Fisher-weighted 12-unit
  bank, score `0.94 * (0.5 * t8 + 0.5 * w12) + 0.06 * broad`, then exact
  150 ms bilateral lookahead decoder from exp06.
- Use the actual code, not stale comments about filter center weights or window
  counts, if implementing a numerical port.

Frozen bundle path:

`D:\projects\brain2v2\ShipV1\.runtime\models\9297943e4408a4b11ab0d8e2937521b81776fd7899821f71ab64ec4bf551f06a.json`

Bundle SHA-256: `9297943e4408a4b11ab0d8e2937521b81776fd7899821f71ab64ec4bf551f06a`.

Port implementation SHA-256:
`c25719402a67c869103c6390a13c11e5afed38b962f5a3e86e5026e678b0f14f`.

The bundle contains `deployment`, `held_out` (keyed by source WAV hash),
`provenance`, `implementation_sha256` and `verification`. Source filenames alone
are not the exclusion key. Known reference WAVs select their held-out fit even
when copied to another folder. Inference refuses a selected bundle that trained
on the same source hash.

Reference fitting recordings: REC_0001_2618, REC_0002_229250, REC_0003_430990,
REC_0004_2638, REC_0005_2642, REC_0006_2645, REC_0007_2651, REC_0013_36898.

Thresholds are calibrated using recording-out-of-fold scores, including nested
exclusion for each reference recording's held-out bundle. The full deployment
fit uses all eight original reference recordings and out-of-fold calibration.
**New human labels were not added to fitting/calibration.**

### 4.2 Exact original-screen reproduction, already completed

On the original 5,500 selected legacy-labelled active frames:

| Candidate | Wearer frames | Other frames | TP | FP | Recall | FPR |
|---|---:|---:|---:|---:|---:|---:|
| A | 1,619 | 3,881 | 1,501 | 173 | 92.7116% | 4.4576% |
| B | 1,619 | 3,881 | 1,520 | 149 | 93.8851% | 3.8392% |

Counts match `ARGON_AREA/exp06_unified_master.json` exactly. Features, template
scores, causal decoder and lookahead decoder have direct numerical parity tests
against the original research definitions. Original reference source hashes were
checked (17/17 WAV/CSV/manual-mark files unchanged at that verification).

This is reproduction, **not a fresh independent test**. The entire synthetic
mixture experiment was not newly rerun in ShipV1; its pass/fail claims remain
those of your original report. Do not claim either the original 49-test suite or
the V2 69-test suite, V3 83-test suite or current 96-test suite proves
the physical chest/chin mechanism or production generalization.

### 4.3 Actual selected score thresholds in these runs

These are raw detector score thresholds; do not confuse them with 0.65/0.35 shares.

| Recording(s) | Fit | A threshold | B threshold |
|---|---|---:|---:|
| REC_0008_2657, REC_0015_2710, REC_0019_2744, REC_0020_2767 | full reference fit | 0.12319105808810007 | -0.009383825699251856 |
| REC_0013_36898 | held out REC_0013 | 0.11943892382561201 | -0.002005240833134787 |
| REC_0003_430990 | held out REC_0003 | 0.20236737024547502 | 0.07112996489895806 |
| REC_0004_2638 | held out REC_0004 | 0.11959100079567278 | -0.03594611300718101 |

**Leakage warning:** recording-held-out fits do not erase prior research/design
exposure. Some of these recordings were already inspected in ARGON development,
including music tests. Call them frozen follow-up/diagnostic evaluations, not
untouched blind test sets. Once new labels guide another modification, that
recording becomes development data for that modification.

## 5. Which recordings/labels are safe for what evaluation?

All original files below live under
`D:\projects\brain2v2\captures\field_20261021\`, each with `.wav` and matching `.csv`.
Do not confuse similarly numbered files from `field_20261019`.

| Recording | Duration | Confirmed/reported context | Use and confidence limits |
|---|---:|---|---|
| REC_0008_2657 | 58.8 s | Friend wears pendant; user walks beside him | Cross-wearer stress test ONLY, not ordinary account-owner voice recognition. 17 reviewed turns. Turn 2 truth is an explicit interpretation of the user's confirmation of B's definite wearer label; not separately timestamped. Keep separate from same-wearer results. |
| REC_0013_36898 | 100.0 s | Noise/silence and wearer test narration | Nine wearer speech turns and one noise turn manually labelled. Useful same-wearer diagnostic, but reused reference/protocol data; no dense frame truth supplied. Initial description mentioned another person ambiguously; do not infer extra other-speaker intervals from that wording. |
| REC_0015_2710 | 56.8 s | User wears pendant, two others, background music | Useful mixed conversation/music condition. 15 single-speaker turns; turn 14 contains wearer + other without a precise split. Do not force that turn into single-speaker scoring. |
| REC_0019_2744 | 24.65 s | User wears pendant with music; first returned turn is other | Nine reviewed turns; eight wearer. Possible anomaly suspected by user, NOT confirmed. Include separately and investigate; don't drop post hoc because results look bad. |
| REC_0020_2767 | 29.9 s | User wears pendant with music | All five returned turns manually wearer. Useful same-wearer music/short-utterance diagnostic. Background music audibility/SNR not quantified in this follow-up. |
| REC_0003_430990 | 116.65 s | Laptop playback at head height, user moving; no wearer speech reported | Negative playback test. Transcript includes spoken video content, not just instrumental music. 17 other-speech turns plus one noise turn. Some truth derives from explicit B-correct blank-field convention, not blind independent reannotation. |
| **REC_0004_2638** | **42.55 s** | **Unknown: possibly hanging, not worn** | **EXCLUDE from confirmed-worn wearer-attribution accuracy and wearer training until setup is resolved.** Preserve as exploratory mount/source-position test. Earlier definite-wearer-hello and definite all-other assumptions are not established. |

Additional label limits:

- User's convention: **blank human fields mean B was correct**. This is
  model-assisted confirmation and can favor B; it is not independent blind
  annotation. The convention applies to this reviewed batch, not arbitrary
  future empty CSVs or the unknown setup of REC_0004.
- REC_0019's `onwer` is a manually interpreted typo for `owner`.
- REC_0015's `me (haan be) rest is other` means wearer says those words, remainder
  other. It does NOT establish simultaneous overlap or an exact audio boundary.
- All six `manual_intervals.csv` files still contained headers only when read.
  **There is no new exhaustive 50 ms / word-level ground truth here.**
- Whole-turn labels do not validate that every padded millisecond is voiced by
  that speaker. Do not mechanically expand them to frame truth and report frame
  recall/FPR as if independently annotated.
- REC_0013's new transcript intervals extend past old protocol cutoffs in places
  (e.g. 56.078–61.228 s, 84.096–85.486 s). This flags boundary uncertainty, not a
  measured exact correction to the old 60 s / 85 s protocol boundaries.
- Both returned noise turns and VAD-rejected intervals must be audited separately
  from single-speaker ownership. No transcript does not mean no speech.

## 6. Historical V1 human findings: six-recording batch

These are the preserved baseline predictions. Human truth and exclusion rules
remain unchanged in V2; new prediction comparisons are in section 13.

### 6.1 Complete compact per-turn truth/prediction ledger

Symbols: **W** wearer, **O** other speech, **N** noise, **?** model uncertain,
**M** mixed speakers, **-** setup unknown. Lists are in `RESULTS.md` turn order.
Every raw transcript, exact source interval, score share and original human note
can be opened using the per-recording paths in section 9.

#### REC_0013_36898 — 10 turns

```text
Truth: N,W,W,W,W,W,W,W,W,W
A:     O,W,W,W,W,W,W,W,W,W
B:     O,W,W,W,W,W,W,W,W,W
```

Nine wearer narration turns are correctly attributed. First turn at 0.000–1.388 s
is user-labelled noise, but Gemini produced "kabhi to ho jata hai" and both
pipelines labelled it other/accepted. That is a transcription/noise-handling
failure, not a false wearer-positive. A flags 8/10 turns for review; B flags 2/10,
despite identical final ownership labels. Smoothing/review burden is a separate axis.

#### REC_0015_2710 — 16 turns

```text
Truth: W,W,O,W,O,W,W,W,O,O,O,O,O,M,O,O
A:     ?,O,O,W,O,W,W,?,O,?,O,O,O,O,O,O
B:     ?,O,O,W,?,W,W,?,O,W,O,O,O,O,O,O
```

Important rows:

| Turn | Source seconds | Human finding | A / B | Why it matters |
|---|---|---|---|---|
| 1 | 0.000–1.036 + 2.292–6.216 | wearer, describing blue LED | uncertain / uncertain | Both abstain on a real wearer turn. |
| 2 | 6.656–8.146 | wearer: "Aur yahi iska flaw hai" | other / other | Both miss wearer. |
| 5 | 14.816–17.076 | other: "Acha ye ye bhi train kiye ho kya?" | other / uncertain | A correct; B owner share 0.431858, not a calibrated probability. |
| 8 | 32.316–36.036 | wearer explaining main problem | uncertain / uncertain | A share 0.569892, B 0.623656: neither clears 0.65. |
| 10 | 39.416–40.156 | other: "Kaun si job?" | uncertain / owner | B false wearer, share 0.729730; A abstains at 0.527027. This turn's time overlaps the preceding returned transcript turn; audit STT boundaries before claiming a detector-only cause. |
| 14 | 49.136–52.056 | wearer says "Haan be", rest other | other / other | Both shares 0.0, status accepted. Known mixed-turn failure; exact split not labelled. |

Single-speaker counts exclude turn 14 but do not hide its failure:
A **11 correct / 1 wrong / 3 uncertain**; B **10 / 2 / 3**.
Each candidate flags 12/16 returned turns for review.

#### REC_0019_2744 — 9 turns

```text
Truth: O,W,W,W,W,W,W,W,W
A:     O,O,O,?,O,O,O,O,O
B:     O,?,O,?,O,O,O,O,O
```

- User labels first "shor sharaba" turn other; do not overwrite it as wearer
  merely because the general description said user + music.
- All eight remaining turns are wearer, including "I'm trying to speak" and
  repeated hellos. Neither candidate labels any of them wearer.
- A: **1 correct / 7 wrong / 1 uncertain**. B: **1 / 6 / 2**.
- All nine returned turns are needs_review in both candidates.
- B shares for wearer turns include 0.355102 (turn 2), 0.422222 (turn 4), and
  0.347826 (turn 9); do not interpret uncertain output as no positive frames.
- User suspects anomaly; physical/data cause not diagnosed. Do not assert a bad
  file, wrong channel, inverted pendant or exceptional SNR without measuring it.

#### REC_0020_2767 — 5 turns

```text
Truth: W,W,W,W,W
A:     O,O,O,?,?
B:     O,O,O,W,W
```

- First three hellos are wearer, but both models return other. Turns 1/3 have
  owner share 0.0 and status accepted in both pipelines: review gating misses them.
- Turn 4 (11.192–11.820 + 14.068–18.700 s): A share 0.638403, B 0.657414.
- Turn 5 (19.570–27.370 s, nursery-rhyme speech): A 0.617949, B 0.656410.
- Those B wins are **just above the integration 0.65 threshold**. They are not
  proof of a large acoustic margin or general superiority of the feature bank.
- A: **0 correct / 3 wrong / 2 uncertain**. B: **2 / 3 / 0**.

#### REC_0003_430990 — 18 turns

```text
Truth: O,O,O,O,O,N,O,O,O,O,O,O,O,O,O,O,O,O
A:     O,O,O,O,O,N,O,O,O,O,O,O,O,O,O,O,O,O
B:     O,O,O,?,O,N,O,O,O,O,O,O,O,O,O,O,O,O
```

No wearer-labelled transcript turns in either candidate. Turn 4 is explicitly
other; A share 0.317797 -> other, B 0.413136 -> uncertain. Turn 6 is confirmed
noise by the user's B-correct blank-field rule. A speech counts **17 / 0 / 0**;
B **16 / 0 / 1**. Noise is correctly labelled in both.

Do not turn zero positive TRANSCRIPT TURNS into zero positive AUDIO FRAMES:
this follow-up has not human-labelled the whole playback timeline at frame level.

#### REC_0004_2638 — 5 turns, **not confidently eligible**

```text
Truth: -,-,-,-,-
A:     O,O,O,O,O
B:     O,O,O,O,O
```

Transcript contains hellos at 23.900–25.100 s, 25.500–25.932 + 34.004–35.972 s,
and 36.272–38.772 s. Initially we called them missed wearer hellos based on the
first user description. **That conclusion was retracted** when the user said
he may not have been wearing the pendant. All five outputs are accepted/other,
but correctness relative to a worn-wearer hypothesis is unknown. Do not force
this clip into either positive or negative scored ground truth to improve results.

### 6.2 Aggregate and interpretation

From 63 returned batch turns, exclude from single-speaker speech scoring:
5 mounting-unknown (REC_0004), 1 mixed (REC_0015 turn 14), 2 noise (REC_0013
turn 1 and REC_0003 turn 6). Keep all those cases documented separately.

| Recording | Scored speech turns | A correct / wrong / uncertain | B correct / wrong / uncertain |
|---|---:|---|---|
| REC_0013 | 9 | 9 / 0 / 0 | 9 / 0 / 0 |
| REC_0015 | 15 | 11 / 1 / 3 | 10 / 2 / 3 |
| REC_0019 | 9 | 1 / 7 / 1 | 1 / 6 / 2 |
| REC_0020 | 5 | 0 / 3 / 2 | 2 / 3 / 0 |
| REC_0003 | 17 | 17 / 0 / 0 | 16 / 0 / 1 |
| **Total** | **55** | **38 / 11 / 6** | **38 / 11 / 6** |

- These 55 contain 28 wearer and 27 other-speech turns.
- A identifies **12/28 wearer turns**, B **14/28** (abstentions are not successful
  detections). A makes **0/27 false-wearer calls**, B **1/27**. These are small,
  unweighted TURN metrics, not the research frame operating point.
- These counts exclude the separately reported friend-wearer REC_0008; both A
  and B make a false-wearer call on its turn 9. Do not generalize A's 0/27 to all
  seven recordings or all users.
- Equal totals hide different sensitivity/false-owner tradeoffs and environments.
  Laptop negatives are numerous and easy; do not let them mask music wearer misses.
- No general winner selected. Do not infer zero real false-positive risk from 0/27.

## 7. Historical V1 cross-wearer test: REC_0008_2657

V1 predictions/counts below remain the baseline. See section 13 for V2 recovery,
new turn-6 regression and the turn-9 false-accepted decision.

The initial misunderstanding is settled: **friend wears pendant, user walks beside**.
Neither model used registered voice; the friend has no enrollment. This is useful
for testing spatial-template transfer across wearers, but it is not a new
independently collected multi-wearer benchmark.

17 returned turns, all eventually labelled via user corrections and confirmation
of unmentioned turns. Read the exact `human_labels_002.json` interpretation note
for turn 2 rather than treating it as an independently explicit timestamped label.

```text
Turn:   1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17
Truth:  O,W,O,W,W,O,O,W,O,W,W,O,W,W,W,W,W
A:      O,?,O,O,?,O,O,?,W,W,?,O,W,?, ?,?,?
B:      O,W,O,O,?,O,O,?,W,W,?,O,W,?, W,?,?
```

- A **7 correct / 2 wrong / 8 uncertain**; B **9 / 2 / 6**.
- Truth contains 11 wearer and 6 other turns. A identifies 2/11 wearer turns,
  B 4/11; both make one false-wearer call among the six other turns. These small
  counts are useful transfer diagnostics, not a generalized wearer-recall claim.
- Both reverse turn 4 (9.602–11.882 s: "Recording nahi ho raha hai?", wearer)
  and turn 9 (29.724–30.824 s: "Haan", other).
- B resolves wearer turns 2 and 15 while A abstains; this is not enough to declare
  B generally superior. Both true wrong decisions were already needs_review.
- Two accepted / fifteen review turns in A; three accepted / fourteen review in B.
- Source consists of 58.8 s; one merged session is 52.768 s. A shared Gemini
  response contains 17 segments; candidates do not get separate STT interpretations.
- Copying this recording for manual review did not change its source hash or fit
  selection. This is the only specifically requested WAV/CSV copy under ShipV1;
  the six-recording batch references originals in place.

## 8. What the findings do / do not say about your hypothesis

### Measured here

- Your numerical algorithms survive a faithful port and reproduce original metrics.
- Wearer detection can succeed on the reviewed quiet/noise narration and reject
  head-height laptop playback at the transcript-turn level.
- Cross-wearer and music examples show substantial missed/uncertain wearer turns.
- Some apparent A/B gains occur at the extra transcript-join threshold, not a new
  physical discovery. Some failures involve short words, time overlaps and merged
  speaker turns. The integration has its own failure modes.
- Correct decisions may be overflagged, and wrong decisions may be accepted.
- V2 now demonstrates substantial recovery with detectors/STT unchanged, so
  padding/weighting/triage were genuine integration issues. It also introduces a
  new false-wearer turn and leaves residual errors. See section 13; neither
  "everything is detector failure" nor "everything is just the join" is supported.

### Not established here

- That every miss is an acoustic-detector failure rather than segmentation/joining.
- That every miss is JUST joining rather than an acoustic score failure.
- That REC_0019 has corrupted audio or should be excluded.
- That an unknown-mount test demonstrates failure of the body-coupled mechanism.
- That chest/chin cues are wearer-independent identity proofs. Correlations and
  plausible physical interpretations need controlled cross-wearer/mount validation.
- That loud music is the ONLY cause: SNR/clipping, posture, mic incidence, gain,
  cross-wearer fit and timestamp errors were not causally isolated in this follow-up.
- That all speech is retained/transcribed, or that zero words are hallucinated.
- That a model which passed selected-active-frame screens is production-ready.

## 9. Artifact map: open the right files, not stale blank sheets

For EACH six-recording name, append it to:

`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\`

Files inside each recording folder:

| File | Meaning |
|---|---|
| `manual_review.csv` | **Original user-edited free-form notes/labels. Preserve exactly.** |
| `RESULTS.md` | Side-by-side original predictions and transcript, numbered turns, original-time spans |
| `A.transcript.json`, `B.transcript.json` | Session/segment IDs, exact piecewise spans, labels, owner_share, coverage, mean_margin, flags, status |
| `A.detector.json`, `B.detector.json` | Frozen score stream, score threshold, frame_ms=50, fit mode, bundle hash; all frames, not VAD-gated |
| `A.frames.csv`, `B.frames.csv` | Frame start/end seconds, score, threshold and binary wearer-presence prediction |
| `A.audacity_labels.txt`, `B.audacity_labels.txt` | Transcript-span label tracks on original audio time |
| `A.frame_labels.txt`, `B.frame_labels.txt` | Contiguous full-timeline wearer-like/not-wearer-like score runs, including outside transcript; not a speech classifier |
| `manual_intervals.csv` | Blank interval-truth template, currently no new interval truth |
| `recording_context.json` | Initial user description, NOT ground truth injected into models |
| `context_update_20261027.json` | Exists for REC_0004/0019; latest uncertainty clarification supersedes older assumptions |
| `source_reference.json` | Original WAV/CSV paths and SHA-256 hashes |
| `run_manifest.json` | Exact immutable upstream stage paths, shared STT paths, independent joins, comparison sidecar |
| `comparison.json` | Model differences, NOT a scored human verdict |

Batch-level `source_hashes.json` verifies original sources (12/12 WAV/CSV hashes
unchanged). `consolidated_results.json` is **prediction counts**, not accuracy.
`ALL_RESULTS.md` links all 63 returned turns. `INDEX_e181017be6f8.md` is the batch index.

For the friend-wearer recording, use:

`D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\`

It additionally has copied WAV/CSV, source-copy hash checks, `recording_context.json`,
`human_labels_001.json` / `partial_evaluation_001.json` (OLD partial review),
and **`human_labels_002.json` (final 17-turn truth)**, **`evaluation_002.json` (V1)**,
**`evaluation_003.json` (V2)** and **`review_v2_20261027/` (V2 output)**.
Do not stop at the old nine-turn partial score or confuse V1 evaluation_002 with V2.

General immutable runtime artifacts:

- `D:\projects\brain2v2\ShipV1\.runtime\artifacts\audio.import\`
- `...\speech.vad\`, `...\sessions.split\`, `...\detectors.predict\`
- `...\transcribe.normalize\`, `...\attribution.join\`, `...\comparison.sidecar\`
- V2 joins: `D:\projects\brain2v2\ShipV1\.runtime\artifacts\attribution.join_v2\`
- Paid raw responses/usage: `D:\projects\brain2v2\ShipV1\.runtime\calls\`
- Run manifests: `D:\projects\brain2v2\ShipV1\.runtime\runs\`
- Rebuildable SQLite projection: `D:\projects\brain2v2\ShipV1\.runtime\brain2.db`

Use recording-level run manifests to discover exact hashed artifact filenames.
Do not guess them or scrape all artifacts indiscriminately: old revisions exist.

## 10. Code and commands: avoid repeating paid work

Key code under `D:\projects\brain2v2\ShipV1\`:

| Path | Role |
|---|---|
| `brain2/argon.py` | Frozen numerical feature/template/decoder port |
| `brain2/calibration.py` | Explicit reference fitting / nested OOF thresholds; **do not casually rerun fit after new labels** |
| `brain2/detectors.py` | Source-hash holdout selection; inference has no enrollment/energy gate |
| `brain2/audio.py` | Import validation, source integrity, original stereo access, anti-aliased front audio |
| `brain2/speech.py` | Recall-first Silero and original-time spans |
| `brain2/sessions.py` | Pre-merge sessions and exact maps |
| `brain2/transcribe.py` | Gemini request/response caching and normalization; one context per session |
| `brain2/attribution.py` | **Inspect this first for share-threshold and triage effects** |
| `brain2/orchestrator.py` | Thin shared graph; A/B/both selection |
| `brain2/comparison.py` | Independent disagreement sidecar |
| `brain2/store.py`, `brain2/mcp_server.py` | Retrieval and correction overlay; not detector ground truth |
| `export_review.py`, `batch_review.py` | Review exports, full frame tracks, resumable batch |
| `tests/test_core.py` | Numerical parity, causality/lookahead, timing, caching, source/mark preservation, MCP, export/batch checks |
| `tests/test_attribution_v2.py` | 20 V2 weighting/interpolation/taper/overlap/triage/provenance regressions |
| `replay_join_v2.py` | Cached-only comparison over all seven recordings; no STT, detector inference or DB indexing |

Offline checks and non-destructive versioned replay (no new transcription calls):

```powershell
cd D:\projects\brain2v2\ShipV1
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
..\.venv\Scripts\python.exe -B main.py status
..\.venv\Scripts\python.exe -B .runtime\reviews\batch_six_20261027\evaluation_20261027\build_summary.py
..\.venv\Scripts\python.exe -B replay_join_v2.py
```

`build_summary.py` does V1 arithmetic from an EXPLICIT manually interpreted map and
refuses to overwrite changed immutable outputs. It is NOT a phrase-matching label
parser. Changing interpretations requires a new versioned evaluation, not editing
the human CSV or pretending the previous report never existed.
`replay_join_v2.py` was already run twice with identical results; a repeat is an
optional integrity/reproduction check, not new research. It writes only its versioned
review outputs and new join artifacts, verifies protected hashes and makes no paid
calls. For a further proposed rule change, use a NEW V3 research/output version;
do not overwrite V2 or tune until a desired aggregate appears.

Standalone stages and optional full reruns are documented in README/CONTRACTS.
Existing paid responses are keyed by actual audio, prompt, model, schema and
generation settings. A parser/attribution change should not require another STT
call. Changing request content CAN incur a new call. Never delete a call lock or
raw response simply to force a retry; an interrupted call may already have billed.

Completed execution evidence:

- V1 suite passed 49/49, V2 suite 69/69, V3 suite 83/83; current suite **96/96
  pass**, including the V4/ECAPA additions. Tests prove covered behavior, not
  general acoustic accuracy.
- Real local MCP in OpenCode connected and returned cited candidate-tagged evidence.
- A-only/B-only/both reruns reused the same respective candidate artifacts and STT.
- Initial cross-wearer recording: 1 shared paid call. Six-recording batch: 9 more
  calls for 9 sessions, not 18 calls for two candidates. Total saved responses 10.
- Across those 10 responses: 11,727 input / 6,218 output / 9,233 thinking tokens.
  No actual dollar cost claimed because billing rates were not configured.
- Batch workers were parallelized at the user's request; cache/locks prevented
  duplicate paid requests. No original audio/human annotations were overwritten.
- V2 replay: 246 protected files unchanged, paid cache 10 -> 10 with all response
  hashes unchanged. Existing MCP database unchanged; original V1 evaluations remain.

## 11. Recommended next research — diagnose before inventing another model

**Updated after V4 ECAPA:** broad P0, V2/V3 adapters, Resemblyzer ablation, custom
ECAPA reconstruction/enrollment and uncertain-only replay are completed. Continue
from the residuals below and section 15, not by repeating the loader or assuming voiceprints
solve identity. New proposals are NOT measured fixes.
Predeclare units, data split and acceptance criteria before further changes.

### Next research: product scope, independent confirmation, controlled ablations

1. **Borrowed-pendant scope:** ECAPA now ranks the likely account user above the
   friend, but both are below the positive threshold and confident wearer labels
   stay locked. Decide the product's wearer=account precondition explicitly;
   uncertain-only inference cannot authenticate an already locked wearer label.
2. **Independent confirmation:** test new named speakers, sessions, mounting and
   environments. Resemblyzer's old high scores of multiple people were real, but
   ECAPA's better separation on these inspected clusters is not universal proof.
   Preserve target-role distinctions and B-assisted label provenance.
3. **Causal ablations:** backend, normalization, Hindi enrollment, Top selection
   and fusion policy all changed. Hold the other factors fixed before claiming
   volume normalization was the sole culprit. Added speech/noise mixtures are
   not equivalent to scaling one unclipped waveform.
4. **Targeted timing:** REC_0015 "haan be" boundary remains unknown. The 47.50–52.50 s
   diagnostic is exported; ask the user for the exact word time before declaring
   an acoustic failure or an STT timestamp correction.
5. **Remaining cases:** REC_0015 turn 2 remains other because the user policy locks
   long-other decisions; turn 10 is overlap-blocked uncertain. The noise-as-words
   error in REC_0013 remains unresolved. V4 resolves the REC_0019/0020 wearer
   cases on this set, so do not repeat the old diagnosis as if no improvement exists.
6. **Policy/triage:** pause guard refinement now passes clean narration and retains
   mixed review; it is still a heuristic. Any expansion of voice eligibility or
   identity checks on locked turns is a NEW product decision, not a silent fix.

### P1: Validate transfer and labels without leakage

- Keep same-wearer and friend-wearer results separate. Spatial templates are not
  inherently proven universal because no speaker embeddings were used.
- Establish worn vs hanging, channel orientation, gain/clipping and source setup
  before using uncertain recordings as positive or negative training evidence.
- Quarantine REC_0004 from confirmed-worn scores until resolved. Do not exclude
  REC_0019 merely because it hurts scores. Report suspected anomalies separately.
- Treat this now-inspected reviewed set as diagnostic/development data for any
  change motivated by it. Reserve new wearer/session/recording-disjoint tests for
  confirmation. Correct labels versionedly; never silently change old baselines.
- Blank=B-correct labels are lower-independence evidence than blind timed labels.
  Make that limitation visible in reports, especially if comparing A vs B.

### P2: Improve the interface contract only if evidence supports it

- Explore segment joining that better respects speech timing and speaker changes,
  starting from the implemented V2—not by repeating its padding-weight fix.
- Avoid turning a short backchannel into an identity decision from neighboring
  text or propagating a Gemini speaker cluster as a permanent person ID.
- Preserve mixed/uncertain outcomes. A scalar owner-presence stream cannot prove
  simultaneous overlap by itself.
- V2 replaced "any sign flip" with voiced-only disagreement/short-other review;
  V3 additionally reviews short/abutting owner turns, fixing the known turn-9
  acceptance regression. Zero wrong accepted spatial turns on these 72 examples
  is still not calibrated confidence, and conditional account fusion has accepted
  identity errors on the borrowed-pendant clip. Keep the target/policy explicit.
- Keep noise/transcription hallucination errors separate from acoustic ownership;
  improving the detector cannot by itself fix hallucinated words in silence.

### Lower priority: music residuals and on-device port

The user explicitly deferred solving extreme music for early product updates.
Continue recording per-condition failures and do not hide them in averages.
There is no authorization here to build a cancellation subsystem, change hardware,
install a heavy model stack or spend large API budgets merely because the music
examples are difficult. Likewise, zero lookahead is not an ESP32 benchmark.

## 12. Handoff rules and requested follow-up deliverable

- Research in an isolated area allowed by your applicable instructions; this doc
  is not permission to overwrite parent captures, ShipV1 code, frozen bundles,
  firmware, or human annotations. Treat these as read-only reference evidence.
- Keep both original candidate baselines and their separate outputs reproducible.
- No automatic training on these new evaluation labels, silent threshold tuning,
  whole-recording exclusion based on bad results, or aggregate accuracy that counts
  uncertain as correct. Any explicit development use must be declared and split.
- Do not use the 2026-10-19 room-speaker REC_0008 as if it were the 2026-10-21
  friend-wearer REC_0008. Full recording names and campaign paths matter.
- Do not re-enable Resemblyzer/voiceprint/LLM wearer decisions by default. Your
  previous short-window embedding fusion was a negative finding, not untried work.

Please return a follow-up report that states:

1. Which failure examples were analysed, and which exact truth/setup is trusted.
2. Detector vs join vs STT vs triage diagnosis, with measured evidence and unknowns.
3. One or a few controlled changes with predeclared acceptance criteria and a
   truly separate confirmation set; include abstentions, false owner, missed wearer,
   mixed turns, noise errors, per-condition/worst-recording and review burden.
4. Reproduction commands, source/model hashes, versioned labels and unchanged-source
   checks. Prefer cached local computation over repeating paid transcription.
5. Whether a proposed change helps everyday use, rather than merely optimizing a
   repeatedly inspected benchmark. Report failures and no-improvement results too.

**Bottom line:** integration preserved your original numerical results, but human
review exposed domain/label/segmentation/decision-layer limitations. Continue from
these recorded examples and uncertainty boundaries; do not discard the physics
hypothesis or declare it universally validated based on either metric alone.

## 13. Join V2 — preserved implemented comparison before V3

**This is the preserved V2 continuation point; section 14 is newer.** The numerical detector and model fits
are exactly the same as V1. Only the attribution/join, callers, configuration,
diagnostics and review rules changed. The human truth and inclusion policy were
not changed to improve the results. No further research was launched by this
handoff update.

### 13.1 Implemented rules — not merely ARGON's simulated proposal

`brain2/attribution.py` now supports
`run(import_path, transcript_path, detector_path, speech_path=None)`.
The standard orchestrator supplies its cached `speech.vad` path. The standalone
`main.py join ... --speech <artifact>` also enables V2; omitting that argument
deliberately retains legacy V1 behavior.

V2 does the following, independently for A and B:

1. Validate that VAD, transcript, detector and import refer to the same recording,
   VAD uses 32 ms windows, and probability coverage/duration matches the source.
2. Interpolate probabilities at detector frame centers `(i + 0.5) * 50 ms` from
   VAD centers `(j + 0.5) * 32 ms`, with endpoint clamping.
3. Intersect frames with EXACT piecewise `source_spans`, never the removed gaps.
   Disjoint intersections of one frame add their overlap durations but count as
   one frame for taper/disagreement diagnostics.
4. Use weight `overlap_ms * max(0, silero_probability - 0.15)^2 * taper`.
   At 12+ frames, first four taper values are `[0.10, 0.25, 0.50, 0.75]`, last
   four `[0.75, 0.50, 0.25, 0.10]`, interior 1. At 6–11 frames, only the first
   and last are 0.20. Shorter turns use all 1.0.
5. Compute speech-weighted `owner_share` and `mean_margin`; preserve
   `raw_owner_share`. If summed effective weight is below 1e-6, fall back to raw
   overlap duration and expose `weight_fallback`. Do not invent speech evidence.
6. Keep the existing 0.65/0.35 owner-share cutoffs and 90% detector-coverage rule.
7. If maximum interpolated VAD inside covered frames is below 0.25, label noise
   with `low_vad_noise`; **retain original text/audio and flag needs_review**.
   This is a heuristic, not proven absence of speech.
8. If a turn starts more than 20 ms before the running previous end in the SAME
   transcript session, force uncertain and flag `overlapping_segment_timestamp`.
   This state resets between sessions. No physical speaker overlap is inferred.
9. Replace the V1 any-frame sign-flip flag with a voiced-only rule: at least four
   frames with probability >= 0.45 and at least 15% minority owner/other votes.
10. For an other-labelled turn with fewer than 1,000 ms of frames at VAD >= 0.35,
    add `short_utterance_review`. The guard follows the proposed 50 ms frame-count
    approximation; exact cropped voiced-overlap duration is also exposed.

The implementation records `join_version`, VAD artifact ID/hash, raw/weighted
share, coverage, maximum VAD, voiced-owner fraction, voiced frame count/durations,
fallback and flags. New artifacts use **`attribution.join_v2`**, not old join files.
Parameters live under `SHIPV1_JOIN_*` in `.env.example`. No post-replay threshold
tuning was performed to force an expected aggregate. These rules are **not
calibrated confidence estimates** and do not make VAD a target-speaker oracle.

### 13.2 Full measured before/after — current tables

Values are **correct / wrong / uncertain** on single-speaker speech turns.

| Recording / scope | Scored turns | A V1 | A V2 | B V1 | B V2 |
|---|---:|---|---|---|---|
| REC_0013 | 9 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 |
| REC_0015 | 15 | 11 / 1 / 3 | 12 / 1 / 2 | 10 / 2 / 3 | 12 / 1 / 2 |
| REC_0019 | 9 | 1 / 7 / 1 | 4 / 1 / 4 | 1 / 6 / 2 | 5 / 1 / 3 |
| REC_0020 | 5 | 0 / 3 / 2 | 3 / 2 / 0 | 2 / 3 / 0 | 3 / 2 / 0 |
| REC_0003 | 17 | 17 / 0 / 0 | 16 / 0 / 1 | 16 / 0 / 1 | 16 / 0 / 1 |
| **Six-recording scored subtotal** | **55** | **38 / 11 / 6** | **44 / 4 / 7** | **38 / 11 / 6** | **45 / 4 / 6** |
| REC_0008, friend wearer | 17 | 7 / 2 / 8 | 13 / 2 / 2 | 9 / 2 / 6 | 12 / 2 / 3 |
| **Combined** | **72** | **45 / 13 / 14** | **57 / 6 / 9** | **47 / 13 / 12** | **57 / 6 / 9** |

REC_0004's five turns are replayed/exported but **not scored**. Two noise turns
and the mixed turn are also outside this speech-only table and remain in the
special-case report. No apparent gain is obtained by silently discarding REC_0019.

| Safety / review metric, same 72 turns | A V1 | A V2 | B V1 | B V2 |
|---|---:|---:|---:|---:|
| Wearer detected / 39 wearer turns | 14 | 28 | 18 | 30 |
| False wearer / 33 other turns | 1 | 2 | 2 | 2 |
| Speech turns flagged needs_review | 51 | 35 | 43 | 32 |
| Wrong speech labels marked accepted | 2 | 1 | 2 | 1 |
| REC_0013's 9 speech turns flagged needs_review | 8 | 0 | 2 | 0 |

Differences from ARGON's simulation narrative must remain explicit:

- Main exact-label improvement **57/72 correct, six wrong** reproduces for both.
- Wearer detections are **A 28/39, B 30/39**, not 29/39 each.
- Baseline B false-wearer count on REC_0015 is **one**, not two, under the saved
  human interpretation; that one becomes uncertain rather than a definite other.
- Combined B false-wearer count stays two; A increases one -> two. Total gains do
  not establish improved false-owner safety on every condition.
- The earlier 93.9% selected-frame screen and these 79.2% exact turn labels still
  have different units, conditions and label granularity. Do not compare them as
  a like-for-like production accuracy gain/drop.

### 13.3 V2 compact prediction ledgers

Use the SAME human truth as sections 6/7. These are new predictions only.
Symbols: W wearer, O other speech, N noise, ? uncertain. Order is unchanged.

```text
REC_0013_36898
V2 A: O,W,W,W,W,W,W,W,W,W
V2 B: O,W,W,W,W,W,W,W,W,W

REC_0015_2710
V2 A: ?,O,O,W,O,W,W,W,O,?,O,O,O,O,O,O
V2 B: W,O,O,W,?,W,W,W,O,?,O,O,O,O,O,O

REC_0019_2744
V2 A: O,W,O,W,?,?,?,?,W
V2 B: O,W,O,W,?,?,W,?,W

REC_0020_2767
V2 A: N,W,O,W,W
V2 B: N,W,O,W,W

REC_0003_430990
V2 A: O,O,O,?,O,N,O,O,O,O,O,O,O,O,O,O,O,O
V2 B: O,O,O,?,O,N,O,O,O,O,O,O,O,O,O,O,O,O

REC_0004_2638 (setup unknown, not scored)
V2 A: O,O,O,O,O
V2 B: O,O,O,O,O

REC_0008_2657 (friend wearer)
V2 A: O,W,O,W,W,W,O,W,W,W,W,O,W,W,W,?,?
V2 B: O,W,O,W,W,W,O,W,W,W,W,?,W,W,W,?,?
```

### 13.4 Regression and residual ledger — start next research here

| Case | V2 observed outcome | Research implication |
|---|---|---|
| REC_0008 turn 4, true wearer | Recovered on A/B | A real join-layer improvement. Broad padding-dilution diagnosis need not be repeated. |
| **REC_0008 turn 6, true other** | **Correct other -> false wearer on A/B**, still review flagged | New regression: speech weighting/taper can emphasize the wrong speaker/boundary tail. Inspect credible word timing and weighting; do not claim taper prevents all bleed. |
| **REC_0008 turn 9, true other** | **Still false wearer, now accepted on A/B** | Main remaining false-acceptance safety case. Reduced review spam has an unsafe tradeoff. |
| REC_0015 turn 10, true other | B owner -> uncertain; A stays uncertain; overlap flag | Timestamp guard prevents a definite false-owner call; it does not resolve who spoke the overlapping interval. |
| **REC_0015 turn 14, mixed** | **Still other/accepted**; wearer "haan be" missed | Obtain precise source interval. Do not label the whole turn wearer or infer simultaneous overlap. |
| REC_0015 turn 2, true wearer | Still other, review flagged, on A/B | Remaining acoustic/temporal miss, not proof that all detector errors were fixed. |
| REC_0019 | A 4 correct / 1 wrong / 4 uncertain; B 5 / 1 / 3 | Recovery is substantial but incomplete. Turn 3 remains false other; keep suspected anomaly visible. |
| **REC_0020 turn 1, true wearer** | **Other -> noise**, needs_review, on A/B | The new low-VAD guard can itself be wrong. Retaining evidence and flagging is essential; investigate safer noise/abstention behavior. |
| REC_0020 turn 2, true wearer | Recovered as wearer/accepted on A/B | Confirms weighting can repair a short-turn dilution case without detector retraining. |
| REC_0020 turn 3, true wearer | Still other, now needs_review | Triage repaired, identity not repaired. Do not score review routing as correct ownership. |
| REC_0020 turns 4/5, true wearer | Both now wearer/accepted | A catches up on these turns; not a universal advantage of one frozen candidate. |
| REC_0013 noise turn 1 | Still other, now needs_review; max VAD ~0.546 | Below-0.25 noise guard does not catch this STT/noise error. Do not report the hallucinated/noise words as fixed. |
| REC_0013 speech turns 2–10 | Nine correct; no speech-review flags in A/B | Review-burden success, not evidence that all review thresholds are calibrated. |
| REC_0003 turn 4, true other | A correct other -> uncertain; B stays uncertain | Small negative-playback abstention regression. No wearer-labelled transcript turns, but not a new full-frame FPR result. |
| REC_0004 | Outputs visible, excluded | Setup uncertainty is unchanged. Do not reclassify mounting to manufacture a success or failure. |

**Do not hide regressions behind unchanged per-recording wrong totals.** For the
friend-wearer clip, V2 fixes one old error and creates another, so wrong-count
total stays two even though the failure set changes. Full per-turn evidence is in
the CSV/JSON below. Do not conclude "no risk to precision" from overall improvement.

### 13.5 Exact new artifact paths and how to avoid mixing versions

Primary V2 batch directory:

`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v2_20261027\`

Inside it:

- `SUMMARY.md`: before/after per recording, speech review burden, false acceptance
  and special-case status, including the quarantined recording.
- `V1_VS_V2.csv`: all 80 turns x two candidates, with stable segment ID, human
  truth, text, old/new label, raw/weighted share, flags and accepted/review status.
- `comparison_summary.json`: all metrics and turn details, original-input and
  paid-response hashes, attribution-code hash and verified protected-file count.
- `<recording>/A.transcript.json` and `B.transcript.json`: new joined evidence.
- `<recording>/run_manifest.json`: references unchanged import/VAD/sessions/STT/
  detectors plus NEW independent joins. `<recording>/RESULTS.md` is the new
  prediction display, not new truth. New blank manual sheets are NOT evidence
  that the previous human labels disappeared.

Friend-wearer V2 directory and score:

- `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\review_v2_20261027\`
- `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\evaluation_003.json`

Keep `evaluation_002.json` (V1) and `human_labels_002.json` (truth) separate from
`evaluation_003.json` (V2 score). Human truth and original review CSVs are unchanged.

Frozen V2 join code SHA-256 at its verified replay:
`5857a70bdd8acc17da515d5dc8df34bdc54e038d0e767fc34a7864d377fbb915`.
The frozen detector implementation/model hashes in section 4 are unchanged.

### 13.6 Verified execution boundary and remaining research request

- All **69 tests pass**, including 20 V2-specific regression/integration tests.
- Synthetic padding, short-miss, overlap and edge-flip cases were reproduced
  before implementation. No detector fitting or raw score changes were needed.
- V2 replay ran twice with identical results. Raw shares match corresponding V1
  shares to 1e-12; text, segment IDs and source intervals remain identical.
- **246 protected files unchanged**: frozen numerical/calibration/detector code,
  model bundle, source WAV/CSV and approved copy, prior human labels/evaluations,
  upstream cached artifacts, paid responses and existing MCP SQLite file.
- Paid response cache **10 -> 10**, all response hashes unchanged. The replay
  calls neither Vertex, detector inference, model fitting nor database indexing.
- The existing MCP projection remains V1; V2 is a separate file-based evaluation,
  not an automatic deployment or winner selection.

**Historical post-V2 task, now partly completed by V3 (section 14 supersedes):** inspect the remaining cases in 13.4, especially the new
turn-6 false wearer and accepted turn-9 error in REC_0008, mixed "haan be", and
the low-VAD false-noise case. Separate measurement-backed detector/word-timing/
join/triage diagnoses from hypotheses. Request targeted timing annotation when
needed. Predeclare acceptance criteria covering false wearer, false acceptance,
missed wearer, uncertainty and review burden; retain per-condition breakdowns.
Use a new versioned research/output folder for any further variant, and obtain
an independent confirmation set before calling the next change a general gain.

Do NOT repeat the broad V1/V2 implementation, overwrite the preserved evaluations,
feed these labels silently into training, re-enable voiceprint/LLM wearer decisions,
or solve extreme music by default. The frozen A/B models remain separate baselines.

## 14. V3 + registered voice — latest measured experiment

### 14.1 What was implemented without touching V1/V2

- Spatial adapter: `D:\projects\brain2v2\ShipV1\brain2\attribution_v3.py`.
  Handover attenuation on the declared abutting/high-onset/low-tail pattern;
  low-VAD speech abstention rather than forced noise; short/abutting owner review;
  internal low-VAD gap review. No recording IDs or human labels enter these rules.
- Original `brain2/attribution.py` and `replay_join_v2.py` were not modified.
  V1/V2 remain reproducible; default orchestration is V2, not this research adapter.
- Standalone local evidence: `brain2/voiceprint.py`. Existing Resemblyzer centroid,
  front/top separately, source-time VAD >=0.40, >=2 s turn eligibility and >=2.5 s
  within-session speaker-pool eligibility. No cross-session spk_N pooling.
- Experimental account hypothesis: `brain2/voiceprint_fusion.py`. Declared 0.78/
  0.68 similarity thresholds, >=3 s pool and >=0.45 spatial anchor, with no rescue
  of merged/overlapping turns. Pure spatial owner_label is never replaced.
- Voice-induced changes and unknown/conflicting identity are review flagged.
  `account_identity_verified` is never asserted. All stages remain outside MCP.
- CLI stages: `main.py join-v3`, `main.py voiceprint`, `main.py fuse-voiceprint`.
  Offline whole replay: `replay_join_v3_voiceprint.py`.

This is an experiment approved by the latest user request, not an automatic
reintroduction of failed voiceprint arbitration into the production pipeline.
The earlier negative embedding findings were not erased; this pooling variant
was tested as a new, separately inspectable hypothesis.

### 14.2 Measured spatial progression and the failed gate

| Metric, physical-wearer target | A V1 | A V2 | A V3 | B V1 | B V2 | B V3 |
|---|---:|---:|---:|---:|---:|---:|
| Correct / 72 | 45 | 57 | 58 | 47 | 57 | 58 |
| Wrong / 72 | 13 | 6 | 4 | 13 | 6 | 4 |
| Uncertain / 72 | 14 | 9 | 10 | 12 | 9 | 10 |
| Wearer identified / 39 | 14 | 28 | 28 | 18 | 30 | 30 |
| False wearer / 33 | 1 | 2 | 1 | 2 | 2 | 1 |
| Wrong speech labels accepted | 2 | 1 | 0 | 2 | 1 | 0 |
| Speech turns needing review / 72 | 51 | 35 | 46 | 43 | 32 | 45 |

Correct/wrong/false-accepted headline counts reproduce the V3 proposal. Review
burden does NOT match its projected A 38 / B 35. Both candidates fail the
predeclared clean-narration zero-review gate: REC_0013 speech turns 7/9 are still
correct but flagged `multi_utterance_merged_turn`. A silent gap is not proof of
two speakers. All other recorded V3 gates pass on this inspected set.

Special cases:

- REC_0008 turn 6 becomes correct other again; turn 9 remains false wearer but is
  now reviewed. Its physical score is A 14/1/2, B 13/1/3 over 17 turns.
- REC_0020 turn 1 now uncertain, not false noise; turns 2/4/5 wearer. Turn 3 is
  still a reviewed acoustic/timing miss.
- REC_0015 mixed turn 14 is now reviewed without guessing the word boundary.
  The 47.50–52.50 s diagnostic CSV is exported; user timing confirmation still needed.
- REC_0013's first noise-as-words turn is still unresolved other/review. REC_0004
  mounting remains unknown and is excluded from scored wearer/identity results.

### 14.3 Account-voice fusion — useful same-wearer gains, not universal identity

On 55 same-wearer/account-owner speech turns, the target roles coincide:

| Candidate | V1 spatial | V2 spatial | V3 spatial | V3 + registered voice, primary front |
|---|---|---|---|---|
| A | 38/11/6 | 44/4/7 | 44/3/8 | **52/2/1** |
| B | 38/11/6 | 45/4/6 | 45/3/7 | **51/2/2** |

Both fused candidates identify 26/28 account-owner turns with 0/27 false account
owners on this set; 35/55 require review. The two remaining wrong fused turns are
REC_0015 turn 2 and REC_0019 turn 3; proposal gates do not permit their rescue.
No post-evaluation gate relaxation was performed.

Top-channel diagnostic fusion is **46/3/6 for both**, not the primary result.
Front was chosen before outcomes, not by max score. An exploratory voice-only
cluster control gives **42/9/4**, with **9 false account owners / 27 other turns**.
Pooling addresses duration but not identity specificity/cluster contamination.

Key front cluster similarities:

| Recording / cluster | Front cosine | Top cosine | Selected voiced seconds |
|---|---:|---:|---:|
| REC_0013 wearer narration spk_1 | 0.8999 | 0.8391 | 34.660 |
| REC_0015 spk_1 (contains wearer plus some non-wearer/mixed content) | 0.8411 | 0.7839 | 26.262 |
| REC_0015 spk_2 (other) | 0.8289 | 0.7888 | 11.938 |
| REC_0015 spk_3 (other) | 0.8025 | 0.7636 | 3.148 |
| REC_0019 wearer spk_1 | 0.8026 | 0.7790 | 8.894 |
| REC_0020 wearer spk_1 | 0.8168 | 0.7701 | 9.166 |
| REC_0008 friend/wearer spk_1 | **0.8168** | 0.7554 | 29.962 |
| REC_0008 likely account user beside pendant spk_2 | **0.7910** | 0.6958 | 3.232 |

For REC_0008 **both front clusters match the proposed account threshold**, and
friend ranks higher. Fused front account output is owner for ALL 17 turns on
both candidates. Under an explicitly conditional two-known-human-voices account
mapping, that is **6 correct / 11 wrong**, with wrong accepted identity decisions
A 2 / B 3. Account identities were not independently annotated per turn, so do not
report those as verified biometric rates. Raw ambiguity itself is enough to reject
the claim that this experiment proves borrowed-pendant identification.

Physical wearer evaluation must not be inverted silently or replaced with those
account labels. Keep both targets and their uncertainty provenance visible.

### 14.4 Historical V3 backend/enrollment facts — V4 reconstruction is newer

- Resemblyzer loads locally on CPU. No package installation or model download.
- At V3, ECAPA/WeSpeaker checkpoint directories existed but speechbrain,
  pyannote.audio, wespeaker and torchaudio were absent; no installed stronger
  wrapper backend was runnable. V4 now reconstructs ECAPA directly in Torch
  without those wrappers. The old inventory was not proof this was impossible.
- Existing `D:\projects\brain2v2\corpus\gallery.npz`: 256-dim centroid from 623
  windows of REC_0001_2749.wav, REC_0002_3173.wav, REC_0003_469205.wav. The optional
  ENROLL_hindi_3398.wav exists but was not silently added to the registration.
- ECAPA's 192-dim gallery is incompatible with Resemblyzer and was not compared
  across embedding spaces. No new enrollment or model training occurred.
- Gallery SHA-256: `97d54b6bac97a6ecc0fc89e2854cdd5d6112dbfee88e13e4bc4c30a66e2ac3e8`.
- Resemblyzer checkpoint SHA-256: `39373b86598fa3da9fcddee6142382efe09777e8d37dc9c0561f41f0070f134e`.
- Source audio is anti-aliased to 16 kHz separately for each channel; VAD-selected
  original intervals are unioned to avoid duplicated samples. No absolute-energy
  gate, extra normalization or hidden WebRTC trimming was added. Short turns are
  duration-ineligible, not assigned a fabricated trustworthy embedding.

### 14.5 Exact latest files / integrity / next research

Root: `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v3_voiceprint_20261027\`

- `summary.json`: metrics, all gate pass/fail values, target-role caveats and all
  protected hashes. Under fused `_account` keys, inherited generic scorer names
  such as wearer_total mean account-owner target counts; do not mix metric scopes.
- `ALL_COMPARISONS.csv`: every turn, both candidates, V1/V2/V3/fused account labels,
  voice score/duration, flags and status. `CLUSTER_SCORES.csv`: front/top pools.
- `<recording>/COMPARISON.md`, `A.fusion.json`, `B.fusion.json`,
  `voiceprint_evidence.json`, and `spatial/` exports.
- `VOICE_ONLY_CONTROL.json`: exploratory label-only control, all marked review;
  do not compare its false-accepted policy as if calibrated.
- `REC_0015_47p50_52p50_diagnostic.csv`: 100 original-time frame rows, no audio copy.
- Friend folder: `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\review_v3_voiceprint_20261027\`
  and separate `evaluation_004.json`. Original human truth/evaluation_002/003 unchanged.

Verification: **83/83 tests pass**, including short-turn pooling/session-isolation
and incompatible-gallery checks. Repeated replay is idempotent, using cached
embeddings. **363 protected files unchanged**, paid responses **10 -> 10**.
No audio copies, model changes, human-label edits, default-orchestrator change,
or MCP indexing/promotion. Market competitor architecture/superiority, claimed
backend EER ratios, production model licensing and liveness were not verified.

Next research should test identity specificity and cluster purity with blind named
speaker labels/new sessions, not merely tune thresholds until the same 55-turn
number rises. Preserve the same-wearer gain AND borrowed-pendant failure, failed
narration gate, top-channel sensitivity and review workload. The observed high
cosines of multiple people rule out treating a pooled match as confirmed identity.

## 15. V4 pure-Torch ECAPA / uncertain-only resolution — current baseline

### 15.1 Verified reconstruction and registration

Do not reconstruct the loader again: `brain2/ecapa.py` strictly loads the local
checkpoint with **231/231 state tensors**, using Torch/NumPy already installed.
No SpeechBrain/torchaudio install, model download or optimizer is involved.

Checkpoint:
`D:\HuggingFace_models\hub\models--speechbrain--spkrec-ecapa-voxceleb\snapshots\0f99f2d0ebe89ac095bcc5903c4dd8f72b367286\embedding_model.ckpt`

Checkpoint SHA-256: `0575cb64845e6b9a10db9bcb74d5ac32b326b8dc90352671d345e2ee3d0126a2`.

Frontend is the supplied 400-point Hamming / 160-hop / 80 triangular HTK-mel
power filterbank, constant center padding, 10log10 and sentence mean subtraction.
Numerical controls on cached enrollment evidence:

| Check | Measured |
|---|---:|
| First independently cached legacy embedding cosine | 0.999821 |
| Rebuilt legacy-three-source centroid cosine | 0.999898 |
| New four-source centroid cosine versus old | 0.997849 |
| Actual 3 s probe .1x scale, max absolute embedding delta | 3.71e-7 |
| Actual probe 5x scale, max delta | 0.0 |

Separate harmonic/noisy synthetic waveform scale tests pass absolute 1e-6.
Tensor matching is structure verification; these additional controls support
compatibility, not formal canonical frontend equivalence on every input.

New 192-dim registration is
`D:\projects\brain2v2\ShipV1\.runtime\models\ecapa_owner_gallery.npz` with adjacent
metadata JSON referencing its immutable artifact, checkpoint and source/mask hashes.
639 windows = Hindi monologue 79 + earlier sources 214/255/91 (3 s / 1.5 s hop).
Original galleries are unchanged. Existing enrollment masks include historical
energy filtering metadata; this is recorded, not reapplied as a new inference gate.

Selected voiced intervals >160 samples are RMS-normalized to .10 before pooling;
whole-wave normalization precedes features. Exact-zero handling is validity, not
quiet-speech rejection. This does NOT separate simultaneous sources or improve
within-interval SNR, undo clipping, guarantee microphone/distance immunity, or
prove that amplitude alone caused Resemblyzer's errors. Backend, registration,
channel, normalization and resolver rules changed together.

### 15.2 Current product rule and measured same-wearer results

The resolver explicitly assumes account user is wearer. Owner spatial labels
and long-other labels without short_utterance_review are locked; they do not
consume operational voice scores. Only uncertain or short-review other may be
resolved, with timestamp overlap blocked. Top >=.55 AND Front >=.45, >=2.5 s
cluster audio and >=.40 spatial support can resolve owner. Top <.40 may resolve
eligible turns other; otherwise the original label remains. Existing review
flags persist, and changes add experimental_ecapa_resolution.

All-cluster scoring for the requested backend comparison is a SEPARATE offline
diagnostic, never passed back to change locked decisions. No identity veto was
secretly applied to confidently spatial-owner turns.

| Candidate, 55 same-wearer speech turns | V3 spatial | Prior V3 + Resemblyzer | V4 pause-refined spatial | V4 + uncertain-only ECAPA |
|---|---|---|---|---|
| A | 44/3/8 | 52/2/1 | 44/3/8 | **53/1/1** |
| B | 45/3/7 | 51/2/2 | 45/3/7 | **53/1/1** |

Correct/wrong/uncertain: 53/55 = 96.4% on this inspected development set, not
general product accuracy. Both identify 27/28 account-owner turns with 0/27 false
account owners observed and zero wrong accepted labels. Review counts A 27/55,
B 25/55. REC_0015 turn 2 remains a policy-locked other despite wearer truth;
turn 10 remains overlap-blocked uncertain. No thresholds were tuned after replay.

Per-recording resolved A/B counts are identical: REC_0013 9/0/0, REC_0015 13/1/1,
REC_0019 9/0/0, REC_0020 5/0/0, REC_0003 17/0/0. REC_0004 remains unscored.
Mixed/noise cases are still separate and not silently forced into these counts.

The separate `attribution_v4.py` pause adapter suppresses only an internal-gap
flag when voiced_owner_fraction >=.85. Original V3 is untouched. Pure spatial
labels remain 58/4/10 on 72; review burden A 46->42, B 45->38. REC_0013 nine
speech turns are correct with zero review; REC_0015 mixed turn stays reviewed.

### 15.3 New similarities and limits of borrowed-pendant claims

| Session-cluster | Resemblyzer front | ECAPA front | ECAPA top |
|---|---:|---:|---:|
| REC_0013 wearer narration | 0.8999 | 0.8324 | 0.8231 |
| REC_0015 wearer-dominated spk_1 | 0.8411 | 0.5936 | 0.6655 |
| REC_0015 other spk_2 | 0.8289 | 0.3793 | 0.3184 |
| REC_0015 other spk_3 | 0.8025 | 0.2158 | 0.2459 |
| REC_0019 wearer spk_1 | 0.8026 | 0.4981 | 0.6760 |
| REC_0020 wearer spk_1 | 0.8168 | 0.7194 | 0.7186 |
| REC_0003 playback spk_1, session 1 | 0.6172 | 0.0345 | 0.0271 |
| REC_0003 playback spk_1, session 3 | 0.6389 | 0.0174 | 0.0290 |
| REC_0008 friend/wearer spk_1 | 0.8168 | 0.3166 | 0.3565 |
| REC_0008 likely account user beside, spk_2 | 0.7910 | 0.4057 | 0.4416 |

This is better separation on these pools. It does not justify the statement
"all account-owner clusters exceed .656": the account user BESIDE the pendant
is below .55 at .4416 Top. Ranking above the friend is not positive verification.

The resolver is not a borrowed-pendant identity detector because confident
friend-as-wearer labels remain owner by the no-override rule. Pure physical-wearer
scores are still A 14/1/2, B 13/1/3. Comparing resolver outputs against wearer
truth gives A 14/3/0, B 13/3/1 descriptively; some uncertain friend-wearer turns
are rejected as non-account, which is not improved physical attribution.

Under the explicitly CONDITIONAL two-known-human-voices account mapping, output
is A **3 correct / 14 wrong / 0 uncertain**, B **3 / 13 / 1**, with wrong accepted
account labels 2/4. These are not independently named biometric rates. They expose
the wearer=account precondition, not evidence of solving identity when it is false.

### 15.4 Exact files, scope and verification

Output root:
`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v4_ecapa_20261027\`

- `summary.json`: scoped metrics, registration controls and all protected hashes.
- `ALL_COMPARISONS.csv`: every turn/candidate, locked/eligible rule, raw spatial
  versus resolved label, flags/status and operational similarities.
- `CLUSTER_SIMILARITIES.csv`: all session-local clusters, Resemblyzer front/top
  versus ECAPA front/top, including duration-ineligible null scores.
- Each recording has `COMPARISON.md`, `A/B.resolved.json`,
  `all_cluster_diagnostics.json` (research-only) and `spatial/` review exports.
- Friend folder: `D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\review_v4_ecapa_20261027\`
  with separate `evaluation_005.json`. All old scores/truth remain unchanged.
- Code: `brain2/ecapa.py`, `ecapa_enrollment.py`, `attribution_v4.py`,
  `ecapa_voiceprint.py`, `ecapa_resolution.py`; runner `replay_join_v4_ecapa.py`.

**96/96 tests pass**, including strict loading, cached embedding agreement,
waveform scaling and locked-decision/pause/overlap rules. **523 protected files
unchanged**, paid cache **10->10**. No packages/models installed/downloaded,
no source/human edits, no model training, no default/MCP promotion. Top was fixed
by the proposal, not chosen by per-turn max; thresholds remain retrospective
development choices. Validate with independent speakers/sessions before deployment.

Current continuation should not repeat ECAPA loading or score the same data until
a favorable threshold appears. Use the product-scope, independent-confirmation and
controlled-ablation questions in section 11. Preserve separate physical-wearer and
registered-account targets in every future comparison.
