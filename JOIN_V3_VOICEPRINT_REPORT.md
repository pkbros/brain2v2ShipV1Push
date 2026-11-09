# Join V3 + registered voiceprint — measured offline development experiment

Date: 2026-10-27. **No cloud calls, installs, downloads, retraining or MCP promotion.**
V1/V2 code/evaluations and human truth remain unchanged. These recordings guided
the proposal, so the results are retrospective development evidence, not an
independent verification benchmark. Protocol: [V3_VOICEPRINT_PROTOCOL.md](V3_VOICEPRINT_PROTOCOL.md).

## Outcome in short

1. Spatial V3 reproduces **58/72 correct, 4 wrong, 10 uncertain** on both A/B,
   and **zero wrong spatial speech labels marked accepted** on this set.
2. The clean-narration acceptance criterion **fails**: REC_0013 speech turns 7/9
   are now review-flagged by the multi-utterance guard. Do not claim all gates pass.
3. Primary-front registered-voice fusion improves the 55 same-wearer turns to
   **A 52/55 (94.5%)**, **B 51/55 (92.7%)**, with two wrong turns each.
4. **Borrowed-pendant identity is NOT solved.** Both pooled speakers exceed 0.78;
   the actual friend/wearer scores higher than the account user beside him. The
   proposed fused account hypothesis calls every one of the 17 turns owner.
5. Therefore the optional layer is a useful research signal, not a verified
   biometric identity system. It is not connected to production orchestration/MCP.

## 1. Spatial V1 -> V2 -> V3 (same 72 physical-wearer speech turns)

| Metric | A V1 | A V2 | A V3 | B V1 | B V2 | B V3 |
|---|---:|---:|---:|---:|---:|---:|
| Correct / 72 | 45 | 57 | 58 | 47 | 57 | 58 |
| Wrong / 72 | 13 | 6 | 4 | 13 | 6 | 4 |
| Uncertain / 72 | 14 | 9 | 10 | 12 | 9 | 10 |
| Wearer identified / 39 | 14 | 28 | 28 | 18 | 30 | 30 |
| False wearer / 33 other turns | 1 | 2 | 1 | 2 | 2 | 1 |
| Wrong turns marked accepted | 2 | 1 | 0 | 2 | 1 | 0 |
| Speech turns needing review | 51 | 35 | 46 | 43 | 32 | 45 |

The claimed correct/wrong/false-accepted improvements reproduce. The proposed
review-load counts (A 38, B 35) do not: measured A 46, B 45. In particular, the
generic internal-gap guard also catches legitimate pauses in correct narration.
This is a safety/review-burden tradeoff, not calibrated uncertainty.

### Predeclared gates

Both candidates pass: >=58 correct; <=4 wrong; <=1 false wearer; zero wrong
accepted speech turns; no loss of wearer detections; REC_0015 mixed turn reviewed.
**Both fail:** REC_0013 nine speech turns correct with zero review. All nine stay
correct, but two are reviewed. These failures are recorded in `summary.json`.

## 2. Four-column ablation on the 55 same-wearer/account-owner speech turns

Here the reported account owner is the wearer, so the two target labels coincide.
REC_0004 is excluded; noise and the mixed turn are handled separately.
Values are **correct / wrong / uncertain**; uncertainties are not counted correct.

| Candidate | V1 spatial | V2 spatial | V3 spatial | V3 + registered voice (primary front) |
|---|---|---|---|---|
| A | 38 / 11 / 6 | 44 / 4 / 7 | 44 / 3 / 8 | **52 / 2 / 1** |
| B | 38 / 11 / 6 | 45 / 4 / 6 | 45 / 3 / 7 | **51 / 2 / 2** |

| Recording | A V3 spatial | A fused account | B V3 spatial | B fused account |
|---|---|---|---|---|
| REC_0013 (9 speech) | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 |
| REC_0015 (15 single-speaker speech) | 12 / 1 / 2 | 13 / 1 / 1 | 12 / 1 / 2 | 12 / 1 / 2 |
| REC_0019 (9 speech) | 4 / 1 / 4 | 8 / 1 / 0 | 5 / 1 / 3 | 8 / 1 / 0 |
| REC_0020 (5 speech) | 3 / 1 / 1 | 5 / 0 / 0 | 3 / 1 / 1 | 5 / 0 / 0 |
| REC_0003 (17 playback speech) | 16 / 0 / 1 | 17 / 0 / 0 | 16 / 0 / 1 | 17 / 0 / 0 |

- Both fused candidates identify **26/28 account-owner turns**, with **0/27 false
  account-owner labels** on this specific same-wearer set.
- Both have **35/55** scored turns requiring review (V3 spatial: 31/55 each).
  Voice-induced changes retain review flags; no existing flags were removed.
- Both have zero wrong accepted labels on these 55 turns. This is not a claim
  about new people, borrowed pendants, liveness or universal false-positive risk.
- Remaining fused wrong turns: REC_0015 turn 2 stays other (not eligible for the
  specified short-other rescue); REC_0019 turn 3 stays other because the merged-
  utterance flag blocks propagation. No relaxation was made to improve the score.

### Channel and voice-only controls

Front was declared primary BEFORE results; top is separate, never selected by max.
Top-channel fusion gives **46 / 3 / 6** for both A/B on the same 55 turns. The
channel/threshold effect is substantial: do not advertise the front result without it.

An additional label-only cluster-voice control (same front scores and thresholds,
no spatial labels) gives **42 correct / 9 wrong / 4 uncertain**, including **9/27
false account-owner labels**. Its outputs were all review-marked for this control;
false-accepted counts are not compared as a calibrated policy. This control is
exploratory, not independently predeclared. See `VOICE_ONLY_CONTROL.json`.

Pooling helps short-turn coverage, but does not itself make clusters pure or
registered-voice similarity specific enough to distinguish the people here.

## 3. Friend-wearer REC_0008 — separate physical and biometric targets

Physical wearer is the friend; the account user walks beside him. The existing
human labels identify wearer/other, not independently named biometric identities
for every turn. Account metrics below are **conditional** on all six non-wearer
turns being the account user and all eleven wearer turns being the friend.

| Physical-wearer score (17 turns) | V1 | V2 | V3 |
|---|---|---|---|
| A | 7 / 2 / 8 | 13 / 2 / 2 | **14 / 1 / 2** |
| B | 9 / 2 / 6 | 12 / 2 / 3 | **13 / 1 / 3** |

V3 corrects turn 6 to other; turn 9 remains a false wearer but is now reviewed.
The physical score must NOT be compared directly with fused account predictions.

| Pooled voice cluster | Likely role from reviewed setup (not a model input) | Front cosine | Top cosine | Selected voiced seconds |
|---|---|---:|---:|---:|
| spk_1 | friend / physical wearer | **0.8168** | 0.7554 | 29.962 |
| spk_2 | account user beside pendant, under two-speaker assumption | **0.7910** | 0.6958 | 3.232 |

Both front scores exceed the proposed match cutoff 0.78. Friend ranks above user.
No relative-highest-score rule can fix this example using these scores alone.

- Primary-front proposed fusion returns **account owner for all 17 turns**, both
  candidates. Under the conditional identity mapping, that is **6 correct / 11
  wrong / 0 uncertain**. Conditional wrong-accepted counts: A 2, B 3.
- Top diagnostic does not solve it either: A 1 / 14 / 2, B 1 / 13 / 3 under the
  same conditional mapping. These are not independently verified biometric rates.
- No `cross_wearer_detected=true` is invented. Raw disagreement is reported;
  `account_identity_verified` remains false. Both people matching a threshold
  demonstrates ambiguity, not a proven borrowed-pendant detector.

This is the main reason NOT to promote the registered-voice layer as identity
authority, despite its strong same-wearer development result.

## 4. Actual model/backend and pooling conditions

- Existing Resemblyzer package and local `pretrained.pt` loaded on CPU. No network
  loader, installs or downloads. Checkpoint SHA-256:
  `39373b86598fa3da9fcddee6142382efe09777e8d37dc9c0561f41f0070f134e`.
- Registered gallery `D:\projects\brain2v2\corpus\gallery.npz`, SHA-256
  `97d54b6bac97a6ecc0fc89e2854cdd5d6112dbfee88e13e4bc4c30a66e2ac3e8`:
  256 dimensions, 623 windows, three owner-reported enrollment WAV sources.
- Source filenames: REC_0001_2749.wav, REC_0002_3173.wav, REC_0003_469205.wav.
  ENROLL_hindi_3398.wav exists but was not silently added to that registration.
  No new enrollment or model training was performed.
- The 192-dimensional ECAPA gallery and ECAPA/WeSpeaker checkpoint directories
  exist, but speechbrain, pyannote.audio, wespeaker and torchaudio are absent.
  Checkpoint cache presence is not a runnable backend. No stronger-model numbers
  or claimed 3x EER improvement are reported.
- Select original-time 32 ms VAD windows >=0.40, then separately extract front/top
  anti-aliased 16 kHz samples. No energy gate, hidden trimming or extra waveform
  normalization. Enrollment-source/evaluation hash overlap is refused.
- Turns require >=2.0 s selected audio for an embedding; clusters >=2.5 s.
  Fusion requires >=3.0 s. These are duration eligibility rules, not calibrated
  reliability. No forced identity decision from padded sub-second embeddings.
- Pool only within each session and speaker_raw. Overlapping selected intervals
  are unioned, not duplicated; spk_1 in another session is never the same pool.
- Gemini clusters are not stable identities. On REC_0015, front similarities are
  spk_1 0.8411, spk_2 0.8289, spk_3 0.8025—all exceed 0.78, including non-owner
  voices. Spatial anchoring prevents some bad rescues in the same-wearer set;
  it does not prove independence between the two signals.
- REC_0019 wearer cluster is front 0.8026 / top 0.7790 (8.894 s); REC_0020 is
  0.8168 / 0.7701 (9.166 s). Top falls just below 0.78, explaining channel-dependent
  rescue. Do not silently choose a different threshold/channel after evaluation.

## 5. V3 rules and special cases

V3 is an additive adapter in `brain2/attribution_v3.py`. Original attribution.py
and replay_join_v2.py are unchanged, so their code hashes/behavior stay reproducible.
It applies the supplied handover suppression, low-VAD abstention, symmetric short/
abutting-owner review, and internal low-VAD gap guard (<0.25 for >=7 contiguous
50 ms frames between >=0.50 voiced islands). A gap flag is not proof of two people.

- REC_0008 turn 6 de-bleeds back to other; turn 9 stays owner but review is restored.
- REC_0020 turn 1 becomes uncertain, not noise; original clear/faint words retained.
- REC_0015 turn 10 remains uncertain with timestamp-overlap flag; no voice rescue.
- REC_0015 mixed turn 14 is now review flagged. Its exact "haan be" boundary is
  still unknown. No word-based ownership rule or invented split was applied.
- REC_0013 noise-as-words turn remains unresolved other/review, not a repaired
  transcription. Narration turns 7/9 are additional multi-utterance reviews,
  failing the zero-review narration gate.
- REC_0004 is still quarantined from scoring; hanging versus worn is unresolved.

### REC_0015: inspect 47.50–52.50 s by ear

[100-row original-time frame diagnostic](.runtime/reviews/batch_six_20261027/evaluation_v3_voiceprint_20261027/REC_0015_47p50_52p50_diagnostic.csv)
contains VAD, A/B margins, level difference and coherence. No cropped WAV was copied.
Listen to the original REC_0015_2710.wav at these times before assigning "haan be".

| Original seconds | Mean VAD | Mean A margin | Mean B margin |
|---|---:|---:|---:|
| 47.50–48.00 | 0.521 | -0.476 | -0.385 |
| 48.00–48.50 | 0.975 | 0.250 | 0.273 |
| 48.50–49.00 | 0.566 | -0.868 | -0.789 |
| 49.00–49.50 | 0.996 | -1.433 | -1.219 |
| 49.50–50.00 | 0.946 | -1.232 | -1.094 |
| 50.00–50.50 | 0.962 | -1.295 | -1.072 |
| 50.50–51.00 | 0.608 | -1.257 | -1.178 |
| 51.00–51.50 | 0.042 | -1.479 | -1.281 |
| 51.50–52.00 | 0.472 | -1.321 | -1.118 |
| 52.00–52.50 | 0.953 | -1.253 | -1.044 |

The positive burst before the STT turn suggests a timing hypothesis. It is NOT
ground-truth evidence of which exact words occurred there.

## 6. Inspectable fields / fusion safeguards

- `owner_label` and `spatial_wearer_label`: unmodified pure V3 spatial label.
- `voiceprint_evidence.channels.front/top`: per-turn voiced_s, similarity or null,
  and duration_eligible. Null/false on short turns is intentional.
- `cluster_voice_evidence.channels.front/top`: pooled voice scores/durations;
  `cluster_spatial_share` is candidate-specific weighted spatial support.
- `voiceprint_label`, `fused_owner_label`, `fused_decided_by`, `fused_flags` and
  `fused_status`: separately inspectable experimental account hypothesis.
- `fusion_by_channel`: both channel results; front is declared primary, no max.
- No prior review flags removed. Identity uncertainty/conflict and voice-induced
  label changes trigger review. All outputs explicitly remain experimental;
  no claim that registered identity has been verified.

The proposed fusion initializes from a spatial prior, which implicitly assumes
wearer=account. That assumption can be wrong. Its failure on the borrowed-pendant
clip is shown, not hidden by reusing physical-wearer ground truth as identity truth.
In summary.json the reused generic scorer's fields such as wearer_total are
target-relative: under `_account` metric keys they count account-owner truth, not
physical-wearer truth. Read the metric scope/key before aggregating.

## 7. Files, commands and verification

Root output:
`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v3_voiceprint_20261027\`

- [Machine-readable results and acceptance gates](.runtime/reviews/batch_six_20261027/evaluation_v3_voiceprint_20261027/summary.json)
- [All 80 turns / both candidates / four-column comparison](.runtime/reviews/batch_six_20261027/evaluation_v3_voiceprint_20261027/ALL_COMPARISONS.csv)
- [Front/top session-cluster scores](.runtime/reviews/batch_six_20261027/evaluation_v3_voiceprint_20261027/CLUSTER_SCORES.csv)
- Per recording: `COMPARISON.md`, `comparison.json`, `A.fusion.json`, `B.fusion.json`,
  `voiceprint_evidence.json`, and `spatial/` with ordinary A/B review exports.
- Friend output: `.runtime/reviews/REC_0008_2657_20261027/review_v3_voiceprint_20261027/`
  and separate `evaluation_004.json`; prior evaluation_002/003 unchanged.

```powershell
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
..\.venv\Scripts\python.exe -B replay_join_v3_voiceprint.py
```

Standalone CLI stages: `main.py join-v3`, `main.py voiceprint`,
`main.py fuse-voiceprint` (paths/actions only; configuration in .env.example).

**83/83 tests pass**. Model execution is local and completed-stage replay is
idempotent; the second full replay reused cached embeddings and identical outputs.
**363 protected files unchanged**, paid responses **10 -> 10**. Protected hashes
include V1/V2 evaluations, original models/attribution, audio, human truth, existing
gallery/enrollment files and the MCP database. No V3/fusion results were indexed.

The market-competitor mechanisms and EER comparisons quoted in the proposal were
not independently verified; this work establishes no superiority over any product.
No package/model-license production clearance or replay/liveness defense was tested.

## 8. Recommended next decision

Keep V3 and registered-voice fusion as separate research candidates. Do not
promote the account-identity layer on the strength of 52/55 alone. Before tuning
these same examples further, obtain blind named-speaker labels/new sessions,
audit enrollment/cluster purity and run a controlled backend/enrollment comparison
if new dependencies are explicitly approved. Report the failed narration gate,
borrowed-pendant confusion, uncertainty and review burden alongside any gains.
