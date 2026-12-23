# Experiment 2026-10-22 — dual-mic diarization: which evidence actually decides owner vs other?

## Why this exists

The 2026-10-07 plan (`TRACKER.md`) had three witnesses and a kill criterion:

- **Witness 1** — Gemini diarized Hinglish STT (words + times + `spk_N`)
- **Witness 2** — a local diarizer / owner voiceprint (frame-level owner timing)
- **Join** — deterministic code first (per-word owner score from frame posteriors)
- **Arbiter** — the LLM, with the kill criterion *"the arbiter must beat the best
  single witness on owner accuracy, or the LLM step gets dropped"*

That plan was scored on **single-mic** recordings and the result was: per-label
majority **78 %**, cluster-anchor **67/61 %**, ECAPA **100 % on segments ≥5 s /
52 % under 5 s**, arbiter **53 % → killed**.

Since then the pendant became **two mics** (front = faces the world, top =
faces the wearer's mouth) and the device grew a **TDoA witness** that is now
measured at **95.6 % slice accuracy** (217/227 scored slices). This experiment
re-runs the whole comparison on the dual-mic captures, per channel, with the
TDoA witness added.

## Isolation rule (this folder is a separate track)

This folder **writes only inside itself** (`inputs/`, `results/`) plus files it
copies there. It reads the repo freely (tools, captures, .env) but it does
**not** edit `TRACKER.md`, `MANUAL.md`, the spec or the firmware. Findings are
written to `results/REPORT.md` here; merging into the main tracker is a
deliberate, separate step.

## The arms

| arm | evidence used | decision |
|---|---|---|
| `tdoa_only` | the device's 2 s slices (the shipped rule) | owner if the segment's owner-time fraction ≥ 0.5 |
| `voiceprint_only` | local resemblyzer embedding vs the enrolled owner gallery | per-segment cosine ≥ threshold |
| `local_cluster_only` | local diarizer: VAD → embeddings → 2 clusters → gallery anchor | cluster anchor (the old 67/61 % method) |
| `gemini_only_oracle` | Gemini `spk_N` labels | per-label majority vote (the 78 % incumbent, an upper bound) |
| `gemini_only_tdoa_anchored` | Gemini `spk_N` labels + the TDoA witness | the label with the most owner-time becomes owner (unsupervised) |
| `join_voiceprint_tdoa` | voiceprint + TDoA | voiceprint when confident, else TDoA |
| `join_all_code` | voiceprint + TDoA + Gemini(TDoA-anchored) | weighted vote, no LLM |
| `full_pipeline_arbiter` | everything + the transcript, via the LLM | the arbiter (a copy of `tools/arbiter.py` with the TDoA evidence injected) |

**Kill criterion (unchanged from 2026-10-07):** the arbiter must beat the best
single witness on owner accuracy, or the LLM step is dropped and the best
deterministic join ships.

## Inputs

| capture | what it is | truth |
|---|---|---|
| `REC_0001_2618` | 221 s, hand-marked by the user (784 marks) | the hand marks (frame level) |
| `REC_0008_2657` | 59 s street, wearer + friend, evening noise | **none yet** — the arms are computed but not scored; the user should label it |
| `REC_0013_36898` | 100 s protocol take (claps, quiet, wearer, road noise) | the protocol ranges |

Each capture is run through three **channel conditions** (mix / top / front) —
see `tools/channel_conditions.py`.

## Run

```powershell
cd D:\projects\brain2v2
.\.venv\Scripts\python.exe experiments\2026-10-22_dual_mic_diarization\run_experiment.py --prepare
.\.venv\Scripts\python.exe experiments\2026-10-22_dual_mic_diarization\run_experiment.py --run
.\.venv\Scripts\python.exe experiments\2026-10-22_dual_mic_diarization\run_experiment.py --report
```

`--run` spends Vertex credits (one Gemini call + one arbiter call per capture ×
condition). `--report` only reads the results.

## Environment notes (2026-10-22)

- The laptop reset removed the gcloud ADC file. It was rebuilt from the
  surviving gcloud user credential (`%APPDATA%\gcloud\credentials.db` →
  `application_default_credentials.json`), so the repo tools work unchanged.
  `gcloud auth application-default login` would also do it.
- `silero-vad` was missing from the venv (reinstalled).
- `speechbrain`/ECAPA is **not** installed, so the local arms use the
  resemblyzer gallery (`corpus/gallery.npz`).
