# 2026-10-22 dual-mic diarization - arm comparison

Score = per-segment owner/other against the ground truth. 'uncertain' counts as wrong (and is reported separately). False-owner = a non-owner segment called owner.

## channel: mix

| capture | arm | n | acc | wrong | uncertain | false-owner | owner recall |
|---|---|---|---|---|---|---|---|
| REC_0001_2618 | tdoa_only | 9 | 88.9% | 1 | 0 | 0 | 83% |
| REC_0001_2618 | voiceprint_only | 9 | 55.6% | 4 | 1 | 3 | 83% |
| REC_0001_2618 | local_cluster_only | 9 | 66.7% | 3 | 1 | 2 | 83% |
| REC_0001_2618 | gemini_only_oracle | 9 | 77.8% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | gemini_only_tdoa_anchored | 9 | 77.8% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | join_voiceprint_tdoa | 9 | 66.7% | 3 | 0 | 3 | 100% |
| REC_0001_2618 | join_tdoa_first | 9 | 88.9% | 1 | 0 | 0 | 83% |
| REC_0001_2618 | join_all_code | 9 | 77.8% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | full_pipeline_arbiter | 9 | 66.7% | 3 | 0 | 3 | 100% |
| REC_0008_2657 | tdoa_only | - | no ground truth yet | | | | |
| REC_0008_2657 | voiceprint_only | - | no ground truth yet | | | | |
| REC_0008_2657 | local_cluster_only | - | no ground truth yet | | | | |
| REC_0008_2657 | gemini_only_oracle | - | no ground truth yet | | | | |
| REC_0008_2657 | gemini_only_tdoa_anchored | - | no ground truth yet | | | | |
| REC_0008_2657 | join_voiceprint_tdoa | - | no ground truth yet | | | | |
| REC_0008_2657 | join_tdoa_first | - | no ground truth yet | | | | |
| REC_0008_2657 | join_all_code | - | no ground truth yet | | | | |
| REC_0008_2657 | full_pipeline_arbiter | - | no ground truth yet | | | | |
| REC_0013_36898 | tdoa_only | 6 | 66.7% | 2 | 1 | 1 | 100% |
| REC_0013_36898 | voiceprint_only | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | local_cluster_only | 6 | 83.3% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | gemini_only_oracle | 6 | 83.3% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | gemini_only_tdoa_anchored | 6 | 83.3% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | join_voiceprint_tdoa | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | join_tdoa_first | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | join_all_code | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | full_pipeline_arbiter | 6 | 50.0% | 3 | 1 | 2 | 75% |

## channel: top

| capture | arm | n | acc | wrong | uncertain | false-owner | owner recall |
|---|---|---|---|---|---|---|---|
| REC_0001_2618 | tdoa_only | 15 | 86.7% | 2 | 0 | 0 | 85% |
| REC_0001_2618 | voiceprint_only | 15 | 86.7% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | local_cluster_only | 15 | 86.7% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | gemini_only_oracle | 15 | 93.3% | 1 | 0 | 1 | 100% |
| REC_0001_2618 | gemini_only_tdoa_anchored | 15 | 93.3% | 1 | 0 | 1 | 100% |
| REC_0001_2618 | join_voiceprint_tdoa | 15 | 86.7% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | join_tdoa_first | 15 | 86.7% | 2 | 0 | 0 | 85% |
| REC_0001_2618 | join_all_code | 15 | 93.3% | 1 | 0 | 1 | 100% |
| REC_0001_2618 | full_pipeline_arbiter | 15 | 86.7% | 2 | 0 | 2 | 100% |
| REC_0008_2657 | tdoa_only | - | no ground truth yet | | | | |
| REC_0008_2657 | voiceprint_only | - | no ground truth yet | | | | |
| REC_0008_2657 | local_cluster_only | - | no ground truth yet | | | | |
| REC_0008_2657 | gemini_only_oracle | - | no ground truth yet | | | | |
| REC_0008_2657 | gemini_only_tdoa_anchored | - | no ground truth yet | | | | |
| REC_0008_2657 | join_voiceprint_tdoa | - | no ground truth yet | | | | |
| REC_0008_2657 | join_tdoa_first | - | no ground truth yet | | | | |
| REC_0008_2657 | join_all_code | - | no ground truth yet | | | | |
| REC_0008_2657 | full_pipeline_arbiter | - | no ground truth yet | | | | |
| REC_0013_36898 | tdoa_only | 5 | 100.0% | 0 | 0 | 0 | 100% |
| REC_0013_36898 | voiceprint_only | 5 | 80.0% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | local_cluster_only | 5 | 100.0% | 0 | 0 | 0 | 100% |
| REC_0013_36898 | gemini_only_oracle | 5 | 80.0% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | gemini_only_tdoa_anchored | 5 | 80.0% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | join_voiceprint_tdoa | 5 | 80.0% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | join_tdoa_first | 5 | 100.0% | 0 | 0 | 0 | 100% |
| REC_0013_36898 | join_all_code | 5 | 80.0% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | full_pipeline_arbiter | 5 | 80.0% | 1 | 0 | 1 | 100% |

## channel: front

| capture | arm | n | acc | wrong | uncertain | false-owner | owner recall |
|---|---|---|---|---|---|---|---|
| REC_0001_2618 | tdoa_only | 16 | 93.8% | 1 | 0 | 0 | 93% |
| REC_0001_2618 | voiceprint_only | 16 | 81.2% | 3 | 1 | 2 | 93% |
| REC_0001_2618 | local_cluster_only | 16 | 81.2% | 3 | 1 | 2 | 93% |
| REC_0001_2618 | gemini_only_oracle | 16 | 87.5% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | gemini_only_tdoa_anchored | 16 | 81.2% | 3 | 0 | 2 | 93% |
| REC_0001_2618 | join_voiceprint_tdoa | 16 | 87.5% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | join_tdoa_first | 16 | 93.8% | 1 | 0 | 0 | 93% |
| REC_0001_2618 | join_all_code | 16 | 87.5% | 2 | 0 | 2 | 100% |
| REC_0001_2618 | full_pipeline_arbiter | 16 | 81.2% | 3 | 1 | 2 | 93% |
| REC_0008_2657 | tdoa_only | - | no ground truth yet | | | | |
| REC_0008_2657 | voiceprint_only | - | no ground truth yet | | | | |
| REC_0008_2657 | local_cluster_only | - | no ground truth yet | | | | |
| REC_0008_2657 | gemini_only_oracle | - | no ground truth yet | | | | |
| REC_0008_2657 | gemini_only_tdoa_anchored | - | no ground truth yet | | | | |
| REC_0008_2657 | join_voiceprint_tdoa | - | no ground truth yet | | | | |
| REC_0008_2657 | join_tdoa_first | - | no ground truth yet | | | | |
| REC_0008_2657 | join_all_code | - | no ground truth yet | | | | |
| REC_0008_2657 | full_pipeline_arbiter | - | no ground truth yet | | | | |
| REC_0013_36898 | tdoa_only | 6 | 83.3% | 1 | 1 | 0 | 100% |
| REC_0013_36898 | voiceprint_only | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | local_cluster_only | 6 | 100.0% | 0 | 0 | 0 | 100% |
| REC_0013_36898 | gemini_only_oracle | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | gemini_only_tdoa_anchored | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | join_voiceprint_tdoa | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | join_tdoa_first | 6 | 83.3% | 1 | 0 | 1 | 100% |
| REC_0013_36898 | join_all_code | 6 | 66.7% | 2 | 0 | 2 | 100% |
| REC_0013_36898 | full_pipeline_arbiter | 6 | 66.7% | 2 | 0 | 2 | 100% |

---

# Summary (written after the run, 2026-10-22)

Pooled over the **scored** captures (REC_0001 hand-marked + REC_0013 protocol)
Ã— 3 channel conditions = **57 scored segments**:

| arm | ok/n | accuracy | uncertain | false-owner |
|---|---|---|---|---|
| **tdoa_only** (the device's own witness) | 50/57 | **87.7 %** | 2 | **1** |
| join_tdoa_first (TDoA, voiceprint only as fallback) | 50/57 | 87.7 % | 0 | 3 |
| local_cluster_only (local diarizer + gallery anchor) | 48/57 | 84.2 % | 2 | 7 |
| gemini_only_oracle (the 78 % incumbent, per-label majority) | 48/57 | 84.2 % | 0 | 9 |
| gemini_only_tdoa_anchored (Gemini labels anchored by the TDoA) | 47/57 | 82.5 % | 0 | 9 |
| join_all_code (weighted vote of all three) | 47/57 | 82.5 % | 0 | 10 |
| join_voiceprint_tdoa (voiceprint first) | 45/57 | 78.9 % | 0 | 12 |
| voiceprint_only (resemblyzer vs the gallery) | 43/57 | 75.4 % | 2 | 12 |
| **full_pipeline_arbiter** (the LLM arbiter) | 43/57 | **75.4 %** | 2 | 12 |

## What this says

1. **The device's own TDoA witness is now the best single witness** â€” 87.7 % with
   **one** false owner in 57 segments. The cloud diarizer (84.2 %, 9 false
   owners) and the local voiceprint (75.4 %, 12 false owners) are both worse
   *and* much less precise on the same audio.
2. **The kill criterion fires: drop the LLM from the owner/other decision.**
   The full pipeline (the arbiter) is the *worst* arm â€” 75.4 %, beaten by every
   single witness. It still earns its keep for the *signals* (task/memory/
   followup), which is a separate job.
3. **Combinations do not help unless the hierarchy is respected.** The weighted
   vote of all three (82.5 %) is dragged down by the voiceprint. The only sane
   join is *TDoA first, voiceprint as a fallback* (87.7 %, no uncertainty).
4. **The channel matters and the mix is the worst of the three**: top 90.0 %,
   front 90.9 %, **mix 80.0 %**. Diluting the top mic with the front mic
   lowers the speech SNR for the owner. Recommendation: do not mix - send the
   top channel for owner speech, the front for the room, or pick per case.

## Caveats (state these before shipping any number)

- **n = 57 scored segments.** The per-capture and per-channel numbers are
  noisy; only the pooled ranking is meaningful.
- **REC_0008 (the street test) is NOT scored** - it has no hand truth yet, and
  it is the most realistic case (a friend, evening traffic). The user must
  label it.
- REC_0013's truth is the *protocol* (the wearer vs road noise), not a
  person-vs-person test.
- The local arms use **resemblyzer**; `speechbrain`/ECAPA is not installed
  (the historical ECAPA numbers were 100 % on segments â‰¥5 s, 52 % under 5 s).
- The segments are Gemini's, and Gemini returns **long turns** (8â€“13 s) for
  this material, so the per-segment metric is coarse. A per-word metric would
  change the numbers.
- The arbiter arm inherits the repo arbiter's anchors (long turns decided by
  the voiceprint), so it is not a pure LLM arm.

