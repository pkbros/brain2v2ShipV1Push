# Top-mic owner detector - separability probe (N0)

Date: 2026-10-23. Status: **done, continue** (feeds Branch B).

## Question

The proposal: keep the front mic as the audio channel, and use the top mic
(the one pointing at the wearer's mouth) only as a binary "the wearer is
speaking" detector. Does the information exist in the signal?

## Method

50 ms frames (2400 samples, 48 kHz), both channels, on the 8 recordings that
have labels (5,500 active+labelled frames):

- `probe_separability.py` - per-frame features, within-recording AUC.
- `probe_transfer.py` - owner-only recordings vs other-only recordings, i.e.
  transfer across rooms and voices.

Features: top/front RMS and their difference, LF/MID/HF band ratios both
absolute and as a top-minus-front difference, spectral centroid, spectral
flatness, and an in-frame attack/sparsity proxy for direct-to-reverberant
ratio.

## Results

Within-session AUC (REC_0001 hand marks / REC_0013 protocol truth):

| feature | REC_0001 | REC_0013 |
|---|---|---|
| top-mic level alone | 0.507 | 0.736 |
| broadband ratio | 0.946 | 0.771 |
| **mid-band ratio (300-2000 Hz)** | **0.920** | **0.912** |
| low-band ratio (80-300 Hz) | 0.871 | 0.844 |
| high-band ratio (2-6 kHz) | 0.749 | 0.837 |
| spectral centroid | 0.109 | 0.217 |
| attack/sparsity (DRR guess) | 0.531 | 0.527 |

Transfer (owner-only vs other-only recordings): broadband ratio 0.890,
mid-band 0.861, low-band 0.838, centroid 0.367.

## Conclusions

1. **The cue exists.** The owner is separable from other speakers within a
   session at AUC ~0.92 using a level *ratio* between the two mics.
2. **It is not loudness.** The absolute top-mic level is useless (0.507), which
   also keeps the approach clear of the project's banned loudness gating.
3. **It is the cone, quantified.** The mid-band top/front ratio is the physical
   "the source sits in the top mic's lobe" cue.
4. **A fixed threshold cannot work.** The ratio drifts ~+-2 dB between
   sessions; REC_0007 (owner, quiet) and REC_0006 (friend at 15-20 cm) are
   0.23 dB apart. Session normalisation is mandatory for any model.
5. **Two hypotheses are dead**: the attack/sparsity "DRR" proxy (0.53) and the
   spectral centroid as a distance cue (it tracks voice identity and room).
6. **The ceiling is the cone, not the model.** Someone else at mouth height is
   in the cone. The endpoint is two-stage: cone occupancy, then voice identity
   on the flagged frames only.

## Decision

Continue to N1 (synthetic mixtures) in `BRANCH_NN_RESEARCH.md` section 5.
No recording time is needed for N1.

## Reproduce

```
.venv\Scripts\python.exe experiments\2026-10-23_top_mic_owner_detector\probe_separability.py
.venv\Scripts\python.exe experiments\2026-10-23_top_mic_owner_detector\probe_transfer.py
```

Both read only from `captures/field_20261021/` and write nothing.
