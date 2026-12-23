# Meetup field recorder (DOIT ESP32-S3 N8R2 — meetup/data-collection build)

> Fork of `../pendant_rec/` (VAD chunking, prebuffer, WAV, upload-queue all
> inherited unchanged). ADDS: BLE wall-time sync, double-press pause / hold
> force-record, full LED state machine, `FRC_` forced files + per-file sidecar
> JSON. Pendant_rec stays frozen; all meetup work happens here.

## 0. Wiring — identical to pendant_rec

Mic 16/17/18, SD SPI 12/13/11/10 (module VCC→5V-OUT pad), button 7→GND,
RGB common-anode R14/G15/B9 with the same resistors. Full table + diagram:
`../pendant_rec/README.md` §0. No new pins. `UPLOAD_ENABLED` defaults to 0
(offline field build); enabling it needs `secrets.h` copied into this folder.

## 1. BLE wall time (contract: `phone_app_spec.md`)

Phone connects hourly (plus on demand), writes 8-byte LE Unix-millis epoch,
disconnects. Firmware keeps `wall = epoch + (millis − anchor)`; sidecars
carry `wall_start_ms` (null until first sync — notebook fallback still works).
Serial confirms: `# ble time synced <epoch-secs>`.

## 2. Gestures (precedence: paused beats everything)
- **Double-press** (<400 ms gap): pause / continue. Pause closes any open
  file, kills VAD, dark LED. Continue re-arms.
- **Hold ≥1 s**: force-record toggle. Opens `FRC_` file immediately (re-cuts
  an open auto file so the mode label stays true), never auto-closes, blue
  1 s blink. Hold again: closes, back to VAD.
- **Hold while paused**: resumes to normal (never jumps to force).

## 3. LED states (base priority + one-shot confirmations)

| Situation | LEDs |
|---|---|
| Fresh boot, never connected (≤120 s) | red-blue alternate (pairing mode) |
| BLE connected | double-blue one-shot, then base state |
| Auto recording starts / stops | double red blink (100 ms), then dark |
| Force recording | blue 1 s blink |
| Idle / paused | dark |
| Pause confirm | red ×3 one-shot |
| Continue confirm | green ×3 one-shot |

One-shots always return to base. Brief boot flash is harmless cosmetics.

## 4. Files

- Auto: `/PND_<index>_<startms>.wav` + same-basename `.json` sidecar.
- Forced: `/FRC_<index>_<startms>.wav` + sidecar. Shared index counter.
- Sidecar: `{"file","mode":"auto"/"forced","wall_start_ms":<epoch>|null,
  "dur_s","bytes","clips","speech_pct"}` (`speech_pct` = % of vote windows
  inside the file that voted speech — future transmit gate + VAD audit trail).
- Files <1.5 s are discarded with no sidecar, as before.

## 4c. Capture mode: continuous default (VAD-gated legacy)

`CONTINUOUS_MODE 1` **(default since field trial 2026-10-06 — VAD-gating
failed in a loud venue, see TRACKER forensics):** files rotate every 5 min or
after 30 s quiet; all segmentation/filtering happens in the Gemini
post-pass, where actual models live. `CONTINUOUS_MODE 0`: legacy VAD-gated
mode (vote machine, leaky-bucket close, blip-discard) — quiet rooms only.
Note the architecture split either way: capture
decisions are local and cheap; transmit decisions (which files are worth
radio + server minutes) consult per-file `speech_pct` — the device earns its
place deciding what's worth *sending*, not by being a fancy microphone.

## 4b. Detector: sub-band voting (WebRTC front-end philosophy)

Broadband RMS cannot tell fan (low-band energy only) from voice (energy
across bands) — so each of 3 bands (100–500 / 500–2000 / 2000–4000 Hz,
biquad bandpass) tracks its OWN noise floor with asymmetric drift (fast up,
slow down, quiet-gated, plus an upward micro-leak that makes trigger
deadlock impossible). A 96 ms window votes speech only if ≥2 bands exceed
2x their floors AND zero-crossing rate looks voiced (rejects thumps/tones).
ENTER needs 2 consecutive votes (~200 ms); close accrues 96 ms per quiet
vote, drains 192 per loud vote, closes at 5 s. This is the front half of
WebRTC VAD's idea (per-band adaptive noise + vote); its GMM backend is
deliberately NOT ported — phase 2 if this underperforms. ESP-SR VADNet
(neural, needs ESP-IDF build, not Arduino) is phase 3. Heartbeat shows
`v=` (last vote) and `b=` (per-band energy ÷ floor, low/mid/high): speech
reads v=1 with mid/high well above 2x; fan reads v=0 with low-band-only
elevation.

## 5. Bench matrix (all must pass before the meetup)

1. Fresh boot → red-blue blink; phone/app epoch write → double-blue +
   `# ble time synced`; sidecar of next file carries wall time.
2. Double-press → `# PAUSED` + red ×3 + dark; double-press → `# RESUMED` +
   green ×3. Pause mid-file closes it.
3. Hold 1 s → `# FORCED` + blue blink + `FRC_` file; speak through silence
   (no auto-close); hold → close + back to VAD.
4. Hold while paused → resumes to normal (not force).
5. Phone killed mid-session → recording continues, `# ble disconnected`,
   re-advertises; next hourly sync recovers alone.
6. Power-cycle → files continue numbering; wall time restores from NVS
   (`# time restored from NVS`) unless never synced (then notebook fallback).
7. BLE stress (postmortem test): connect, read status ×20 rapidly, write
   epoch, pull files — no reboot, no `task_wdt` abort. Callbacks never touch
   SD/Serial/LED-heavy work (copy-and-flag only); status file-count is
   cached, refreshed on boot + every kept close. Wall time persists in NVS
   (`# time restored from NVS` on boot; error = reboot downtime only).
