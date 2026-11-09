# Join V2 — implemented and replayed independently of V1

Date: 2026-10-27. Detector weights, raw audio, cached STT, original human truth and
old evaluations are unchanged. This is retrospective evaluation on the same
reviewed recordings, NOT an independent confirmation set or calibrated confidence.

## Results actually reproduced

72 scored single-speaker speech turns = 55 batch + 17 friend-wearer turns.
Five unknown-mount turns, one mixed turn and two noise turns remain separate.

| Metric | A V1 | A V2 | B V1 | B V2 |
|---|---:|---:|---:|---:|
| Correct / 72 | 45 | 57 | 47 | 57 |
| Wrong / 72 | 13 | 6 | 13 | 6 |
| Uncertain / 72 | 14 | 9 | 12 | 9 |
| Wearer identified / 39 | 14 | 28 | 18 | 30 |
| False wearer / 33 other turns | 1 | 2 | 2 | 2 |
| Scored turns needing review / 72 | 51 | 35 | 43 | 32 |
| Wrong speech turns marked accepted | 2 | 1 | 2 | 1 |

Both reach 57/72 = 79.2% exact turn labels on this set. The main gain in ARGON's
simulation is reproduced; its reported 29/39 wearer identifications per candidate
are NOT reproduced exactly: this implementation yields A 28/39 and B 30/39.
Do not tune to force the claimed count. Baseline B false-wearer calls on REC_0015
are 1, not 2, using the saved human interpretation; that one becomes uncertain.

### Per recording — correct / wrong / uncertain

| Recording | Speech turns | A V1 | A V2 | B V1 | B V2 |
|---|---:|---|---|---|---|
| REC_0013 | 9 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 |
| REC_0015 | 15 | 11 / 1 / 3 | 12 / 1 / 2 | 10 / 2 / 3 | 12 / 1 / 2 |
| REC_0019 | 9 | 1 / 7 / 1 | 4 / 1 / 4 | 1 / 6 / 2 | 5 / 1 / 3 |
| REC_0020 | 5 | 0 / 3 / 2 | 3 / 2 / 0 | 2 / 3 / 0 | 3 / 2 / 0 |
| REC_0003 | 17 | 17 / 0 / 0 | 16 / 0 / 1 | 16 / 0 / 1 | 16 / 0 / 1 |
| **Batch subtotal** | **55** | **38 / 11 / 6** | **44 / 4 / 7** | **38 / 11 / 6** | **45 / 4 / 6** |
| REC_0008, friend wearer | 17 | 7 / 2 / 8 | 13 / 2 / 2 | 9 / 2 / 6 | 12 / 2 / 3 |
| **Combined** | **72** | **45 / 13 / 14** | **57 / 6 / 9** | **47 / 13 / 12** | **57 / 6 / 9** |

REC_0004 was replayed/exported but is not scored: worn versus hanging is unknown.

## Where to review the separate results

Batch V2 output:

`D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v2_20261027\`

- [Full before/after report](.runtime/reviews/batch_six_20261027/evaluation_v2_20261027/SUMMARY.md)
- [Filterable per-turn comparison](.runtime/reviews/batch_six_20261027/evaluation_v2_20261027/V1_VS_V2.csv)
- [All metrics, special-case details and verification hashes](.runtime/reviews/batch_six_20261027/evaluation_v2_20261027/comparison_summary.json)
- Each recording subfolder has independent A/B transcript and detector JSON,
  frame CSV/tracks, numbered RESULTS.md and new blank review sheets. Old human
  labels were not copied into blank sheets or changed; evaluation uses the prior
  explicit interpreted truth with its original provenance.

Friend-wearer V2 output:

`D:\projects\brain2v2\ShipV1\.runtime\reviews\REC_0008_2657_20261027\review_v2_20261027\`

Its score is saved separately as `evaluation_003.json` in the original friend
review directory; `evaluation_002.json` and all prior outputs remain untouched.

## Special cases and residuals — do not hide these behind 79.2%

- **REC_0013 narration:** all 9 wearer turns stay correct. Speech-review burden
  drops A 8 -> 0 and B 2 -> 0. Its noise-labelled first turn is NOT fixed by the
  low-VAD noise guard: max interpolated VAD is about 0.546, above 0.25. The returned
  words remain, label stays other, but short-utterance review now flags it.
- **REC_0015 turn 10:** B's false wearer becomes uncertain because its timestamp
  overlaps the preceding turn; A stays uncertain. An overlap flag is not proof
  of simultaneous physical speech or which speaker owns the shared interval.
- **REC_0015 turn 14:** still other/accepted in both. The user-labelled wearer
  fragment "haan be" plus other speech remains unresolved; no invented word
  boundary or whole-turn binary truth was used to make the score look better.
- **REC_0019:** substantial recovery, not complete recovery. Turn 3 remains a
  false-other decision; several wearer turns remain uncertain. No anomaly-based
  exclusion was introduced.
- **REC_0020:** turn 2 recovers wearer on both; turns 4/5 are wearer on both.
  Turn 3 still returns other but is now reviewed. Turn 1 becomes **noise despite
  human wearer truth**, so this remains a wrong decision, flagged low_vad_noise.
  Low VAD is not proof of no speech; original words/audio are retained.
- **REC_0008:** previously wrong turn 4 recovers, but **turn 6 regresses from
  correct other to false wearer on both** (review flagged). Turn 9 remains false
  wearer and now becomes **accepted** on both. Unchanged wrong-count totals can
  conceal this change of errors; the per-turn CSV makes it explicit.
- **REC_0003:** no wearer-labelled transcript turns; A turn 4 changes from correct
  other to uncertain, a small abstention regression. Full audio-frame false-positive
  rates still cannot be inferred from transcript labels alone.
- **REC_0004:** remains quarantined. Its outputs are visible for comparison only.

These results confirm a substantial integration problem, not the claim that all
acoustic detectors/domain residuals were already solved. VAD, STT and the proposed
weights can each introduce errors; no new thresholds are described as calibrated.

## Implementation

`brain2/attribution.py` accepts a cached `speech.vad` artifact through
`run(..., speech_path=...)`; orchestrator and standalone CLI pass it explicitly.

- Interpolate 32 ms VAD center probabilities at 50 ms detector-frame centers.
- Use exact source-span/frame overlap durations, VAD weight
  `max(0, p - 0.15)^2` and ARGON's proposed boundary taper.
- Preserve `raw_owner_share`, weighted share/margin, fallback state and voiced
  diagnostics. Multiple disjoint intersections of one frame count once for frame
  disagreement/taper, with their exact overlap durations added.
- Fall back to raw duration weights if effective weights vanish, retaining
  explicit diagnostics; low-VAD noise labels are review-flagged, not discarded.
- Apply overlap guard within each transcript session (not across unrelated
  sessions), voiced-only minority disagreement and short-other review guard.
- Keep detector coverage separate from speech weights. Record source VAD ID/hash
  in new `attribution.join_v2` artifacts so changed probabilities invalidate joins.
- Preserve legacy duration-V1 behavior when speech_path/vad_probs is omitted.
  New default orchestration supplies speech_path; old cached evidence is unchanged.
- Config lives in `.env.example` under `SHIPV1_JOIN_*`. No tuning of these rules
  was performed after looking at the replay outcomes.

The low-VAD noise guard, taper and disagreement thresholds are proposed heuristics.
Frame-count voiced duration is an approximation in 50 ms steps; exact cropped
voiced-overlap duration is also exposed for audit.

## Execution / integrity

```powershell
cd D:\projects\brain2v2\ShipV1
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
..\.venv\Scripts\python.exe -B replay_join_v2.py
```

- **69/69 tests pass**, including 20 V2-specific tests. Synthetic padding,
  overlap, silence-edge and short-miss cases were added before implementation;
  they initially failed because VAD-aware joining was absent.
- Replaying twice returns the same outputs; raw shares match the corresponding
  V1 shares to 1e-12. Source words, IDs and intervals remain unchanged.
- **246 protected files unchanged**, including frozen detector/calibration code,
  model bundle, originals/copy, human annotations/evaluations, upstream cached
  artifacts and the existing MCP SQLite file. Hashes are in comparison_summary.json.
- Paid cache **10 -> 10**, all cached response hashes unchanged. The replay code
  does not invoke the transcriber, detector, model fitting or database indexing.
- **No automatic promotion:** the already-populated MCP projection remains V1.
  Future full orchestration uses the new join, but this offline test did not index
  or overwrite the user's prior results or corrections.
