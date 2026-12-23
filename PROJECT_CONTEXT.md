# Brain2 v2 — Complete Project Context (Planning to Final Milestones)

> **Purpose of this document:** A single, self-contained, sharable context dossier covering the entire `D:\projects\brain2v2` repository—from initial product planning and failed hypotheses to hardware PCBs, firmware, acoustic physics discoveries, multi-subject campus benchmarks, and the final `ShipV2` production pipeline. Any AI or engineer reading this file gets the complete architectural, empirical, and operational state of the project.
>
> **Last synthesized:** 2026-12-08 (from root `TRACKER.md`, `brain2v2.md`, `MANUAL.md`, `Design/`, `pcb_v2/`, `firmware/`, `experiments/`, `SOL_AREA/`, `ARGON_AREA/`, `ShipV1/`, `ShipV2/`, `phone_app/`, and `tools/`).

---

## 1. Executive Summary

**Brain2 v2** is an always-worn **dual-microphone chest pendant** and **local-first personal memory system** that:
1. Continuously captures **48 kHz stereo audio** without loudness gating.
2. Determines **who spoke (`owner` vs. `other`)** using **two orthogonal physical witnesses**:
   - **3D Acoustic Spatial Physics (`ARGON`):** Time Difference of Arrival (TDoA), Inter-channel Level Difference (ILD), chest-bounce comb structure, chin diffraction tilt, and bilateral edge-stopping filtering across a `32.6 mm` L-shaped dual-INMP441 baseline.
   - **Biometric Voiceprint (`ECAPA-TDNN`):** Pure-PyTorch 192-dim volume-invariant speaker embeddings evaluated per diarized session cluster (`0.70 * ECAPA_top_sim + 0.30 * cluster_spatial_share`).
3. Transcribes Hinglish/English/Hindi speech via **Gemini 3.8-flash** (Vertex AI `global`), extracts **tasks, memories, follow-ups, and review items** with strict provenance and trust gating (`signals.py`), stores them in **SQLite + FTS5**, and exposes everything via **MCP (`main.py mcp`)**, a **local HTTP API (`main.py serve`)**, and a **minimalist Android Relay App (`ShipV1/android_app/`)**.

### Final Milestone Numbers (`ShipV2`, verified 2026-12-07)
Evaluated on **573 human-verified clean lines** across **34 real-world noisy campus recordings** and **23 active wearers** (25 enrolled participants):
- **Decided Accuracy:** **89.2%–90.0%** (within ~1% of Gemini's `91.4%` theoretical diarization cluster-purity ceiling).
- **Overall Accuracy (all 573 lines):** **86.7%–88.0%** (vs. `59.2%` for 1-mic per-line voiceprint and `68.1%` for 1-mic cluster voiceprint — a **+18.6% to +27.5%** upgrade over 1-mic competitors).
- **Coverage:** **96.3%–98.6%** (only `8` abstained lines out of `573`, a **93.7% reduction** in unresolved turns vs. `ShipV1`).
- **Primary Wearer Identification:** **100%** across all 34 campus recordings.
- **Head-to-Head (`ShipV2` vs. `ShipV1` across 19 labeled subjects):** **17 Wins, 2 Ties, 0 Losses**, while cutting LLM signal-extraction calls and DB duplicate rows by **50%**.

---

## 2. Chronological Evolution: From Planning to Final Milestones

### Phase 0 — The Collar-Rest Body-Vibration Plan & Its Empirical Death (Sep 2026)
- **Original Spec (`docs/archive/brain2v2_v2_collarrest_2026-09-26.md`):** Planned a hidden collar-rest band using body-vibration sensing (MPU6050/MPU6500 accelerometer or piezo contact disc) so "speaker attribution becomes a sensor reading, not an ML guess."
- **Bench Verdict (4 independent kills):**
  1. **MPU6500 at collarbone/mastoid (`firmware/mpu_only/`):** Speech fuzz was ~1.5–2.5× floor while walking/handling hit 5–15×; too deaf at product spots.
  2. **Piezo contact disc (`firmware/piezo_test/`):** Speech added 1.0–1.35× broadband and 0.6–1.1× voice-band; motion/rub dominated (3.9–5.9×). Hard preload clipped the ADC and worsened coupling.
  3. **Jaw-band + Mic correlation (`firmware/dual_tag/`):** Pearson $r = +0.07$ to $+0.09$ during speech; walking/chewing exceeded speech. Mastoid clip permanently retired.
  4. **Single chest air-mic loudness (`firmware/mic_level/`):** Partner measured **1.4 dB louder** than owner; shirt rub **+3.1 dB** over owner. Later confirmed on field audio (owner vs. other peak-RMS medians identical: `0.204` vs. `0.214`) and full-blast fan tests. **Loudness/energy gating was permanently banned.**

### Phase 1 — Pendant Recorder, Reliability Engineering & Cloud Pipeline (Oct 1–18, 2026)
- **Firmware Progression:**
  - `firmware/pendant_rec/`: 16 kHz mono WAV to SPI microSD (pins `12/13/11/10`), 100 Hz Butterworth high-pass, 3 s PSRAM prebuffer, Wi-Fi POST offload. Solved SD power-rail mystery (`5V` side pin is input-only; `OUT` pad provides `4.7 V`).
  - `firmware/meetup_rec/`: Added BLE wall-time sync (`phone_app/`), button gestures (double-press pause, 1 s hold force-record), RGB LED state machine (GPIO `14/15/9`), NVS time persistence. **Field forensics (Oct 7):** On-device VAD-gating fragmented a 1-hr meetup into 2 min of staccato clips -> **on-device VAD gating killed**.
  - `firmware/stress_rec/` (v1 & v2): Continuous raw recording, 10 s in-place `r+` header checkpointing, 60 s `reopenRec` FAT commits, Core-0 concurrent sliced Wi-Fi uploader (`8 KB` yields + SD mutex), boot repair, WDT starvation fix (`getNextFileName()`). **Milestone (Oct 8):** **4.5-hour continuous battery stress test passed** (`506 MB / 264 min` on 800 mAh).
- **Server Pipeline (`tools/`):**
  - `silero_slice.py`: Recall-first two-tier Silero VAD (0.5 enter / 0.2 exit hysteresis, 1000 ms merge, `energy_floor = 0.0` by policy) cut non-speech upload cost by ~94% on quiet hours without dropping speech.
  - `gemini_ingest.py` + `arbiter.py`: Switched from Sarvam/AI Studio to **Vertex AI (`global` endpoint, `gemini-3.8-flash`)** after ear-review beat `2.5-flash` on Hinglish. Injected exact recording wall-clock + **sleep-day rule** into every prompt. Implemented `propose/dispose` signals (`task`, `memory`, `followup`, `review`) with code-enforced trust gating.
  - **Baseline Reality Check:** On hand-labeled field audio, Gemini per-label majority capped at **78%**, Resemblyzer per-seg at **64%**, ECAPA at **61%**, and LLM text arbiter at **53%–69%** (killed by test criterion).

### Phase 2 — Dual-Mic 48 kHz TDoA Physics & `dual_mic_rec_v4` (Oct 19–22, 2026)
- **Physical Geometry (`mic_position.md`):** Caliper measurements on the 3D-printed pendant established:
  - `front mic`: `(-15, 0, 0) mm` (facing world, 5 mm recessed)
  - `top mic`: `(0, +29, 0) mm` (facing mouth, 5 mm recessed)
  - `baseline`: **32.6 mm**, tilted **27.3°** toward the wearer's right, max direct-path delay **95.2 µs**, pendant-to-mouth **~28–34 cm**.
- **v3 → v4 Fixes (`firmware/dual_mic_rec_v4/`):**
  - v3 (`±83 µs` search, 300–3500 Hz, blocking SD writes) clipped 71% of owner frames and lost 46% of audio in early v4.
  - v4 fixed throughput with a **1 MB PSRAM ring (5.3 s)** + **Core-0 async SD writer** + **float32 DSP** + **20 MHz SPI**, widened search to `±250 µs` (`k ∈ [-12, +12]`), band-limited `300–2000 Hz`, capped turns at **2 s (40 active frames)** for continuous street noise, and added **per-frame incidence gating (`diff_db >= +0.8 dB`) + coherence gate (`conf >= 0.84`)**.
  - **Measured Result:** **95.6% slice accuracy (217/227 slices)** on the 2026-10-21 campaign. Discovered that the `+55–70 µs` owner excess is a real **acoustic chest reflection** (`click_calib.py`), and that the `27.3°` lateral tilt creates a **right-side blind spot** (same-height friend `0.3 m` right reads `+92 µs` vs. owner `+85 µs`).
- **Arm Comparison (`experiments/2026-10-22_dual_mic_diarization/`):** TDoA witness (`87.7%`) beat Gemini (`84.2%`), local clustering (`84.2%`), Resemblyzer (`75.4%`), and LLM arbiter (`75.4%`). LLM arbiter was permanently removed from speaker attribution (kept only for signal extraction).

### Phase 3 — Isolated Research Tracks: `SOL_AREA` & `ARGON_AREA` (Oct 26, 2026)
- **`SOL_AREA` (Target-Speaker Extraction):** Evaluated frozen `TSE-Pos-Neg-Enroll` (1.88M params, CC-BY-NC-ND-4.0). Demonstrated reference conditioning on synthetic mixtures (+3.59 dB owner / +7.32 dB friend SI-SDR), but retention-threshold owner tagging **failed** (`45.65%` recall on test) and required both positive and negative references. Not promoted.
- **`ARGON_AREA` (Full-Bandwidth Spatial Physics — Breakthrough):** Across `exp01`–`exp06` (5,500 labeled frames + 8 capture holdouts + synthetic mixtures):
  1. **Chest-Bounce Destructive Comb Notch (800–1200 Hz):** Constructive at `500–800 Hz` (`0.892` AUC) and `1200–3000 Hz` (`0.876` AUC), destructive notch at `800–1200 Hz` (`0.724` AUC) from `~17 cm` sternum/chin bounce. Solved via `ArgonTemplates12` (`sqrt(Fisher)` weights + Peak-Minus-Notch contrast).
  2. **High-Frequency Chin Diffraction Shadow (9–14 kHz):** Low/mid frequencies wrap around the chin (`+1.6 dB` top-dominant) while `9–14 kHz` sibilants are shadowed (`0.890` LF/Mid-vs-VHF tilt AUC against head-height laptop).
  3. **Voiced Harmonic Comb (`250–2500 Hz`):** Sampling top 20% harmonic teeth reaches `0.903` pooled AUC (`0.955` vs. laptop).
  4. **Edge-Stopping Bilateral Filter:** Replaced boxcar averaging (which smeared boundaries to `43.1%` FPR) with a bilateral filter anchored on local medians with sign-flip penalties:
     - **Candidate A (`argon_t8_edge_bilateral_0ms`):** `0 ms` lookahead, **92.7% recall / 4.5% FPR** (Passes Real Screen).
     - **Candidate B (`argon_anchored_lookahead150ms`):** `150 ms` (3-frame) lookahead, **93.9% recall / 3.8% FPR**, **0/652 absent-owner FPs** on `-5/0/+5 dB` synthetic mixtures (Passes both Real & Mixture Screens).

### Phase 4 — `ShipV1`: End-to-End Product Stack (Oct 27 – Nov 16, 2026)
- **Join Evolution (`ARGON` + `ECAPA-TDNN`):**
  - **Join V1:** Naive duration averaging failed (`62.5%–65.3%`) because Silero `+300 ms` padding diluted short turns.
  - **Join V2:** Speech-probability weighting `(vad - 0.15)^2 * taper` jumped to **79.2%** (`57/72`).
  - **Join V3:** Handover de-bleed + symmetric short-turn triage reached **80.6%** (`0` wrong `accepted` turns). Exposed **Resemblyzer channel confound** (`33.3%` false-owner rate; gave friend wearing pendant `0.8168` > owner `0.7910`).
  - **Join V4 (`ECAPA-TDNN`):** Reconstructed SpeechBrain's 192-dim `ECAPA-TDNN` in pure PyTorch (`231/231` tensors from `D:\HuggingFace_models`) with per-interval RMS normalization (`0.10` RMS). Created a **`+0.31` cosine margin** between lowest worn owner (`+0.6655`) and highest non-owner (`+0.3565`). Uncertain-only resolution hit **`53/55 = 96.4%`** (`0` false owners).
  - **Phase 5 Autonomous Zero-Nag Triage (`brain2/triage.py`):** Composite tiebreak (`0.50*turn + 0.30*cluster + 0.20*ecapa`) resolved all pending review turns to **`54/55 = 98.2%`** with `0` manual review nag.
- **Full Product Stack Built & Verified:**
  - **Firmware (`ShipV1/firmware/pendant_v1/pendant_v1.ino`):** Dumb, lossless 48 kHz stereo **60 s gapless Wi-Fi chunker** (`11,520,044 B` WAVs, `0 B dropped` verified), 20 MHz SD SPI, `TCP_NODELAY`, `GET /hello` wall-clock sync, physical pause button + `<50 ms` mid-upload remote commands.
  - **Android Companion App (`ShipV1/android_app/`):** Zero-dependency pure Java/Android SDK 34 app (`~51 KB` APK). Runs local `POST /upload` + `GET /hello` HTTP server on `:8080`, queues chunks in `pending_chunks/`, syncs to PC server (`https://brain2.mind2.xyz` via Cloudflare tunnel -> `127.0.0.1:8765`), includes **Normal Mode | Research Mode** tabs, phone-mic enrollment, and Review Queue clip playback + 1-tap corrections.
  - **Server, Memory Engine & MCP (`ShipV1/brain2/`):** SQLite + FTS5 (`store.py`, `memory_store.py`), holistic session signal extraction (`signals.py`), HTTP API (`server_api.py`), and stdio MCP server (`mcp_server.py`) verified with live natural-language Hinglish/English recall.
  - **GCP Migration (Nov 1–10):** Moved Vertex AI billing to `brain2-vertex-2026` (`global`, `gemini-3.8-flash`).

### Phase 5 — Custom KiCad PCBs, 25-Subject Campus Eval & `ShipV2` (Nov 20 – Dec 7, 2026)
- **Custom Single-Board PCBs (`Design/PCB/` & `pcb_v2/`):**
  - `Design/PCB/brain2_pendant.kicad_pcb`: **40 × 50 mm, 2-layer**, 53 footprints, 38 nets, **fully routed, DRC 0 violations / 0 unconnected**. Uses **bare bottom-port INMP441s** on `B.Cu` behind **1.2 mm NPTH acoustic holes** at `X=20, Y=3` and `Y=47` (**`DX=0, DY=44 mm`** — permanently fixes the right-side blind spot!). Includes ESP32-S3-WROOM-1-N8R2, CH343P USB-C auto-reset, TP4056 + DW01A + FS8205A + MT3608 + AP2112K-3.3, side-facing microSD, `JP1` power switch header, `J4` pause button header. Full JLCPCB fab outputs + `BRAIN2_PENDANT_DESIGN.md` dossier.
  - `pcb_v2/brain2_v2.kicad_pcb`: **4-layer KiCad PCB** (`F.Cu`, `In1.Cu` GND, `In2.Cu` PWR, `B.Cu`) with Gerbers (`brain2_v2_gerbers.zip`), `bom.csv`, `cpl.csv`, and Gate 3/4 placement & layer verification renders.
- **25-Subject Campus Evaluation (`ShipV1/research_eval/`):**
  - Collected 34 real-world noisy campus recordings across 23 active wearers (`research_data/`), producing **573 human-verified clean lines** (Batch 1 + Batch 2).
  - **Key Finding:** Individual `ShipV1` arms (`ARGON` only = `52.9%` overall; `ShipV1` = `61.6%` overall) left too many short/ambiguous lines unresolved (`22%–30%` abstained) in noisy multi-speaker campus settings.
- **`ShipV2` Production Milestone (`ShipV2/`):**
  - **Blended Spatial Detector (`brain2_v2_blended`):** Fuses `0 ms` bilateral edge margin and `150 ms` anchored lookahead margin at frame level (`0.5*m0 + 0.5*m1`), cutting DB rows and LLM signal calls in **half (50% savings)**.
  - **Joint Session-Cluster Biometric + Spatial Resolution (`SingleWearer_Cluster` + Split-Merge):** Scores all diarized clusters against the wearer's enrollment (`0.70 * ECAPA_top_sim + 0.30 * cluster_spatial_share`), enforces single-wearer consistency, automatically merges diarization splits (`top_sim >= 0.55`, within `0.05` of max, `spatial_share >= 0.45`), and falls back to `spatial_line_fallback` for `< 2.5 s` turns.
  - **Result:** **90.0% decided accuracy**, **88.0% overall accuracy**, **98.6% coverage**, **100% primary-wearer identification**, beating `ShipV1` **17–0–2** across all 19 labeled subjects.

---

## 3. Production Architecture & Data Flow

```text
[Pendant: ESP32-S3 N8R2 + 2x INMP441 @ 48kHz Stereo]
   │  (pendant_v1.ino: gapless 60s WAV chunks, 11.52 MB, 0 B dropped, Wi-Fi upload)
   ▼
[Android Companion App: ShipV1/android_app/ (port 8080)]
   │  (GET /hello clock sync, POST /upload -> pending_chunks/, Cloudflare Tunnel)
   ▼
[Server HTTP API / Pipeline: ShipV2/main.py serve (port 8765)]
   ├──► 1. Silero VAD (recall-first, energy_floor=0.0, 2-tier)
   ├──► 2. Merge + Gemini 3.8-flash STT (Vertex global, Hinglish, sleep-day rule)
   ├──► 3. Dual-Mic ARGON (brain2_v2_blended: 80Hz–14kHz, chest comb, chin tilt, bilateral)
   ├──► 4. ECAPA-TDNN (192-dim, volume-normalized, 0.70*ECAPA + 0.30*ARGON cluster merge)
   ├──► 5. Signals & Trust Gate (task / memory / followup / review -> SQLite + FTS5)
   ▼
[MCP Server: ShipV2/main.py mcp]  ◄──►  [User's AI Client (Natural-Language Recall)]
```

---

## 4. Repository Map (All Folders & Key Files)

| Path | Role & Contents | Status |
|---|---|---|
| `TRACKER.md` | Root project memory, test matrix, completed work log, append-only decisions log (353 lines) | Historical + Root Truth |
| `brain2v2.md` | Spec v3 (pendant, dual-mic TDoA witness, server pipeline, memory stores) | Current Spec |
| `MANUAL.md` | Operator manual: `.env`, Vertex/ADC setup, ESP32-S3 flashing, server/tunnel start/stop | Current Ops |
| `mic_position.md` | Authoritative caliper measurements of current 3D-printed pendant (`32.6 mm`, `27.3°` tilt) | Authoritative HW |
| `basic_instructions.md` | Project discipline & workflow rules | Reference |
| `phone_app_spec.md` | Spec for legacy BLE time-sync app (`phone_app/`) | Superseded by `ShipV1/android_app` |
| `phase0a_test.md`, `dual_mic_system_context.txt` | Historical Phase 0a vibration plan & Oct 19 117k-char AI dump | Historical Archive |
| `docs/archive/` | `brain2v2_v2_collarrest_2026-09-26.md` (retired v2 spec) | Archive |
| **`ShipV2/`** | **Final production pipeline (`main.py`, `brain2/detectors.py`, `ecapa_resolution.py`, `signals.py`, `memory_store.py`, `mcp_server.py`, `server_api.py`)** | **PRODUCTION (Latest)** |
| **`ShipV1/`** | V1 production stack, `android_app/` (APK), `firmware/pendant_v1/`, `research_eval/` (25-subject campus benchmark & `FINAL_RESEARCH_CONCLUSION.md`), `TRACKER.md`, `CONTRACTS.md` | **Frozen V1 + Eval Data** |
| **`ARGON_AREA/`** | Isolated spatial-physics lab (`exp01`–`exp06`, `test_argon.py`, `REPORT.md`) | **Proven Research** |
| **`SOL_AREA/`** | Isolated target-speaker extraction lab (`TSE-Pos-Neg-Enroll`, `run01`–`run03`, `TRACKER.md`) | Negative/Partial Research |
| **`experiments/`** | `2026-10-22_dual_mic_diarization/`, `2026-10-23_top_mic_owner_detector/`, `2026-10-26_spatial_fingerprint/` | Historical Experiments |
| **`Design/`** | `TRACKER_DESIGN.md`, `PCB/` (40×50 mm 2-layer KiCad board, `BRAIN2_PENDANT_DESIGN.md`, `PIN_MAP.md`, Gerbers, 3D), old HTML/3D viewers | **Hardware Design v2** |
| **`pcb_v2/`** | 4-layer KiCad board (`brain2_v2.kicad_pcb`, `In1_Cu`/`In2_Cu`, Gerbers, BOM, CPL, Gate 3/4 renders) | **Hardware Design 4-Layer** |
| **`firmware/`** | `dual_mic_rec_v4/` (on-device TDoA + SD), `stress_rec/`, `meetup_rec/`, `pendant_rec/`, `dual_mic_rec/`, `dual_tag/`, `mic_level/`, `mpu_only/`, `piezo_test/`, `sd_test/`, `spi_loopback/`, `rgb_button_test/` | Firmware Evolution |
| **`phone_app/`** | Legacy zero-dep BLE hourly time-sync Android app for `meetup_rec` | Superseded |
| **`research-diarization/`** | `pyannote.md` (diarization architecture & Hinglish research) | Reference |
| **`tools/`** | ~45 Python CLI scripts (`silero_slice.py`, `gemini_ingest.py`, `arbiter.py`, `frame_review.py`, `frame_score.py`, `tdoa_*.py`, `click_calib.py`, `recv_server.py`, `card_test.py`, etc.) | Standalone CLI Suite |
| `captures/`, `corpus/`, `SD_Recordings/`, `uploads/`, `backup_recs_old/` | Field audio captures, enrollment clips (`ENROLL_hindi_3398.wav`), pipeline outputs | Local Data (git-ignored) |

---

## 5. Non-Negotiable Engineering Rules & Proven Laws

1. **Loudness/Energy Gating Is Permanently Banned:** Proven false across 4 independent trials + campus data. Never gate recording, VAD, or owner attribution on raw loudness.
2. **Never Drop Audio:** The pendant records continuously. Attribution labels turns; it never deletes them. Low-confidence/uncertain turns go to `needs_review`, never silent deletion.
3. **Resemblyzer Channel-Confound Warning:** Standard VoxCeleb embeddings (`Resemblyzer`) on pendant audio score all demographically similar speakers `>0.80` due to near-field pendant resonance. Always use **volume-normalized 192-dim `ECAPA-TDNN`** + **spatial physics**.
4. **Windows UTF-8 Rule:** Always pass `encoding='utf-8'` when writing transcripts/JSONs on Windows (Devanagari/rupee signs crash `cp1252` after paid API calls).
5. **ESP32-S3 N8R2 Build Flags:** `PSRAM=enabled` (QSPI, **never** OPI), `FlashSize=8M`, `CDCOnBoot=default` (logs on CH343 COM port). Never block Core 1 audio capture with SD/Wi-Fi I/O.
6. **Vertex AI Config:** `BRAIN2_BACKEND=vertex`, `BRAIN2_GCP_PROJECT=brain2-vertex-2026`, `BRAIN2_GCP_LOCATION=global`, `BRAIN2_GEMINI_MODEL=gemini-3.8-flash` (regional endpoints 404 on 3.x; Argon prompts `>130K` tokens hit hidden 429s).

---

## 6. Known Limitations & Remaining Open Items

- **Current 3D-Printed Enclosure Blind Spot:** The existing physical pendant has a `27.3°` tilt (`(-15, -29) mm`), making a same-height person `0.3–0.6 m` on the wearer's **right** geometrically ambiguous on TDoA alone (`+92 µs` vs. `+85 µs`). Fixed in `Design/PCB` & `pcb_v2` (`DX=0, DY=44 mm`) and compensated server-side by `ShipV2` cluster ECAPA.
- **Borrowed-Pendant Edge Case:** `ShipV2` assumes the registered user is the pendant wearer (if a friend wears the pendant and the owner walks 1 m away in street noise, far-field ECAPA drops to `+0.4416`).
- **Diarization Ceiling:** Gemini `speaker_raw` clusters mix ~8.6% of sub-second backchannels (*"Haan"*, *"Theek hai"*), setting a `91.4%` ceiling on cluster-level attribution; `ShipV2` reaches `90.0%` decided (`88.0%` overall).
- **Physical Fabrication & Battery Pack:** `Design/PCB` and `pcb_v2` Gerbers/BOM/CPL are ready for JLCPCB fabrication; the Li-Po battery pack (TP4056 + DW01A + MT3608) is designed and specified on-board, awaiting physical PCB assembly and multi-day battery/field trials.
- **Memory Engine UI / Assistant Polish:** MCP natural-language recall (`main.py mcp`) and signal extraction (`signals.py`) are live; full multi-week longitudinal memory lifecycle (`pending -> done / superseded`) and daily-wear field trials remain the ongoing product phase.
