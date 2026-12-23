# stress_rec v2 — record-only + concurrent upload

> Minimal pendant build. NO VAD, NO gating, NO BLE, NO phone. Records
> everything to SD; a core-0 task uploads closed files WHILE recording
> continues. `meetup_rec` stays frozen.

## Behavior (v2)

- **Boot** → SD mount → I2S start → boot-repair → recording starts
  immediately + uploader task starts on core 0.
- **Red LED slow pulse (150 ms every 2 s) = ALIVE + RECORDING.** If the
  pulse stops, the box is dead. Watch the LED, not serial: on USB, serial
  is powered by the laptop and can look alive while the battery path is
  dead — the LED cannot lie about the MCU running.
- **Chunking (boundaries only — never gates recording):** 15 s below RMS
  0.015 in a file older than 60 s → seamless next file. 1 h hard cap.
  A wrong cut costs one extra file, never audio (server re-joins by wall
  clock; cross-file sessions are a server job).
- **Single button press** (debounced): toggles record/stop. Stopping only
  closes the file — uploads run continuously regardless (red ×3 confirms).
- **Files:** `/REC_<index>_<bootms>.wav` + same-basename `.json` sidecar
  (`mode:"raw"`, wall or null, dur_s, bytes, clips).
- **Concurrent upload:** oldest closed file first (never the open one), WAV
  then sidecar, 8 KB slices with yields (mic starves ≤50 ms), `200` deletes.
  Heartbeat shows `queued=N`, `up=0/1`.

## LED alphabet (the whole display — learn it once)

State is encoded as color × rhythm. Periodic pulses = liveness (the box is
in this state right now); counted blinks = events (something just happened).

| Signal | Meaning |
|---|---|
| Red slow pulse (150 ms / 2 s) | RECORDING, alive |
| Red pulse + green 100 ms flicker | RECORDING + UPLOADING concurrently |
| Red ×3 | clean stop confirmed |
| Green 500 ms blink | idle + draining backlog |
| Blue 500 ms blink | idle + dialing WiFi (associated? not yet) |
| Dark, no pulse | dead (battery) or idle + card clean |
| Solid red, no blink | FATAL halt (no SD / no I2S / SD full) |

Rule of thumb: **slow red = happy recording; green riding on it = files
leaving; blue = radio talking; dark = look at what blinked last.**
(Retired: hello-probe blues — path proven in v1, radio is always-on now.)

## Power-cut survival

1. Every 10 s the WAV header lengths are rewritten **in place** + flushed.
2. Every 60 s the file is **closed and reopened** (strongest FAT commit;
   ~50–100 ms declared gap/min).
3. **Handles are `r+`, never append-mode** (root cause 2026-10-08: append
   handles silently redirected header patches to EOF → 54 s header on a
   262 s file). Appends are explicit seeks to end.
4. **Boot-repair** patches orphaned headers, drops 0-byte stubs.
   PC fallback: `tools/fix_wav.py`.

## Concurrency contract (read before "optimizing")
- SDFat is NOT thread-safe: every SD access on either core takes the
  recursive mutex (closeRec nests checkpoint + sidecar safely).
- Loop blocks on it for milliseconds max (task yields between 8 KB slices);
  I2S DMA absorbs the stalls.
- Known RF side effect: TX bursts can tick the mic (~17 clipped samples
  seen in v1 probes) — milliseconds per upload, accepted, never corruption.
- Rail risk: radio TX (~400 mA) on top of recording load — bulk cap should
  hold; the field decides. Watch for brownout reboots on first concurrent runs.
- 12 KB uploader stack is load-bearing (mbedTLS handshake). Don't shrink it.
- Shared state (wavName/queuedFiles/time vars) is read cross-core with
  benign races by design: worst case uploads a just-closed file (safe) or
  defers one sweep. Display counters may be off by one; no logic depends
  on them.
- SD open failures NEVER halt on first try (field 2026-10-10: transient
  glitch under concurrent TX+write): remount + retry ×3, halt (solid red)
  only if the card is truly dead. A halted box with an open socket wedged
  the old single-threaded server — both ends fixed.
- Measured RF side effect (v2 field): sustained TX ticks the mic
  (~5k clipped samples ≈ 0.3 s per 20 s upload window) — milliseconds of
  ticks, accepted, never corruption.

## Retry policy (task-owned now, same numbers)

Retries forever, deletes nothing until 200: dial fails → 60 s; POST fails
(refused/timeout) → file kept → 30 s. Server 500/short bodies re-sent whole.

## v2 test protocol

1. Restart ngrok, update `SERVER_URL` in `secrets.h`, flash.
2. Boot on battery: red pulse + `# rec open` + `# upload target https://...`.
3. Stay silent 20 s mid-record → expect `# rec closed (gap)` + new open.
4. Talk through an hour mark (or wait) → `# rec closed (rotate-1h)`.
5. With hotspot on: red pulse + green flicker during uploads, `# upload ...
   -> 200` lines, receiver console shows `saved ...wav`.
6. Kill-switch mid-record → reboot → `# repair ... patched` → file plays
   minus ≤60 s tail.

## Server via ngrok

1. Laptop: `.venv\Scripts\python.exe tools\recv_server.py` (listens :8000).
2. Laptop: `ngrok http 8000` → `https://<id>.ngrok-free.app` URL.
3. In `firmware/stress_rec/secrets.h`: `SERVER_URL` =
   `https://<id>.ngrok-free.app/upload` (parsed at boot; https via
   insecure TLS — fingerprinting is future work).
4. URL changes every ngrok restart → update + reflash each time.

## Build

Board: DOIT ESP32-S3 N8R2, core 3.3.12, Arduino IDE. PSRAM irrelevant.
`secrets.h` in this folder (`WIFI_SSID`/`WIFI_PASS`/`SERVER_URL`).
