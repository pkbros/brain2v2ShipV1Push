# Phase 0a — Collarbone Placement Shootout (do before anything else)

> **HISTORY — COMPLETED 2026-09/10, RESULT: FAILED.** Contact/vibration tagging
> did not reach a usable SNR at any product mount (MPU too deaf at the
> collarbone/mastoid; piezo response existed but never clean). The product
> pivoted to a dual-microphone pendant that measures arrival time; see
> `brain2v2.md` (spec v3) and `firmware/dual_mic_rec_v4/`. This file is kept
> because the protocol and the failure analysis are still instructive — it is
> **not** the current plan and must not be re-run as a gating test.

> Goal: prove the hidden collar-rest band hears YOUR voice through bone conduction
> well enough to tag owner vs other. No server, no SD, no upload yet.
> Time: 1–2 evenings. Power: USB only.

---

## 1. What you will prove

Same ESP + same MPU + same mic, three mounts, same script:

- **Mount A — throat-press snug:** front of throat, sensor pressed on skin. Lab ceiling. Reference only, never ships.
- **Mount B — collar-rest (PRODUCT):** sensor on collarbone under shirt collar, small silicone/rubber nub pressing skin through a tight undershirt or band. This is the scored config.
- **Mount C — loose pendant:** sensor hanging on chest, swinging. Expected fail — proves why we rejected pendants.

Pass for B (from `brain2v2.md` §3.3):

- Your speech frames ≥90% tagged `owner:true`
- Partner speech frames ≤5% mistagged as owner
- Silent walking ≤10% false-positive as owner

Branches: B passes → build around collar-rest. B fails + A passes → placement gap → piezo Plan B, keep shell. Both fail → stop, sensor wrong.

---

## 2. Wiring (bench rig = ESP streams to laptop over USB)

Skip SD card, button, LED, battery for 0a. Fewer wires = fewer failures. SD + battery come in Phase 1.

### 2.1 MPU6050 (vibration, I2C — 2-wire slow bus)

| MPU6050 pin | ESP32-S3 pin | Note for noobs |
|---|---|---|
| VCC | 3V3 | **3.3V ONLY. Never 5V — kills it.** |
| GND | GND | Any GND pin |
| SDA | GPIO5 | Data. Configurable in code (moved from 8 — GPIO8/9 died on this board) |
| SCL | GPIO6 | Clock. Configurable in code |
| AD0 | GND | Forces address 0x68 |
| INT | (leave empty) | Not used in 0a |

Mount orientation: flat side against skin, **Z-axis pointing into skin** (perpendicular). Tape + foam/silicone nub so it presses skin, not shirt. No wobble.

### 2.2 INMP441 mic (sound, I2S — 3-wire fast bus)

| INMP441 pin | ESP32-S3 pin | Note |
|---|---|---|
| VDD | 3V3 | 3.3V only |
| GND | GND | Any GND |
| SD | GPIO16 | Sound data |
| WS | GPIO17 | Tells left/right timing |
| SCK | GPIO18 | Bit clock |
| L/R | GND | GND = left channel |

Mic can sit on the desk facing you both for 0a — placement doesn't matter for the mic, only the MPU placement matters. Keep mic ~50 cm from both speakers.

### 2.3 Sanity checks before power

1. No 5V wire to any sensor. Both sensors eat 3.3V.
2. SDA/SCL (MPU) and SD/WS/SCK (mic) are different pins — they don't share.
3. Plug USB data cable (not charge-only) into ESP32-S3. Laptop should see a COM port.
4. If sensor gets hot instantly → unplug, you swapped VCC/GND.

---

## 3. Mounting (the part that decides pass/fail)

- **Skin, not shirt:** sensor + nub must press skin. Shirt between = signal dies.
- **Nub:** 5–8 mm silicone/eraser/rubber foot stuck on MPU back, pressing a 1-cm skin spot on the collarbone (front-center edge or 3 cm right of center — try both, note which wins). Side-near-jaw conducts better than center-chest; test both B1 (center) and B2 (side) if willing.
- **Snug, not choke:** elastic bandage / tight undershirt collar / sports tape. Shake head — sensor shouldn't bounce.
- **A:** same nub pressed on front throat beside Adam's apple. Snug scarf/tape. Uncomfortable = correct for reference.
- **C:** sensor taped to a lanyard hanging 15 cm below chin, free to swing.

Keep mic fixed across all three mounts. Only MPU moves.

---

## 4. Script (same for A, B, C — read aloud, normal voice)

Do in a quiet room first, then repeat B with fan/TV on if B passes quiet.

1. **Silence 10 s** — sit still, don't speak. (Measures noise floor.)
2. **Owner 30 s** — count 1–20 slowly, then read: "Raj, kal tum free ho? Slides Monday ko chahiye, rehearsal Tuesday, deadline Thursday."
3. **Partner 30 s** — partner reads: "Haan, Monday ko classes 4 baje tak hain. Main dataset tonight bhej dunga."
4. **Alternating 60 s** — you and partner alternate one sentence each, 1-s pause between. Mark who speaks when (clap or note timestamps).
5. **Artifacts 60 s** — walk in place 20 s silent, chew 10 s, cough 3×, whisper count 1–10, head turns left/right while speaking 10 s.

Log wall-clock start time per step (phone notes). Laptop scorer aligns this later.

---

## 5. Firmware modes (what ESP does in 0a)

- **RAW_DUMP:** ESP streams raw IMU (1 kHz) + audio level + timestamps over serial. Laptop does filtering + threshold sweep. Use this to FIND your number.
- **TAG_LIVE:** ESP runs the 85–400 Hz bandpass + 100-ms window + threshold on-chip, streams `owner:true/false` per slice. Laptop SCORES it against your step log.

Same math both sides. Start in RAW_DUMP, lock threshold, flash TAG_LIVE, re-run script without changing mount.

Threshold start: sweep 5 values on laptop, pick the one where your speech energy separates from silence/walking. Then per-wearer 30-s count recalibrates it.

---

## 6. Scoring sheet (fill per mount)

Slice = 100 ms. Frame = tagged `owner:true` or not.

| Step | Slices total | Tagged owner | % | Pass? |
|---|---|---|---|---|
| Owner read (should be ~100%) | | | | ≥90% |
| Partner read (should be ~0%) | | | | ≤5% |
| Silent walk (should be ~0%) | | | | ≤10% |
| Chew/cough (note, no hard gate) | | | | observe |
| Whisper (known weak — document) | | | | observe |

Decision line: Mount B quiet → PASS / FAIL. Mount B noisy → PASS / FAIL. Plan B piezo needed? YES / NO.

---

## 7. Safety + noob traps

- 3.3V only to MPU + mic. 5V = dead sensors.
- I2C (MPU) vs I2S (mic) are different buses — don't cross them.
- Charge-only USB cables won't show COM port. Use data cable.
- Loose Dupont wires cause 90% of bench failures — wiggle-test each wire, reseat.
- Don't format/use SD in 0a. One variable at a time.
- Battery/charger untouched until Phase 1. USB powers everything now.

---

## 8. Plan B — piezo shopping list (exact codes)

MPU6050 proved too deaf at the collarbone (broadband speech only ~2x floor). Piezo feels *vibration*, not motion — voice buzz loud, walking sway quiet. Buy ANY ONE of these (option 1 preferred):

| # | Exact model / search code | Search online for | Approx | How it connects (firmware coming) |
|---|---|---|---|---|
| 1 | **Murata 7BB-27-4L0** (27 mm disc, pre-soldered wires) | `7BB-27-4L0` or generic `piezo disc 27mm with wire` | ~₹50 for 5-pack | Disc + 3-part bias circuit (2 resistors + 1 capacitor) into ESP ADC pin. Built: `firmware/piezo_test/` (sketch + README wiring diagram). |
| 2 | **Analog-output piezo vibration module** (easy, no soldering) | `piezoelectric vibration sensor module analog output` or `piezo shock tap sensor module AO` | ~₹150–250 | VCC→3V3, GND→GND, **AO**→ESP ADC pin (e.g. GPIO4). Must have an **AO pin** — no AO, don't buy. |
| 3 | **TE LDT0-028K** piezo film (premium, if discs disappoint) | `LDT0-028K piezo film vibration sensor` | ~₹500–800 | Most sensitive, proper datasheet. Same bias circuit as #1. |

Where: Robu.in, Robokits, Amazon.in, QuartzComponents, Evelta (India).

**Reject list (look similar, useless for us):**
- Anything **SW-420** based — a digital on/off shake switch, not a vibration ear. Listing says "digital output / DO only" = reject.
- Bare discs **without wires** (soldering to brass cracks them) — get wired ones; buy 3–5, they crack if bent.

Same test after wiring: 15 s logger runs (`collar`, `throat`, `partner`, `walk`) **with shirt on + head turns**. PASS bar unchanged: speech sustained ≥5x floor, partner ≤5%, walk ≤10%.

---

## 9. Exit criteria

- [ ] A/B/C raw captures + score sheet filled
- [ ] Threshold number + calibration recording saved
- [ ] Decision written to TRACKER: collar passes / piezo Plan B / stop
- [ ] Only then: Phase 1 (SD buffering + silence-gap upload) + server tag-align port
