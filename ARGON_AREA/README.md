# ARGON_AREA — Advanced Input-Level Owner Detection Lab

> **Agent:** Gemini 4 Argon (`[ARGON]`)
> **Workspace Rule:** All experimental scripts, outputs, and reports live inside `D:\projects\brain2v2\ARGON_AREA\`. All parent files, captures, firmware, and tools are strictly read-only. Only root `TRACKER.md` is updated with `[ARGON]`-tagged entries.
> **Hardware Constraint:** Fixed pendant geometry (`front = (-15, 0, 0) mm`, `top = (0, +29, 0) mm`, baseline `32.6 mm`, tilt `27.3°`). No paid APIs, no dependency installations, no audio gating.

---

## 1. Objective & Hypotheses

Solve owner detection at the input/recording level so downstream stages receive reliable owner/other/overlap attribution. We test **untapped physical cues** inside the existing 48 kHz stereo recordings:

1. **H1 — High-Frequency Chin/Torso Diffraction Shadow (`6–20 kHz` vs `300–2000 Hz`):**
   Previous pipelines low-passed at `2 kHz` or `6 kHz`. Because the pendant hangs below the chin (`~30 cm`), the owner's high-frequency sibilants/harmonics (`6–16 kHz`) diffract around the chin/lips into the upward-facing Top Mic very differently than a line-of-sight source (laptop in front `REC_0003` or close friend on the right `REC_0006`).
2. **H2 — Adaptive Spatial Null-Steering / RTF Cancellation ($W_{\text{owner}}(\omega)$):**
   Instead of correlating to find a peak, fit the complex Relative Transfer Function (RTF) $W_{\text{owner}}(f) = \frac{S_{\text{top,front}}(f)}{S_{\text{top,top}}(f)}$ of the owner's near-field path. Projecting Top onto Front cancels the owner's voice (producing a deep null residual ratio) while failing to cancel out-of-cone sources (laptop, friend, street noise).
3. **H3 — Voiced Pitch-Harmonic Comb TDoA & ILD:**
   During background music (`REC_0015–0017`) or speech overlap (`mixtures`), inter-harmonic frequencies are dominated by the interferer. Sampling TDoA phase and level ratio strictly along the teeth of the harmonic comb ($k \cdot F_0$) isolates the voiced speaker from broadband/incoherent interference.
4. **H4 — Change-Point-Gated Causal Accumulation & Bidirectional State Decoding:**
   In `presence01`, naive 500 ms causal smoothing raised recall (`+9.3 pp`) but smeared speaker boundaries (`24.1% -> 43.1%` boundary false-owner). By gating temporal integration with an instantaneous spatial change-point detector (resetting or exponentially decaying the state when spatial features jump), we keep the recall gain without bleeding owner labels into adjacent speaker turns.
5. **H5 — Server/Phone Hybrid Fusion (Spatial Physics + Local Voiceprint Embeddings):**
   On a phone or server, combine the spatial physics stream with sliding-window Resemblyzer voiceprint similarity (`corpus/gallery.npz`) so that if a source physically enters the right-side blind spot (`REC_0006`), vocal identity vetoes the false owner tag.

---

## 2. Evaluation Datasets (Read-Only from `captures/`)

1. **Primary Benchmark (`N0` 8-Capture Set, `captures/field_20261021`):**
   - `REC_0001_2618` (221 s, mixed owner + friend, 2,044 hand-marked active frames)
   - `REC_0013_36898` (100 s, protocol take: owner in quiet & road noise vs road noise alone, 1,029 active frames)
   - `REC_0002_229250` (owner only, quiet, 157 frames)
   - `REC_0007_2651` (owner only, road noise, 169 frames)
   - `REC_0003_430990` (other only: laptop/YouTube at head height, 506 frames)
   - `REC_0004_2638` (other only: friend in front 0.4–0.6 m noisy, 514 frames)
   - `REC_0005_2642` (other only: friend at 10–15 cm noisy, 786 frames)
   - `REC_0006_2645` (other only: friend at 15–20 cm on wearer's RIGHT — the geometric blind spot, 295 frames)
   - **Protocol:** Strict Leave-One-Recording-Out (8 outer folds) with inner Leave-One-Recording-Out threshold calibration at `<=5%` empirical false-owner rate (identical to `presence01` for exact apples-to-apples comparison).
2. **Boundary Transition Stress Test:**
   - Frames within `±500 ms` (`±10` frames) of known speaker transitions (`60` owner, `58` negative frames).
3. **Source-Disjoint Synthetic Mixtures (`-5 dB`, `0 dB`, `+5 dB`):**
   - Owner (`REC_0002`, `REC_0007`) mixed with Laptop (`REC_0003`) and Close Right-Side Friend (`REC_0006`), holding out both sources from training and threshold calibration.
4. **Music + Street + Earlier Field Set (`REC_0015–0017`, `REC_0008`, and `2026-10-19 REC_0009`):**
   - Evaluate turn/slice owner recovery under background music and hand-labeled conversation turns.
