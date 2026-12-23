# Dual-mic TDoA — cone model, measured geometry, and the v4 firmware spec

> Written 2026-10-20 after the dual-mic field session of 2026-10-19 and a full
> offline re-analysis of the recordings. **Updated 2026-10-20** with the
> user's caliper measurements (`../mic_position.md`) and a verification of the
> measuring instrument itself. Every number is either measured on recorded
> audio (`tools/tdoa_*.py`) or derived from the measured ports in §2.

## 1. The user's hypothesis, checked

> "Both mics are not vertically aligned, the front mic is 10 mm to the side,
> so there is only one dimension where we can precisely measure the
> direction of the source… only the top is worth our experiments… the
> distance from pendant and user mouth can be a bit variable because
> people might adjust their lanyards… there is an inverted cone above the
> pendant which encloses the head of the owner… another person super close
> or side by side will mostly fall outside that cone."

**Verdict: correct in mechanism — but the measured ports are in the WORST
lateral arrangement, and that changes the conclusion.** See §2 and §4.

### 1.1 Only one dimension is measurable — confirmed
A two-mic pair measures a single scalar: the projection of the source
direction onto the baseline vector. With the mics vertically aligned that
axis is vertical, so the measurement is effectively **an elevation
measurement**: "is the sound coming from above?".

### 1.2 The cone is real, and the neck is why
Cervical range of motion (normative, JTSS 2023 cohort n=300; AAOS
reference): flexion ~58° (34–78), extension ~59° (25–82), lateral flexion
~42°/side, rotation ~71°/side. The head sits on a ~10 cm neck, so the
mouth can only translate a few centimetres sideways.

Model of the reachable mouth region (`tools/tdoa_cone.py`), with the
pendant 20–40 cm below the mouth:

```
pendant->mouth  20 cm :  x -11..+11 cm   y +17..+20 cm   z -3..+6 cm
pendant->mouth  28 cm :  x -11..+11 cm   y +25..+28 cm   z -3..+6 cm
pendant->mouth  36 cm :  x -11..+11 cm   y +33..+36 cm   z -3..+6 cm
```

The mouth stays in a narrow column ~±11 cm wide, always well above the
pendant. A same-height person standing beside the wearer has their mouth at
the same *height* but 0.3–1.0 m away horizontally, so their elevation **as
seen from the pendant** is far shallower.

So the cone is physically sound. Whether the *current box* can resolve it is
a separate question — answered in §4, and the answer is **not on the
wearer's right**.

## 2. Measured ports (authoritative)

From `../mic_position.md` (user, calipers, 2026-10-20). Front-face frame:
`x` = wearer's right, `y` = up, front-face centre = (0, 0).

```
front mic  (-15,  0) mm   +-2 mm      (faces forward, toward the world)
top mic    (  0, +29) mm  +-2 mm      (faces up, toward the mouth)
```

The user's own cross-check: "the line from the front mic towards the top mic
goes toward my right side, not directly up (towards my nose)" — so the
baseline points **up and to the wearer's right**. Consequently:

| quantity | value |
|---|---|
| front mic position relative to top mic | **(−15, −29)** mm |
| lateral offset | 15 mm to the **wearer's LEFT** (tilt = 27.3° from vertical, toward the wearer's right) |
| baseline (straight line; measured z = 0) | **32.6 mm** (range 29.8–35.3 mm with ±2 mm tolerances) |
| max possible \|delay\| for ANY point source | **95.2 µs** (triangle inequality, baseline/c) |
| pendant centre → mouth | 330 ± 30 mm |

**Depth (z) — MEASURED 2026-10-20: both ports sit 5 mm inside the front face
on the same plane**, so the z component of the port-to-port vector is **0**
and can be ignored. The two mic bodies are equally recessed, which also means
any port/cavity group delay is a *common-mode* delay: it applies equally to
both channels and cancels in the differential measurement. That demotes the
"port waveguide" candidate in §5 and strengthens the body-reflection one.

Two consequences that contradict the earlier analysis in this file:

1. The "documented baseline 27.9 mm" was wrong *in the user's favour* — the
   real baseline is larger (32.6 mm), not smaller. Max lag 95 µs, not 81 µs.
2. The earlier claim "owner delays +150…+190 µs ⇒ baseline ≥ 52 mm" is
   **RETRACTED**. It assumed the measured delays were direct-path. §3 shows
   the estimator is unbiased, so that inference was invalid; the excess has a
   different cause (§5).

## 3. Instrument verification — is the TDoA number trustworthy?

`tools/tdoa_instrument.py` pushes signals with a **known** delay (fractional
FFT shift) through the exact v4 firmware chain (300–2000 Hz, ±12 search,
25 ms sub-window, per-frame) and compares the reported lag to the truth.
Two sources: a synthetic speech-like harmonic stack and 12 s of the user's
own speech from REC_0009.

```
  true_us   synthetic_med   bias   real_speech_med   bias   frame_sd
        0             1.1   +1.1               0.2   +0.2        2.8
       40            41.0   +1.0              40.1   +0.1        3.2
       80            80.8   +0.8              80.1   +0.1        3.7
      120              —      —                 —      —          —
      150           150.7   +0.7             150.1   +0.1        4.5
```

**Verdict: the instrument has no meaningful bias (+0.1…+1.1 µs) and a
per-frame noise of ~3–4.5 µs at 25 dB SNR.** So the field numbers are real
measurements of *some* arrival-time difference. They are not a correlation
artefact, which is why the excess in §5 has to be explained physically rather
than tuned away.

## 4. The corrected cone — measured ports, exact spherical geometry

Top mic at the origin, front mic at (−15, −29) mm; owner's mouth ~330 mm
above the pendant centre (i.e. ~301 mm above the top mic, ~30 mm forward);
other people are modelled with their mouth at the same height.
(`tools/tdoa_instrument.py`, PART B.)

```
  source                                    predicted lag
  owner, mouth 330 mm above pendant              +85.1 us
  same-height friend 0.3 m, wearer's RIGHT       +92.2 us   <-- AMBIGUOUS
  same-height friend 0.3 m, wearer's LEFT        +36.1 us
  friend 0.6 m RIGHT                             +80.0 us
  friend 0.6 m LEFT                               +5.0 us
  friend beside 1.0 m, RIGHT                     +69.0 us
  friend beside 1.0 m, LEFT                      -25.0 us
  friend in front 1.2 m                          +23.6 us
  phone on a table 0.4 m                         +13.9 us
  room speaker 2.0 m                              +7.0 us
  below the pendant                              -83.0 us
  owner looking down (flex 45°)                   +4.0 us   <-- also bad
  owner head turned 60° RIGHT                    +78.0 us
  owner head turned 60° LEFT                      -7.0 us   <-- also bad
```

### The two blind spots (hardware limits, not tuning)

1. **Same-height friend 0.3 m on the wearer's RIGHT: +92 µs vs the owner's
   +85 µs.** The friend reads *higher* than the owner. Separation −7 µs,
   i.e. below the instrument noise after averaging. The 15 mm lateral offset
   rotates the baseline into the azimuth direction, so a source on the right
   sits nearly **on** the baseline axis.
2. **The owner turning their head >~55° (or looking down 45°)** walks out of
   the cone on one side and can read like a friend. This matches the known
   REC_0009 miss at 46.3–48.0 s.

Everything below, in front, or to the wearer's **left** is cleanly separable
(gaps 20–100 µs).

### Why the left/right asymmetry is inverted from the earlier write-up

The earlier version of this document had DX = +10 mm (front mic to the
wearer's *right*, from the old design notes). The measured sign is the
opposite: front mic 15 mm to the wearer's **left**. That flips which side is
dangerous — it is now the **wearer's right**, not the left. The earlier claim
"a friend 0.3 m on the wearer's left reads +74.6 µs, inside the owner band"
should be mirrored: it is the **right** side.

## 5. The unexplained ~55–70 µs excess on the owner's own voice

Measured owner turn medians (v4 estimator, wide search):

| recording | owner turns | median | range |
|---|---|---|---|
| REC_0005 | 6 | +124.0 µs | (one −9.3 outlier) |
| REC_0006 | 4 | +154.8 µs | +76.3 … +189.5 |
| REC_0009 | 8 | +139.5 µs | +124.2 … +157.6 |

Non-owner sources in the same recordings match the measured geometry:

| source | measured | geometry (§4) |
|---|---|---|
| table speakers (REC_0007) | +17.0 | +13.9 |
| room speaker (REC_0008) | +1.4 … +36.6 | +7.0 |
| friend in front (REC_0009) | +19.6 … +43.0 | +23.6 |
| friend beside (REC_0009) | +60.4 | +80 (0.6 m R) / +36 (0.3 m L) |

So: everyone else's voice agrees with physics; **only the owner's own voice
carries an extra ~40–70 µs** above the geometric ceiling. Since the whole
point of this project is that the owner's voice is physically special, this
is not necessarily bad news — but it is **unexplained**, and shipping a
decider on an unexplained effect violates the project's own kill-test rule.

Candidate mechanisms (none confirmed):

1. **Body/chest reflection.** The owner's mouth sits above the pendant, and
   the wearer's own chest/chin/lanyard are 2–4 cm from the ports. A strong
   early specular reflection arriving at the front mic ~20 mm later than the
   direct path would add ~60 µs, and it exists *only for the owner*. This is
   the most plausible candidate and would be a genuine owner signature.
2. **Port/waveguide group delay — now UNLIKELY.** Both mics are recessed the
   same 5 mm on the same plane (measured 2026-10-20), so the port path is
   common to both channels and cancels in the difference. It could only
   matter through a left/right difference in the port geometry, which the
   measurements do not show.
3. **Structure-borne coupling.** The chest wall vibrates with the owner's
   voice and drives the enclosure. Both mics are in the same enclosure, so
   this should arrive with ~0 delay and pull the estimate *down*, not up.

**Decisive test (pending, 2 minutes of the user's time):** a key tap / clap
directly above the top mic, at ~30 cm, in the worn position (i.e. near the
mouth, in free air — not on the chest).
- If it reads ≈+85…+95 µs → geometry is right, and the owner's excess is
  voice/body-specific (mechanism 1). The excess is then a real owner
  signature, but must be validated on a second wearer or at least a very
  different clothing/lanyard condition before it can be a decider.
- If it reads ≈+140…+150 µs → the excess is in the acoustic path (mechanism
  2) and affects everyone; then every geometric number above needs a +60 µs
  offset and the right-side blind spot is worse than stated.

## 6. What was actually wrong with the v3 firmware (corrected)

1. **Search horizon too small.** v3 searched k ∈ [−4, +4] = ±83 µs and
   clipped to ±81.2 µs. Measured owner delays reach +190 µs, so **71 % of
   owner frames were pinned at the clip**. Real defect, unchanged.
2. **The documented geometry was wrong** — but in the opposite way from the
   earlier write-up: the real baseline is 32.6 mm (max 95 µs), the documented
   27.9 mm was too small, and the "fit ⇒ 50 mm" conclusion is retracted (§2).
3. **Aliasing band.** The earlier rationale (2000 Hz because f_alias = 3.43
   kHz at 50 mm) is **superseded**: at the measured 32.6 mm, f_alias = 5.25
   kHz, so 3500 Hz would be safe. The 2000 Hz choice survives on measurement
   alone: 91.2 % vs 89.5 % per turn — one turn of 57, i.e. noise. Kept because
   it is the validated configuration.
4. **Per-frame classification on a broad peak.** Real defect, unchanged: the
   decision must be the **median over the frames of a turn**.

Also verified, so we do not re-chase it: the 48 kHz header is honest (mains
harmonics at 49.8/99.6/148.7 Hz; F0 1.10× vs the 16 kHz corpus; band ends
~13 kHz), the WAVs are continuous, and the lag is **not loudness in
disguise** (level-matched subsets keep +75…+105 µs separation).

## 7. Firmware v4 spec (`firmware/dual_mic_rec_v4/`)

| # | Change from v3 | Why (measured) |
|---|---|---|
| 1 | search k ∈ [−12, +12] = ±250 µs (was ±4) | owner delays reach +190 µs; v3 pinned 71 % of frames at the clip |
| 2 | band 300–2000 Hz (was 300–3500) | 91.2 % vs 89.5 % per turn; 3500 Hz is *not* aliased at the measured 32.6 mm, so this is a measured preference, not a constraint |
| 3 | peak by **prominence** over the full range | v3's argmax over a broad peak is meaningless |
| 4 | **no clip** on the logged lag | measured owner values exceed the geometric bound; clipping is what broke v3 |
| 5 | aggregate **per turn** (median over frames, 300 ms gap) | per-frame decisions on a broad peak fail; per-turn wins |
| 6 | **session-adaptive threshold** `max(100 µs, session_max × 0.62)` | absolute threshold does not transfer across sessions (80 % → 95 %) |
| 7 | CSV logs raw lag, prominence, confidence, edge flag, plus per-turn rows | server can re-threshold without a reflash |
| 8 | geometry constants = the measured ports (−15, −29, **DZ = 0**, confirmed) | boot banner + angle estimate only; never used to clip |

Result of the **exact firmware algorithm** ported to Python and run on the
real recordings (`tools/tdoa_fwsim.py`):

```
FIRMWARE v4 ALGORITHM ACCURACY = 95.0%  (n=60 turns)
incumbent per-label majority   = 78.0%   => PASS
```

Kill test on a stricter hand-labelled subset (`tools/tdoa_final.py`):
92.3 % (24/26 turns of REC_0009, hand-labelled by ear).

Robustness hardening added 2026-10-20 before the first v4 field flash (none of
it changes the estimator): the turn buffer holds 60 s instead of 10 s (long
monologues were silently truncated while the T row still claimed the full
length); the T row's `end_ms` is now the **last active frame**, not the moment
the 300 ms gap expired (every row was ~350 ms long and would not line up with
ear labels); the per-turn prominence is the **median**, matching the Python
port; the WAV header counts only bytes that actually reached the card; the
`prom`/`lag` sort uses a static scratch buffer (1200-float arrays on the 8 kB
loop stack would overflow); and the I2S reader carries a leftover word if a
read ever ends mid-frame (an odd word count would swap channels and turn every
later lag into garbage). Live LED is now a 9-frame median instead of an
unsorted array element.

### Throughput failure found in the first v4 field set (2026-10-20)

The first three v4 recordings exposed a **recorder** defect that the offline
analysis could not have caught:

| file | audio in WAV | wall time | consequence |
|---|---|---|---|
| REC_0001 | 5.45 s | 10.0 s | 46 % of samples missing |
| REC_0002 | 21.55 s | 40.1 s | 46 % missing, 1 window not written |
| REC_0003 | 21.60 s | 42.9 s | 46 % missing, last 1.50 s lost |

Every 2400-sample window took ~90 ms of wall time for 50 ms of audio. Pitch
measured on the WAV is identical to the older v3 files (131.5 vs 130.8 Hz), so
the clock is correct — samples were **dropped**, not resampled. The 30 ms I2S
DMA ring overflowed while the loop was blocked in `wav.write()`; auto-clear
discarded the oldest data on every window.

Cause is structural, not a bad card: the loop was paced by blocking I2S reads,
so any per-window processing was added to the 50 ms arrival time. The v4 build
also used `double` for the correlation (no FP64 unit on the S3: ~29k
soft-float MACs per window) and 4 MHz SPI.

Fix (same estimator, same CSV semantics, no audio path gating):

1. core-0 writer task + **1 MB PSRAM ring** (5.3 s of slack); the loop never
   touches the card and counts any ring overflow (`drop`) instead of losing
   audio silently;
2. correlation and window statistics in **float32**;
3. SPI **20 MHz** with 10/4 MHz fallback;
4. CSV gains `a_ms` (audio position) and `drop`; T rows gain
   `a_start_ms`/`a_end_ms`; every 5 s the serial log prints
   `# health wall=.. audio=.. ring=.. drop=.. short=..`.

Sweep plateau (not a knife edge): 91.2 % for every search width from ±8 to
±24 and for absolute thresholds 90–110 µs with relative 0.0–0.62.

**Honest caveat:** this accuracy was obtained on recordings whose owner turns
all carry the excess of §5. It does not yet prove the right-side blind spot
is safe, because no 0.3 m right-side friend appears in the labelled set.
That case is in the final field test on purpose.

## 8. Compensation — decided 2026-10-20 (mics cannot be re-aligned now)

The user cannot move the mics in the current print. So the firmware carries
the box we have, and the hardware fix is recorded for the next revision (§9).

What the firmware does about it:

1. **Wide, unclipped search (±250 µs).** Preserves the measured owner
   signature even though it exceeds the geometric ceiling. No clip anywhere.
2. **Per-turn decision with a session-adaptive threshold.** The absolute lag
   moves between wearings (mouth distance, lanyard, box tilt); the cluster
   separation within a session does not (80 % absolute → 95 % adaptive).
3. **Treat the on-device output as a WITNESS with a known blind side**, not
   as proof. The authoritative owner decision stays on the server, where the
   transcript, the arbiter and the voiceprint join it. The firmware's job is
   to log a trustworthy measurement, not to be the final judge.
4. **Log everything** (raw lag, prominence, confidence, edge flag, per-frame
   and per-turn) so any mis-tag can be re-examined offline and re-thresholded
   without a reflash.
5. **Do not use a geometric threshold.** With this box the geometric
   threshold (≈+88 µs, midway between owner +85 and friend-right +92) is
   exactly inverted on the dangerous side. The empirical floor of 100 µs
   encodes the *observed* separation, not the modelled one.
6. **Free physical compensation, no reprint: rotate how the pendant hangs.**
   The baseline is only tilted because of *how the ports sit in the box*.
   Rotating the pendant ~27° about the forward axis — top edge toward the
   wearer's left shoulder — puts the two ports on a vertical line in world
   space. Geometry becomes DX = 0, DY = 32.6 mm: predicted owner **+95 µs**,
   same-height friend 0.3 m on **either** side **+72 µs**, friend in front
   1.2 m +26 µs — i.e. the −7 µs inversion becomes a **+23 µs gap**, with no
   hardware change. Cost: the box hangs visibly crooked and the top port
   faces 27° off the mouth axis (harmless — the INMP441 is omnidirectional,
   which the user's note also says). This is worth one recording in the
   final test: normal hang vs rotated hang, same speaker positions. If it
   works, it buys the time to do the reprint properly.

Not available with this hardware (state it plainly): no algorithm can recover
the azimuth information that the 15 mm lateral offset destroys, because a
single baseline gives a single projection. The right-side 0.3–0.6 m case is
unresolvable from the two mics alone and needs a second witness (voiceprint
on the server, or the transcript-level arbiter) — which is how it is shipped.

## 9. Future enclosure (v2) — recorded so the design is not lost

Required changes, in order of value:

1. **DX = 0**: front mic directly below the top mic. This is the single
   highest-value change. It restores left/right symmetry and removes the
   azimuth contamination.
2. **Maximise DY**: as much vertical separation as the box allows, target
   ≥45 mm (60 mm better). The owner margin scales with DY; the friend's does
   too, but more slowly.
3. **Flush ports** — no recessed tube on the front mic. A port tube is a
   candidate cause of the §5 excess and a variable phase delay.
4. **Measure all three axes** with calipers (x, y and z) before the next
   analysis, and re-run `tools/tdoa_instrument.py` with the new numbers.
5. Optional: a third mic (or a mic on the lanyard near the collarbone) would
   give a second baseline and true 2-D/3-D localization. Out of scope now.

Predicted effect (same source model as §4):

| geometry | owner | friend 0.3 m RIGHT | gap |
|---|---|---|---|
| **current** (−15, −29) | +85 µs | +92 µs | **−7 µs** |
| DX=0, DY=29 | +84 µs | +64 µs | +21 µs |
| DX=0, DY=45 | +131 µs | +100 µs | +31 µs |
| DX=0, DY=60 | +174 µs | +134 µs | +40 µs |

So even keeping the current 29 mm vertical spacing but removing the lateral
offset (~−7 µs → +21 µs) fixes the inversion. Increasing DY on top of that
buys roughly 10 µs of extra margin per 15 mm.

## 10. Measurements still needed (for the user)

Geometry is now **closed**: x, y and z are all known (z = 0, both ports on the
same plane, 5 mm inside the front face). What remains is *behavioural*, not
dimensional:

1. **Click calibration**: a key tap / clap directly above the top mic at
   ~30 cm in the worn position, ideally 5 taps. Settles §5.
2. Optional but valuable: the same click from the 0.3 m right and 0.3 m left
   positions, to confirm the left/right asymmetry of §4 on the real box.

## 11. Final field-test protocol

Prerequisites: v4 flashed, SD card in, serial log captured, and the
compensation settings above unchanged.

1. **Click calibration first** (5 taps above the top mic) — absolute anchor.
2. Worn, owner speaking alone, ~2 min → expect the session's owner cluster
   (field range so far **+76…+190 µs**, turn medians +124…+155).
3. Friend in front at 1.0 m → expect ≈+24 µs.
4. **Friend 0.3 m on the wearer's RIGHT** (the blind spot) — the decisive
   adversarial case. Expect ≈+92 µs by geometry, i.e. *possibly above the
   owner*. Record it even if it fails; that is the point.
5. Friend 0.3 m on the wearer's LEFT → expect ≈+36 µs.
6. Friend 0.6 m right and left → expect ≈+80 / +5 µs.
7. Owner turning the head toward the close friend (the REC_0009 46–48 s
   case) → known miss, confirm it is still the only one.
8. Room speaker / phone on a table → expect ≤ +30 µs.

Scoring: per turn, hand-labelled by ear, against the 78 % bar and the
session-adaptive threshold. A failure in step 4 is a **hardware** finding for
§9, not a firmware regression.
