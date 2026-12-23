# Brain2 v2 — operator manual

> What the system does **today**, how to run it, and what it cannot do yet.
> Spec: `brain2v2.md`. State of the project: `TRACKER.md`.
> Last verified: 2026-10-20 (firmware v4 compile, pipeline run on Vertex).
> Server start/stop: §9. Auto-start at Windows boot was **disabled on 2026-11-05**.

---

## 0. What works right now

| Works | Does not work yet |
|---|---|
| Record 48 kHz stereo audio + TDoA telemetry to SD | Upload from the pendant (current build is card-pull) |
| Split into files on silence gaps | Memory stores (tasks/memories persisted with lifecycle) |
| VAD → merge → transcribe (Gemini 3.8-flash) | The assistant ("what do I need to do before Friday?") |
| Owner/other attribution with provenance | Battery pack (specified, not built) |
| Signal proposals (task/memory/followup/review) confirmed by an arbiter | Two-week field trial |

The pipeline stops at `*.conv.json` + confirmed signals. There is **no store
and no question-answering** yet — that is Phase 3/4 in `brain2v2.md` §10.

---

## 1. Repo map

```
firmware/dual_mic_rec_v4/   current pendant firmware (flash this one)
firmware/stress_rec/        field-proven recorder/uploader (card + WiFi path)
tools/                      the whole pipeline (Python, run from repo root)
captures/                   field recordings + sidecars
SD_Recordings/              pipeline outputs, one folder per run
docs/archive/               superseded specs (history only)
Design/                     enclosure design notes — READ-ONLY, do not edit
```

Ground rules, enforced everywhere:

1. **Never gate audio by loudness.** Noise may pass; speech must never be
   dropped.
2. **Never delete a recording or a turn** because a model disliked it. Label
   it `needs_review`.
3. **Every LLM prompt carries the recording date/time** and the sleep-day
   rule: the day ends at sleep; after midnight still belongs to the previous
   day until sleep.
4. **Ear beats benchmark.** The owner's ear review is ground truth for model
   choices and for labels.

---

## 2. One-time setup

### Python side

```powershell
cd D:\projects\brain2v2
# venv already exists; if rebuilding:
uv venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# the pipeline's VAD is Silero and it is NOT in requirements.txt (it pulls torch):
.\.venv\Scripts\python.exe -m pip install silero-vad
```

### After a laptop reset (2026-10-21 checklist)

```powershell
# 1. deps
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install silero-vad
# 2. GCP ADC (the reset kills it)
gcloud auth application-default login
# 3. verify Vertex actually answers (costs one tiny call)
.\.venv\Scripts\python.exe tools\channel_experiment.py captures\field_20261021\REC_0008_2657.wav --check
# 4. the pipeline's own VAD must NOT be WebRTC in noise - it saturates
.\.venv\Scripts\python.exe tools\silero_slice.py captures\field_20261021\REC_0008_2657.mix.wav
```

### `.env` (repo root, git-ignored)

```ini
BRAIN2_BACKEND=vertex
BRAIN2_GCP_PROJECT=<your-project>
BRAIN2_GCP_LOCATION=global
BRAIN2_GEMINI_MODEL=gemini-3.8-flash
```

Vertex needs the Cloud SDK + ADC once:

```powershell
gcloud auth login
gcloud config set project <your-project>
gcloud auth application-default login
```

`BRAIN2_BACKEND=aistudio` still exists but needs `GEMINI_API_KEY` and a funded
key; Vertex is what the project uses. **Use `global`** — regional endpoints
404 on 3.x.

### ESP32 side

- Arduino IDE 2.x with **esp32 by Espressif 3.3.12** (pin it).
- Board: **ESP32S3 Dev Module** (DOIT ESP32-S3 **N8R2** = 8 MB flash +
  **2 MB QSPI** PSRAM).
- PSRAM **QSPI** (`PSRAM=enabled`). **Do not use `PSRAM=opi`**: on the N8R2
  that leaves `psramFound()==0` and the 1 MB writer ring cannot be allocated
  (the firmware halts with 3 red blinks).
- USB CDC On Boot **Disabled** (`CDCOnBoot=default`) so the log comes out of
  the **CH343 "COM" port** (the one used for uploading). With CDC *Enabled*
  the sketch's `Serial` moves to the native USB port and COM stays silent.
- Flash **8 MB**, CPU 240 MHz.

---

## 3. Flash and record (pendant v4)

### Build

```powershell
& "C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe" `
  compile --fqbn esp32:esp32:esp32s3:CDCOnBoot=default,PSRAM=enabled,FlashSize=8M `
  --warnings all firmware\dual_mic_rec_v4
```

Expected: ~403 500 B flash (30 %), ~92 400 B RAM (28 %).

### Upload

```powershell
& "C:\Program Files\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe" `
  upload -p COM7 --fqbn esp32:esp32:esp32s3:CDCOnBoot=default,PSRAM=enabled,FlashSize=8M `
  firmware\dual_mic_rec_v4
```

Replace `COM7` with the port shown by Device Manager. Close the IDE serial
monitor before uploading.

### Boot banner (what "healthy" looks like)

```
# ports: front(-15,-29,0)mm vs top=origin -> baseline 32.6mm, tilt 27.3deg
# max_lag=95.2us (+-4.57 samples)  search=+-12 samples (+-250 us)
# band=300-2000Hz abs_thr=100us rel=0.62 (empirical, not geometric)
# ok: SD mounted (SPI 20000000 Hz)
# ok: async SD writer on core 0, ring 1024 kB (5.3 s)
# ambient_front=0.0xxxxx ok
# ambient_top=0.0xxxxx ok
# ok: BOTH mics alive
# rec open /REC_0001_1234.wav
# health wall=5s audio=5.0s ring=9600B drop=0 lost=0 csv_drop=0 short=0
```

If either ambient line says `SILENT!`, stop — one mic is not wired.

The `# health` line every 5 s is the recorder's own speedometer. Healthy:
`audio` tracks `wall`, `drop=0`, `short=0`. If `audio` falls behind or `drop`
climbs, the card is not keeping up and the file will have missing audio.

### LED and button

| Signal | Meaning |
|---|---|
| Red slow pulse (150 ms / 2 s) | alive and recording |
| Red **fast tick** (80 ms / 1 s) | a card write failed — audio is being lost; stop and replace the card |
| Green | current turn looks like the owner (hint) |
| Blue | current turn looks like someone else (hint) |
| Hold/release button | stop recording; press again to start |
| 3 red blinks, then LED off | writer drained + files closed — **safe to power off** |
| 2 green blinks | recording started (button toggle; no power cycle needed) |

The device auto-records on power-up and survives reboots (it repairs the last
WAV header on boot). It never stops on its own.

### Files on the card

`REC_0001_1234.wav` (48 kHz, 16-bit stereo; **left = front mic, right = top
mic**) + `REC_0001_1234.csv` (per-frame and per-turn telemetry). Pull the pair.

48 kHz stereo is ~11 MB/min. A 5-minute test is ~55 MB.

**Stopping before you pull the card is mandatory.** The device records
continuously; pulling the card while powered destroyed an entire card's root
directory on 2026-10-20. Short-press the button, wait for **3 red blinks +
LED off** (`# SAFE TO POWER OFF` on serial), power off, then remove it. The
forensics (fill-pattern directory entries, `0x20422042` sizes) point at the
card controller losing its mapping, which is what a power cut during a
program/erase cycle can do. Full rule + card pre-flight:
`firmware/dual_mic_rec_v4/README.md`.

Verify a card before trusting it (empty card; fills it, then deletes its own
files, cache-bypassing read-back — the h2testw test, scripted):

```powershell
.\.venv\Scripts\python.exe tools\card_test.py G:           # whole card
.\.venv\Scripts\python.exe tools\card_test.py G: --mb 512  # quick
```

---

## 4. Field-test checklist (dual-mic)

Do this in one sitting, one file per condition if possible. Label by ear
immediately — labels are ground truth.

1. **Click calibration (do this first).** Worn, tap a key or clap 5× ~30 cm
   directly above the top mic. Expected: roughly +85…+95 µs. If it reads
   +140…+150, tell the project — it changes the model (`DESIGN.md` §5).
2. Owner speaking alone, 2 min.
3. Friend at 1.0 m in front, 1 min.
4. **Friend 0.3 m on the wearer's RIGHT, 1 min — the decisive case.** This is
   the known blind side; a failure here is a hardware finding.
5. Friend 0.3 m on the LEFT, 1 min.
6. Friend 0.6 m right and left, 1 min each.
7. Owner turning the head toward a close friend (known miss).
8. Room speaker / phone on a table.
9. **Rotated hang:** repeat 2–5 with the pendant rolled ~27° (top edge toward
   the left shoulder) so the ports are vertically aligned.

Then score offline:

```powershell
.\.venv\Scripts\python.exe tools\tdoa_fwsim.py captures\field_<date>
```

---

## 5. Run the pipeline

All commands from the repo root. Inputs are the card files.

```powershell
# 1. speech detection (recall-first, energy gate OFF by policy)
.\.venv\Scripts\python.exe tools\silero_slice.py captures\field_<date>\REC_0001_1234.wav

# 2. split into conversations by >10 s silence (optional but recommended)
.\.venv\Scripts\python.exe tools\sessions.py captures\field_<date>\REC_0001_1234.silero.json

# 3. concatenate kept speech into one conversation file
.\.venv\Scripts\python.exe tools\merge_clips.py captures\field_<date>\REC_0001_1234.silero.json

# 4. transcribe (Gemini; spends credits)
.\.venv\Scripts\python.exe tools\gemini_ingest.py captures\field_<date>\REC_0001_1234.merged.wav

# 5. voiceprint clusters (local; can take minutes)
.\.venv\Scripts\python.exe tools\owner_map.py captures\field_<date>\REC_0001_1234.merged.gemini.json

# 6. arbiter: owner/other + signal confirm/drop (spends credits)
.\.venv\Scripts\python.exe tools\arbiter.py captures\field_<date>\REC_0001_1234.merged.gemini.json
```

Outputs, in order:

```
REC_0001_1234.silero.json          speech spans + wall clock
REC_0001_1234.silero.sessions.json conversations by silence
REC_0001_1234.merged.wav/.json     speech-only audio + offset map
REC_0001_1234.merged.gemini.json   transcript + summary (+ proposed signals)
REC_0001_1234.merged.gemini.ownermap.json   voice clusters
REC_0001_1234.merged.gemini.conv.json       FINAL conversation file (provenance)
REC_0001_1234.merged.gemini.arbiter.raw.json decisions only (debug)
```

`*.conv.json` is the product artifact: every segment has `speaker`, times,
text, `abs_start_ms`, `decided_by`, `confidence`.

### Retry behaviour

429/503 are retried at 60/180/600 s in both the transcriber and the arbiter. A
failed call prints "nothing spent" and exits non-zero — rerun later.

---

## 6. Env knobs (defaults are the measured winners)

| Variable | Default | Meaning |
|---|---|---|
| `BRAIN2_BACKEND` | `aistudio` | set `vertex` in this repo |
| `BRAIN2_GCP_LOCATION` | `global` | must be global for 3.x |
| `BRAIN2_GEMINI_MODEL` | `gemini-3.8-flash` | ear-selected |
| `BRAIN2_SILERO_THRESH` / `_EXIT` / `_LOW` | 0.5 / 0.2 | hysteresis in/out |
| `BRAIN2_ENERGY_FLOOR` | **0.0** | loudness gate — leave at 0 |
| `BRAIN2_MIN_SILENCE_MS` | 500 | merge speech gaps |
| `BRAIN2_MIN_SPEECH_MS` | 250 | drop blips |
| `BRAIN2_NCLUSTER` / `BRAIN2_ANCHOR_MARGIN` | 2 / 0.05 | owner_map |

---

## 7. Scoring and hand labels

Labels are JSON keyed by audio time, produced by ear in Audacity:

```json
{"REC_0009_2554.wav": [[0, 29, "owner"], [29, 39, "friend_front"]]}
```

- `tools/tdoa_final.py` — kill-test scorecard (TDoA vs hand labels).
- `tools/tdoa_fwsim.py` — exact firmware algorithm on a capture folder.
- `tools/tdoa_decide.py` — replays the firmware's owner decision offline from a
  telemetry CSV. `--score <base>.frames.csv` grades it against your hand
  marks, `--truth owner|other` when the truth is known by construction. Writes
  `.decisions.csv` and an Audacity label track, so you can hear what the
  device decided without re-recording.
- `tools/tdoa_instrument.py` — proves the estimator itself against known
  delays, and prints the geometry table. Run this before trusting any number.
- `--tags <manual.json>` on `owner_map.py` / `arbiter.py` scores them.

### Frame-by-frame marking (the fast way to find where it went wrong)

For a fresh recording set, generate a 50 ms answer key and listen against it:

```powershell
.\.venv\Scripts\python.exe tools\frame_review.py captures\field_20261020
```

That writes, per recording:

| file | what it is |
|---|---|
| `REC_*.frames.csv` | one row per 50 ms; `wrong` prefilled 0 |
| `REC_*.pred_labels.txt` | combined Audacity label track (OWNER + OTHER) |
| `REC_*.owner_labels.txt` | OWNER only — import as its own track |
| `REC_*.other_labels.txt` | OTHER only — import as its own track |
| `REC_*.turns.txt` | turn map: start, end, pred, frames, lag p50 |
| `REC_*.spans.json` | same spans for scripts |

Open the WAV in Audacity, `File > Import > Labels`, pick the
`*.pred_labels.txt` (combined). For separate colours import
`*.owner_labels.txt` and `*.other_labels.txt` as two tracks; `*.turns.txt`
lists every turn with its start/end/pred/lag so you can jump straight to it.
Mark only the **decided** frames (`pred` = owner/other);
`pred=none` is a coverage gap, not an error.

Then either edit `wrong` (0 → 1) in the CSV, or pass the bad spans:

```powershell
.\.venv\Scripts\python.exe tools\frame_score.py captures\field_20261020\REC_0003_2543.frames.csv --mark 11.3-12.5,13.4-13.95 --apply
.\.venv\Scripts\python.exe tools\frame_score.py captures\field_20261020\REC_0003_2543.frames.csv
```

The score reports failure % over decided frames, coverage, per-turn errors,
contiguous wrong spans (plus an Audacity label file), and a **static-threshold
sweep**: for each candidate `lag_us` cutoff it recomputes every decided frame,
so "reduce the cone" becomes a measured number instead of a guess. Note the
sweep only covers frames the device decided — a stricter cone also lowers
coverage, which is printed separately.

Two columns in the key are there to keep you honest:

- `splice=1` — the audio at that point is discontinuous (a chunk was dropped
  by the recorder). Do not judge the device on a frame you cannot hear.
- `no_audio=1` — the frame was logged but its audio never reached the WAV.
  It is excluded from marking and from the score.

**A stage that fails its bar ships nothing as a decider** — it may only ship
as a logged witness with its accuracy written next to it.

---

## 8. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `halted: no SD` | card not FAT32, not seated, or SPI wiring (12/13/11/10) |
| `ambient_* SILENT!` | that mic's L/R pin: front → GND, top → 3V3; check 3V3 and SCK/WS |
| WAV unplayable / 0 bytes | power was cut mid-write; boot repair patches the last file on next boot |
| `# health` shows `audio` < `wall` or `drop` > 0 | card too slow; replace it (or the recording has gaps — `frame_review.py` marks them) |
| Card shows garbage names / no `REC_*` files | FAT root destroyed (pulled while recording, or failing card). Files already copied to `captures/` are safe; format + `h2testw` the card, replace it if the test fails |
| CSV has no T rows | speech shorter than 200 ms, or the file rotated before 300 ms of silence |
| `backend busy (429/503)` | normal on shared tiers; wait for the retry ladder |
| Vertex `404 model not found` | `BRAIN2_GCP_LOCATION` is not `global` |
| `gcloud: command not found` | Cloud SDK missing (PC reset); reinstall + ADC login |
| Lags all ~0 µs | one mic dead, or channels swapped (front must be the LEFT slot) |
| Lags pinned at ±250 µs | electrical/clock problem, not acoustics — re-seat the mics |

---

## 9. Brain2 ShipV1 server — manual start on this laptop

The local API server and the permanent tunnel are **no longer started
automatically at Windows boot** (the `Startup\Brain2.lnk` shortcut was removed
on 2026-11-05 and kept at `ShipV1\.runtime\startup_disabled\Brain2.lnk`).
Start them by hand whenever you want the pendant → phone → laptop → MCP loop
live. Nothing is started for you in the background.

### 9.1 Start the local API server (window 1)

```powershell
cd D:\projects\brain2v2\ShipV1
..\.venv\Scripts\python.exe -B main.py serve --host 127.0.0.1 --port 8765
```

- Keep the window open. `Ctrl+C` stops it. It is pure standard library —
  no extra dependencies, no cloud calls at startup.
- Default bind is `127.0.0.1`, so the phone reaches it **through the tunnel**,
  not over LAN. Use `--host 0.0.0.0` only for a direct same-Wi-Fi test.
- Runtime root is `ShipV1\.runtime\` (SQLite `brain2.db`, `ingest_chunks\`).
  Override with `SHIPV1_RUNTIME` if needed. The phone keeps its own
  `pending_chunks\` queue; it is not on this laptop.

### 9.2 Start the Cloudflare tunnel (window 2)

```powershell
& "C:\Program Files (x86)\cloudflared\cloudflared.exe" tunnel run brain2
```

Routes `https://brain2.mind2.xyz` → `http://127.0.0.1:8765`. Tunnel `brain2`
(`f8432da9-bbaf-408c-9077-f581c9857ad7`), config in
`C:\Users\pkbros\.cloudflared\config.yml`. The APK's default URL is already
locked to `https://brain2.mind2.xyz`, so the phone needs no change.

### 9.3 Or both at once

```powershell
cd D:\projects\brain2v2\ShipV1
.\start_brain2.bat
```

That batch file only opens two minimised windows (server, 5 s wait, tunnel).
It is **not** run at boot anymore; it is the same as doing 9.1 + 9.2 by hand.

### 9.4 Verify before recording

```powershell
curl.exe http://127.0.0.1:8765/api/v1/status
curl.exe https://brain2.mind2.xyz/api/v1/status
```

Both must return the same JSON counts (`recording`, `session`, `segment`,
`review`, `memory_stores`).

| Result | Meaning |
|---|---|
| local OK + public OK | loop is live; phone can upload |
| local OK, public fails | tunnel down — start 9.2, or check `cloudflared` login |
| local fails | server not running, or port 8765 already taken |

Port check if the server will not bind:

```powershell
Get-NetTCPConnection -LocalPort 8765 -State Listen | Select-Object OwningProcess
```

### 9.5 Stop

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='cloudflared.exe'" |
  Select-Object ProcessId, Name, CommandLine      # look first
```

then `Stop-Process -Id <pid>` for the server and the tunnel (or just close the
two windows). Do not blind-kill every `python.exe` — the MCP server, editors
and other projects also use it.

### 9.6 Re-enable auto-start later (optional)

```powershell
$s = New-Object -ComObject WScript.Shell
$l = $s.CreateShortcut("$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\Brain2.lnk")
$l.TargetPath = "D:\projects\brain2v2\ShipV1\start_brain2.bat"
$l.WorkingDirectory = "D:\projects\brain2v2\ShipV1"
$l.WindowStyle = 7
$l.Save()
```

### 9.7 Phone side

APK: `ShipV1\android_app\app\build\outputs\apk\debug\app-debug.apk`. Phone
hotspot on, app open → it drains `pending_chunks\` to the server and keeps
retrying offline chunks. Close the app and uploads stop.

### 9.8 MCP

Registered in `ShipV1\opencode.json` as a local stdio server
(`main.py mcp`, read-only, no cloud calls). It reads the same SQLite database
directly, so it works **even with the HTTP server stopped** — the server is
only needed for phone ingest and clip playback.

## 10. Housekeeping

- Read `TRACKER.md` first in every session, update it before finishing.
- `Design/` is read-only. Do not edit it.
- Old specs and context dumps are **history**; when they disagree with
  `TRACKER.md` + this manual, they lose.
- Anything you learn from a failed test goes into `TRACKER.md` with the
  measurement, not just the conclusion.
