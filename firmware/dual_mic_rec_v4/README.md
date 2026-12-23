# dual_mic_rec v4 — cone-based TDoA owner attribution

> Supersedes `firmware/dual_mic_rec/` (v3). v3 is kept for reference
> but should not be flashed again: its ±83 µs search horizon clipped
> 71 % of the owner's frames.
>
> **Design rationale, measurements and the anatomy model: `DESIGN.md`.**

## What it does

Two INMP441 mics (shared I2S, 48 kHz stereo) on a chest pendant.
For every 50 ms frame it computes the arrival-time difference between
the two channels over a ±250 µs search, then aggregates per *turn* and
classifies the turn as OWNER (green) or OTHER (blue) using a
session-adaptive threshold.

## Wiring (unchanged from v3)

| Signal | GPIO |
|---|---|
| I2S SCK | 18 |
| I2S WS | 17 |
| I2S SD | 16 |
| Front mic L/R | GND (left slot) |
| Top mic L/R | 3V3 (right slot) |
| SD SCK / MISO / MOSI / CS | 12 / 13 / 11 / 10 |
| Button | 7 (active low) |
| LED red / green / blue | 14 / 15 / 9 (common anode, active low) |

## Behaviour

- **Boot** → SD mount → I2S start → boot-repair → auto-record.
  Red slow pulse (150 ms every 2 s) = alive and recording.
- **Recording** is continuous and never gated. The TDoA result only
  affects the green/blue LEDs.
- **Turns**: a decision *slice* opens on the first active frame, ends after
  300 ms of silence, and **never exceeds 2 s (40 active frames)**. The 2 s cap
  is what makes the device work in continuous noise: on a noisy street the
  activity gate never drops, so a silence-only rule judged the whole 58.8 s
  recording as ONE turn on ONE median and everything came out blue.
- The slice's lag is the **median over its frames** (a 50 ms frame is one
  pitch period at best — per-frame decisions on a broad correlation ridge do
  not work).
- **Threshold**: `thr = max(120 µs, session_max × 0.62)` (empirical, not
  geometric). The absolute value shifts with the wearer's mouth distance
  (→33 ± 3 cm) and lanyard; the cluster separation within a session does not.
- **Owner needs THREE pieces of evidence** (changed 2026-10-21 after the
  hand-scored campaign): the slice's median lag at or above the threshold
  **and** the slice's mean mic level difference (`diff_db`, top mic minus
  front mic) at or above **+0.5 dB** **and** the slice's mean correlation
  coherence (`conf`) at or above **0.84**.
  - The level difference: the wearer's mouth sits in the **top mic's lobe**
    (+1.6 dB), every other source measures −0.1…+0.1 dB. Without it a friend
    at 15–20 cm or a laptop in front reads as owner (REC_0006: 97.6 % of the
    decided frames were false owner). It is a **direction cue, not identity** —
    still expected to fail for a source directly above the pendant.
  - The coherence: in noise the cross-correlation peak is meaningless, and loud
    road noise reaches the owner's lag band (median 128–137 µs vs the owner's
    147–153 µs). Measured on 227 scored slices: 20 wrong without this
    condition, 10 with it.
  - The wearer's own coherence is p5 = 0.841, so the gate's cost is a *missed*
    owner slice, never a false owner.
- **Incidence gate (2026-10-22, after the "song playing in the background"
  test): the level difference is applied PER FRAME, not to the slice average.**
  With a loud background the slice's mean mixes the music (−13 dB) with the
  voice (+2 dB) and the slice's median lag becomes the *music's* arrival
  (+77 µs) — the pendant went blue even while the wearer spoke. The decision
  now uses only the frames whose source is in the top mic's lobe
  (`diff_db ≥ +0.8 dB`, at least 4 frames = 200 ms) and takes the arrival
  median over those; the slice-mean rule is the fallback when a slice has no
  incidence evidence (so coverage stays at 100 %). Measured: 214/227 = 94.3 %
  (vs 94.7 %) on the scored slices, and the owner slices in the three music
  recordings go 10→17, 0→3 and 9→24.
- **Button is a toggle — no power cycle needed to start a new recording.**
  - Short press while recording: stop. Writer drains the ring, patches the
    header, flushes, closes. **Three red blinks, then LED off** =
    `# SAFE TO POWER OFF`.
  - Short press while stopped: start a **new** `REC_xxxx` file immediately
    (the writer scans the card for the next index). Two green blinks =
    recording started.
  - Removing the card while recording is forbidden (see below).
- **Recorded level**: the WAV is written at **+18 dB** (8x) with a soft limiter, because INMP441 speech at pendant distance is around -42 dBFS RMS. The DSP, RMS gate and TDoA run on the **ungained** signal, so the validated numbers are unchanged. The `_loud.wav` copies in the capture folders are only for old quiet files.
- **Green = owner**, blue = other, per slice. Dark between slices. The LED shows
  the **current slice's running verdict** (median lag + mean level difference
  + mean coherence of the frames collected so far) and holds its last state
  below 10 frames, so a slice boundary never makes the pendant flicker.
  Measured over the scored recordings: **95.6 % slice accuracy (217/227
  scored slices), 10 wrong** (the LED, being live, is a little lower).
- **Red fast tick (80 ms / 1 s)** = a card write failed (audio being lost).
  Stop, copy off what is there, replace the card.

## Sidecar CSV

`REC_xxxx.csv` holds two record types:

```
# dx_mm=-15.0 dy_mm=-29.0 dz_mm=0.0 baseline_mm=32.6 ...
# F,t_ms,rms_front,rms_top,diff_db,lag_raw_us,prom,conf,edge,active,a_ms,drop
F,150,0.01234,0.01301,-0.23,153.4,0.0021,0.491,0,1,150,0
# T,start_ms,end_ms,frames,lag_med_us,lag_p25_us,lag_p75_us,prom,owner,thr_us,a_start_ms,a_end_ms,diff_db,conf,gate_frames
T,4900,8600,63,153.5,140.2,161.0,0.0021,1,111.3,4850,8650,1.62,0.93,51
```

`lag_raw_us` is **never clipped** — the server may re-threshold from it
without a reflash. `edge` marks frames whose peak landed on the search
edge (position not trustworthy). `prom`/`conf` are diagnostics.

**Two clocks.** `t_ms` is `millis()` since the file opened (wall time) and is
only meaningful for the 300 ms turn gap and for correlating with the serial
log. **`a_ms` is the audio position** (end of that 50 ms window) and is what
you should align to the WAV. `drop=1` means the window was processed but its
audio could not be queued (ring full) — that frame has no audio in the WAV.
`a_start_ms`/`a_end_ms` are the same kind of audio position for the turn.

The per-turn `end_ms`/`a_end_ms` are the **last active frame**, not the moment
the 300 ms gap expired, so T rows line up with ear labels. `frames` counts
50 ms windows (a turn holds up to 1200 = 60 s).

## Throughput (fixed 2026-10-20)

The v4 build that made the 2026-10-20 field files could not sustain 48 kHz:
every 50 ms window took ~90 ms of wall time, the 30 ms I2S DMA ring
overflowed, and **~46 % of the samples never reached the card** (REC_0002
lost 46 %, REC_0003 lost 1.5 s at the end). Pitch was unchanged, proving lost
samples rather than a slow clock.

Three changes fix it:

1. **Async SD writer on core 0.** The record loop only memcpy's each 9600-byte
   window into a **1 MB PSRAM ring** (5.3 s of slack); a writer task does all
   SD I/O. The loop never touches the card, so card latency cannot starve I2S.
2. **float, not double, DSP.** The S3 has no FP64 unit; the 25-lag correlation
   was ~29k soft-float double MACs per window.
3. **SPI 20 MHz** for the card (falls back to 10 then 4 MHz if mount fails).

The serial log prints a health line every 5 s:

```
# health wall=30s audio=30.0s ring=19200B drop=0 lost=0 csv_drop=0 short=0
```

`audio` must track `wall` and `drop`/`lost`/`short` must stay 0. If `drop`
climbs, the card cannot keep up (replace it) — the recording is incomplete and
the tooling will flag the missing windows.

## Removing the card (hard rule)

The recorder writes continuously, and it does not know the card is about to
disappear. On 2026-10-20 an 8 GB card came back with its **root directory
destroyed** (thousands of garbage entries, no `REC_*` files left) after it was
pulled while the device was still powered. The files were recoverable only
because they had already been copied to the PC.

Every time:

1. **Short-press the button to stop.** The record loop sends CLOSE, the writer
   drains the ring, patches the WAV header, flushes and closes both files.
2. Wait for **three red blinks, then LED off**, and `# SAFE TO POWER OFF` on
   the serial monitor. That message is emitted *after* the writer has acked.
3. Power the pendant off, then remove the card.

Never pull the card while the red LED is pulsing or a file is open. If the
device is powered off mid-recording, the next boot repairs the last WAV header
(`bootRepair`), but the FAT directory can still be left inconsistent.

### Why the card died (2026-10-20 forensics)

The card came back with a destroyed FAT32 root: ~65 directory entries named
`USUSUSUS.usu`, ~65 files named `B B B B.B B`, all claiming **541 204 546**
bytes and dates in 1996/2021, and no `REC_*` files. That size is not random:

```
541 204 546 = 0x20422042  ->  bytes 42 20 42 20  ->  "B B "
```

The name fields are the same `0x42`/`0x20` fill, and the "USUS" entries are a
`0x55`/`0x53` fill. A half-written real directory would contain a mix of
plausible 8.3 names and zero/garbage tails, not two repeating fill patterns in
both names *and* sizes. This points at the **card's controller returning a
fill pattern** (lost FTL mapping / counterfeit or dying flash), not at the
filesystem logic writing bad names. The same card had already produced short
writes (`REC_0003` lost 30 windows), which is the usual precursor.

The triggers that can take a card to that state, in order of likelihood here:

1. **Power removed while the card is programming.** FAT32 updates the FAT and
   the directory in place; SD cards are not atomic. Cheap controllers update
   their logical-to-physical map on power-down and can come back with
   undefined sectors.
2. **Card pulled from the device while it is recording** (same as (1), with the
   connector as the switch).
3. **Card pulled from the PC without "Safely Remove".** Windows keeps cached
   writes and writes `System Volume Information` in the background. If the
   reader was yanked during that, the root can be damaged too.
4. **A failing or counterfeit card.** Decisive test: format FAT32, run
   `h2testw` (full write + verify). If it reports errors or a smaller real
   capacity, the card is the cause — replace it.

The firmware cannot make a card atomic. It already limits the exposure:
header + flush every 10 s (`SAFE_MS`), reopen (FAT commit) every 60 s, and on
button stop it drains, flushes and closes before signalling. Everything else
is the stop-before-power-cut habit above.

### Card pre-flight (do this before a field session)

1. Format FAT32 (not exFAT), 32 KB clusters.
2. Verify the card itself, with the card empty (fills it, then deletes its
   files; cache-bypassing read-back, same test as h2testw):

   ```powershell
   .\.venv\Scripts\python.exe tools\card_test.py G:          # whole free space (~15 min on this card)
   .\.venv\Scripts\python.exe tools\card_test.py G: --mb 512 # quick sanity
   ```

   `RESULT: PASS` = every byte written and read back. `FAIL` prints the first
   bad offset: near the claimed capacity = fake card; scattered = dying card.
3. Record 15 s, **stop with the button**, pull, and check:
   - `# health` showed `audio ≈ wall`, `drop=0 lost=0 short=0`;
   - the WAV duration ≈ wall duration (use `tools/frame_review.py` — it
     prints the WAV length and any `no_audio` frames).
4. If the card mounts with a warning, shows garbage names, or fails the above,
   **replace it**. A failing card truncates writes and corrupts directories
   even when the firmware is correct.

## Build

- Arduino IDE 2.x, **esp32 by Espressif 3.3.12**.
- Board: **ESP32S3 Dev Module** (or DOIT ESP32-S3 **N8R2**).
- Tools: PSRAM **QSPI** (`PSRAM=enabled`; `PSRAM=opi` halts on the N8R2),
  USB CDC On Boot **Disabled** (`CDCOnBoot=default` → log on the CH343 COM
  port), Flash Size **8MB**, CPU 240 MHz.
- No external libraries (all core).
- Verified compile: 404 396 bytes flash (30 %), 102 040 bytes RAM (31 %).

## No WiFi in this build

v4 is a **card-only** recorder: audio + telemetry go to the SD card, and the
card is read on the PC after the session. There is no uploader, so no
`SERVER_URL`, no ngrok and no router are needed for the dual-mic field test.
Pull the `.wav` + `.csv` pair per recording and feed them to
`tools/tdoa_fwsim.py` / the scorecard.

## Geometry is now MEASURED and CLOSED (2026-10-20)

`mic_position.md` gives the real ports: front mic (−15, 0) mm, top mic
(0, +29) mm on the front-face frame, each ±2 mm — i.e. **front mic 15 mm to
the wearer's LEFT and 29 mm below the top mic**, baseline 32.6 mm. **Depth is
also measured: both ports sit 5 mm inside the front face on the same plane,
so DZ = 0.** Nothing in the geometry is a guess any more.

The sketch carries those values (`DX_MM = −15`, `DY_MM = −29`, `DZ_MM = 0`);
they feed the boot banner and the logged angle estimate only, never the
decision. See `DESIGN.md` §2, §5 and §10.

**Known blind spot with this box:** a same-height friend 0.3 m on the
wearer's **right** is geometrically indistinguishable from the owner
(predicted +92 µs vs the owner's +85 µs). The firmware output is therefore a
**witness**, not the final judge; the server joins it with the transcript,
the arbiter and the voiceprint. A reprint with DX = 0 fixes the inversion —
recorded in `DESIGN.md` §9.

## Test protocol (final field test)

1. **Click calibration first** — 5 key taps / claps ~30 cm directly above
   the top mic, worn. This settles the unexplained owner excess
   (`DESIGN.md` §5).
2. Worn, pendant in place, 2 min owner speaking alone → expect the session's
   owner cluster (**+76…+190 µs** across individual turns, medians
   +124…+155).
3. Friend speaking from 1.0 m in front → expect ≈ +24 µs.
4. **Friend 0.3 m on the wearer's RIGHT** (the blind spot) — expect ≈ +92 µs,
   i.e. possibly above the owner. This is the decisive adversarial case.
5. Same friend 0.3 m on the wearer's **left** → expect ≈ +36 µs.
6. Friend 0.6 m right / left → expect ≈ +80 / +5 µs.
7. Owner turning the head toward the close friend → known miss, confirm it is
   still the only one.
8. Room speaker / phone on a table → expect ≤ +30 µs, below-pendant negative.
9. **Rotated hang (free fix, `DESIGN.md` §8.6):** repeat steps 2–5 with the
   pendant rotated ~27° (top edge toward the left shoulder) so the two ports
   are vertically aligned. Expect owner ≈ +95 µs and a friend 0.3 m on
   *either* side ≈ +72 µs — the right-side inversion should be gone.

A failure in step 4 is a **hardware** finding, not a firmware regression.
