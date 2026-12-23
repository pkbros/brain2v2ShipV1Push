# Pendant recorder (DOIT ESP32-S3 N8R2 + INMP441 + SPI SD module, 8 GB)

> Record everyone's audio to SD as WAV, chunk by silence gap, offload over
> WiFi when a chunk closes. Three stages, verify each before enabling the next.

## 0. Parts + wiring (bench = USB power)

Mic (same as before): VDD→3V3 (**never 5V**), GND→GND, SD→GPIO16, WS→GPIO17,
SCK→GPIO18, L/R→GND.

SD module (SPI, explicit pins): VCC→**5V-OUT solder pad** (≈4.7 V with USB
in — on this DOIT variant the side-pin 5V is INPUT-only at ~0.5 V; the OUT
pad is the USB rail, its IN pad ties to side 5VIN), GND→GND, SCK→GPIO12,
MISO→GPIO13, MOSI→GPIO11, CS→GPIO10. Card: **FAT32** (reformat if exFAT —
check in Windows properties).

```mermaid
flowchart LR
  subgraph MIC["INMP441"]
    MVDD["VDD"]
    MGND["GND"]
    MSD["SD"]
    MWS["WS"]
    MSCK["SCK"]
    MLR["L R"]
  end
  subgraph SDCARD["SD module"]
    SVCC["VCC"]
    SGND["GND"]
    SSCK["SCK"]
    SMISO["MISO"]
    SMOSI["MOSI"]
    SCS["CS"]
  end
  subgraph ESP["DOIT ESP32-S3 N8R2"]
    POUT["5V-OUT pad"]
    P3V3["3V3"]
    PGND["GND"]
    P16["GPIO16"]
    P17["GPIO17"]
    P18["GPIO18"]
    P12["GPIO12"]
    P13["GPIO13"]
    P11["GPIO11"]
    P10["GPIO10"]
    P7["GPIO7"]
    P14["GPIO14"]
    P15["GPIO15"]
    P9["GPIO9"]
  end
  subgraph BTN["Push button"]
    B1["leg 1"]
    B2["leg 2"]
  end
  subgraph RGB["RGB LED common-anode"]
    RC["common +"]
    RR["red -"]
    RG["green -"]
    RB["blue -"]
  end
  R_RED["225 ohm"]
  R_GRN["3x33 ohm"]
  R_BLU["3x33 ohm"]
  MVDD --- P3V3
  MGND --- PGND
  MSD --- P16
  MWS --- P17
  MSCK --- P18
  MLR --- PGND
  SVCC --- POUT
  SGND --- PGND
  SSCK --- P12
  SMISO --- P13
  SMOSI --- P11
  SCS --- P10
  B1 --- P7
  B2 --- PGND
  RC --- P3V3
  RR --- R_RED
  R_RED --- P14
  RG --- R_GRN
  R_GRN --- P15
  RB --- R_BLU
  R_BLU --- P9
```

## 1. Stage A — record to SD (no WiFi, no network)

Upload `pendant_rec.ino` (`UPLOAD_ENABLED` is 0). Serial at 115200 should print:

```
# ok: SD mounted.
# ambient floor=0.001023 silence threshold=0.004092
# rec open /PND_0001.wav
```

Talk, then pop the SD into the laptop (or leave it — stage C later). Verify:
`PND_*.wav` plays in VLC, duration matches wall time, size ≈ 32 KB per
second (16 kHz × 2 bytes). 8 GB ≈ 60+ hours. If files are silent/flat: mic
wiring (L/R→GND!) before anything else.

Size math (so nobody worries): 10–15 s is ~0.3–0.5 MB by construction.
The S3 never holds a file in RAM — it streams 256-sample chunks straight to
SD, so length is irrelevant to the board (the 10-min rotate only bounds
single files). Heavy lifting (transcription) happens server-side, where
hour-scale audio is routine. Longer files only cost upload seconds, which
gets measured in the battery stage. Loudness: record chain applies a
100 Hz biquad high-pass (removes rumble, handling thumps, 50 Hz mains hum —
neither the INMP441 nor the S3 I2S block has a built-in filter, so this is
it) + fixed ×4 gain (`REC_GAIN`); pendant high on chest, mic port facing
mouth. Loud claps crackling → set `REC_GAIN 2.0`.
`clips=` on close tells how often the limiter hit (want ~0 on speech).

## 2. Stage B — silence-gap chunking (same sketch, already on)

Talk 20 s, stay quiet 6+ s, talk again → expect `# rec closed` then a new
`# rec open /PND_0002_....wav`. One file per conversation cluster, exactly the
batch unit the server pipeline will ingest. Trigger logic (anti-chatter):
open needs ~300 ms of solid sound (spikes ignored); close needs 5 s below
HALF the open threshold (hangover — dips don't split speech); files under
1.5 s are silently discarded, never uploaded (no more 0-byte/blip uploads).
Closing uses a leaky bucket: quiet accrues credit, loud windows drain it at
2x, close at 5 s of credit — an isolated spike delays closing by its own
length instead of resetting the clock forever (the old stuck-open failure).
Watch `quiet=` on the heartbeat: climbing = closing soon, pinned near 0 =
something keeps making sound (or spikes, see below).
No trigger delay anymore: a 3 s PSRAM ring records continuously even while
idle, and every file opens with the ring drained oldest-first (`+3s
prebuffered` on the open line) — the ENTER gate's ~300 ms plus your reaction
time cost zero words. (Requires Tools > PSRAM: Enabled; without it the sketch
says so and records unbuffered.) A file may therefore start with up to 3 s of
pre-speech room — the server-side VAD trims it, and the context is a feature
for attribution, not a bug.
Detection hears the SAME filtered signal as the recording (rumble can't hold
files open anymore); boot starts idle, never recording. A `# stat` heartbeat
prints every 5 s (state, rms, threshold, bytes) — if it stops, the hang is
above the last printed line (upload prints begin/done around the 10 s
timeout, so hangs now fail loudly instead of silently).
Filenames carry `PND_<index>_<startmillis>.wav` (index unique per card,
duration = bytes/32000; wall clock arrives with the server sidecar later).
`werr=` counts failed SD writes (want 0 — nonzero means card/bus trouble).
Threshold auto-calibrates from
room tone at boot (3x floor, printed — detection runs pre-gain so room
meaning holds); noisy room → power-cycle in that room. Files chopping
mid-speech = threshold too high for the room (lower the 3.0 multiplier);
one endless file = too low. Safety
rotate at 10 min bounds file size; 5 s flush keeps files valid across power
loss. Tune `SILENCE_SEC` only after measuring, never by feel.

## 3. Stage C — WiFi offload (only after A+B verified)

Goal: every closed WAV flies to the laptop by itself; the SD keeps only
what failed to send. Three parts: receiver on laptop, secrets file, flag.

### 3.1 Start the receiver (laptop)

From the project folder, Serial Monitor closed (doesn't matter here, but keep
habits):

```powershell
.venv\Scripts\python.exe tools\recv_server.py
```

Leave it running. In a SECOND terminal, find your LAN IP:

```powershell
ipconfig
```

Look under your WiFi adapter for `IPv4 Address`, e.g. `192.168.1.50`.
Write it down — DHCP can change it on reboot; if uploads suddenly stop days
later, re-check this first (or set a static IP on the laptop).

### 3.2 Create secrets.h (where, what, how)

The ESP learns WiFi from a file that lives **next to the sketch**:

- Template: `firmware\pendant_rec\secrets.h.example` (committed, has fake values)
- You create: `firmware\pendant_rec\secrets.h` (same folder, real secrets —
  never share this file)

In Arduino IDE: open the `pendant_rec` sketch, click the `...` menu (top
right) → **New Tab** → name it `secrets.h` → paste this and fill YOUR values:

```cpp
#define WIFI_SSID "your_home_wifi_name"
#define WIFI_PASS "your_wifi_password"
#define SERVER_URL "http://192.168.1.50:8000/upload"
```

(`SERVER_URL` = the laptop IP from §3.1, port 8000 to match the receiver.)
Save (Ctrl+S). The sketch picks it up automatically via `#include "secrets.h"`
— no other file changes needed.

### 3.3 How the ESP joins WiFi (what actually happens)

On boot with uploads enabled, the sketch joins your router as a normal
2.4 GHz client (`WiFi.begin` → waits up to ~20 s), then idles the radio
until a file closes. Two hard rules:

- **2.4 GHz ONLY.** The S3 cannot see 5 GHz networks — pick your router's
  2.4 GHz SSID (often named `Home_2G` or similar). A 5 GHz SSID fails
  silently with `FAILED` on screen.
- **WPA2 home networks.** Phone hotspots work too (same 2.4 GHz rule);
  captive-portal hotel WiFi does not.

Serial at 115200 shows `# wifi connecting.................... ok` on success.

### 3.4 Enable uploads and verify end to end

1. In `pendant_rec.ino`, set `#define UPLOAD_ENABLED 1`, re-upload.
2. Talk → 6 s silence → talk. Each `# rec closed` queues the file
   (`# queued for upload ...`); it sends when the mic goes idle
   (`# upload begin ... -> 200`), so recording never fights the network for
   the SD card. Known MVP gap: the POST itself still blocks the loop for its
   duration (seconds) — speech starting mid-upload is missed. The designed
   fix (upload task on core 0 + SD mutex) waits for measured need.
3. Check: file appears in the project's `uploads/` folder, plays correctly,
   and the SD copy is **deleted** (server owns it now).
4. Failure is safe by design: WiFi down, wrong IP, receiver closed, or any
   non-200 (now printed with its text reason, e.g. connection refused) →
   file stays on SD and retries on the next idle. Nothing is ever lost.
   **`-> -1` means FAILED — nothing arrived anywhere.** The classic causes,
   in order: receiver not running, laptop IP changed, ESP and laptop on
   different networks (ESP 2.4 GHz vs laptop on 5 GHz band or office LAN —
   both must reach each other), Windows Firewall on port 8000.

### 3.5 Troubleshooting

- `FAILED (records to SD anyway)` → wrong SSID/password (recheck `secrets.h`
  for typos, exact case), 5 GHz SSID (switch to 2.4 GHz), router too far, or
  hotspot with captive portal.
- `# upload ... -> -1` / timeouts → laptop IP changed (re-check `ipconfig`),
  receiver not running, or Windows Firewall blocking port 8000 (allow
  `python.exe` when prompted, or test `http://<ip>:8000/` in a browser — it
  should answer with a file count).
- `-> 404` → wrong path in `SERVER_URL` (must end `/upload`).
- Uploads work but slowly → normal on first connect; a 2-minute chunk is
  ~4 MB, a few seconds on WiFi. Battery-life impact gets measured later.

## 6. Push button + RGB LED (wired now, actions later)

Button: one leg → **GPIO7**, other leg → **GND**. No resistor — firmware will
use the internal pull-up (`pinMode(7, INPUT_PULLUP)`), so idle reads HIGH and
a press reads LOW. GPIO7 is free in every sketch and is not a strapping pin,
so it never disturbs boot.

RGB LED (common-anode: one shared **+**, three **−** legs — verified against
your battery test): shared **+** → **3V3 directly**, each color leg → its own
resistor → GPIO. Logic is inverted: GPIO **LOW = on**, HIGH = off (off costs
nothing — no voltage difference, no current). Firmware must drive all three
HIGH first thing in setup (a floating pin glows/flickers; brief boot flash is
harmless cosmetics).

- **Red → 2×450 Ω in parallel (225 Ω) → GPIO14: recording indicator**
  (~6 mA max at any red Vf — safe by construction; spec §8 trust-signal).
- **Green → 3×33 Ω in series (99 Ω) → GPIO15: button status.**
- **Blue → 3×33 Ω in series (99 Ω) → GPIO9: spare** (upload/wifi status later).

Why 3×33 not 2×: green/blue forward voltage varies by LED type (2.1–3.2 V).
At 66 Ω a low-drop green pulls ~18 mA (too hot); at 99 Ω worst case is ~12 mA
and typical is a few mA. Start here; drop to 2×33 only if a color looks dim.
Never a single 33 Ω (up to ~36 mA worst case — pin damage territory).
Test each color BEFORE ESP wiring: common→3V3, color leg + resistor touched
to GND — lights = good. The 1.2k/1.45k/2.6k/7.8k resistors are useless for
LEDs here (≤1 mA, dark-room faint); save them.

## 7. Field trial (meetup) protocol — offline, no WiFi

Build with `#define UPLOAD_ENABLED 0` (radio fully off — boot prints no wifi
lines). Red LED = recording now (privacy signal); hold button >1 s =
pause/resume (`# PAUSED` / `# RESUMED`, bench-test this once before leaving).

### Power
USB power bank into the ESP USB port = same 5 V rail as bench, zero new
hardware. (Li-Po chain only if already built per §4; either way note which
source you used — this run measures draw.)

### Before leaving
1. Bench-test pause once (hold → `# PAUSED`, red off; hold → `# RESUMED`).
2. Confirm red LED lights on speech, dark in silence.
3. Confirm SD free space (8 GB ≈ 60 h — a meetup can't fill it).
4. At power-on, **write down wall-clock time** (phone clock, to the minute).
   File times are millis-since-boot; your note maps them to real time later.

### During
Wear pendant high on chest, mic port facing out (not into clothing). Talk
normally. Hold-button pause for anything private. Optionally jot clock times
of interesting conversations (maps to files later for analysis).

### After
Pull SD → copy all new `PND_*` files to `uploads/` (the ingestion inbox,
however they arrive). Report: wall-clock start, last file's startms + dur
(= total runtime → battery math), file count, red-LED behavior sanity.
Spot-listen 2–3 files: speech clear? chunks sensible? These files become the
test corpus for all future pipeline runs.

## 4. Battery + power (Li-Po 3.7 V design)

A single Li-Po cell swings 4.2 V (full) to ~3.0 V (empty). Nothing on this
board eats that directly and safely, so the chain is:

```
Li-Po cell -> TP4056 charger+PROTECTION board -> 5V boost (MT3608) -> 5V pin
```

- **TP4056 WITH protection** (longer board, DW01 chip — not the bare charger):
  handles USB charging + over-charge/over-discharge/short cutoff. Raw Li-Po
  with no protection is a fire risk — never skip this.
- **Boost MUST be MT3608 (adjustable, ~2 V input OK) or a fixed-5V module
  (SX1308/FP6291, USB-A output types) — NOT XL6009.** Measured: XL6009 fed
  3.7 V bottoms out at ~13 V out and needs ≥5 V in per datasheet, so it can
  never serve a single Li-Po (and ships set to 12 V+ — lethal to the ESP).
  Whatever boost you buy: power it from the battery FIRST, turn the pot to
  exactly **5.00 V** on the meter, and only then connect the ESP.
- **Charge current:** TP4056 default PROG 1.2 kΩ = 1 A — too hot for an
  800 mAh cell (1.25C). Swap PROG to ~2–3 kΩ (≈400–600 mA). Your battery's
  own PCM is a second protection layer on top — redundant, harmless.
- **No true power-path:** TP4056 charges battery+load as one, so with the ESP
  connected it may never terminate (holds 4.2 V). Fix: SPST switch between
  OUT+ and boost input, OPEN while charging (ESP off while charging). Never
  switch the B+/B− battery side. Never USB + boost-5V into the board at once.
- **Stability:** 470–1000 µF capacitor across the 5V output — ESP32 WiFi
  bursts hit 300–500 mA and the cap stops brownout resets.
- **Why not Li-Po straight to 3V3:** 4.2 V full exceeds the ESP32-S3 3.6 V
  absolute max (fries it), cheap LDOs quit early as the cell sags (wastes
  capacity), and the SD module's regulator browns out without headroom.
- **Budget (measure, don't assume):** ESP record-active ~100–250 mA + SD write
  spikes + WiFi bursts on upload. A 1000 mAh cell should give ~4–6 h
  recording; the battery-life measurement run will confirm. Bench stays on
  USB until A–C verify.

### 4.1 Bottom-board bring-up (battery power for the first time)

Order matters — each step proves the next one safe. USB unplugged throughout
until P4. Power down before touching any joint (house rule by now). Boost =
MT3608/fixed-5V (never XL6009 on a single cell — see §4).

- **P0 visual:** no solder bridges on charger/boost pads, battery B+/B−
  polarity right (red→B+, black→B−), cell flat (not swollen), protection
  chip present on the charger board.
- **P1 cell alone:** meter across B+/B−, expect 3.0–4.2 V. Below 3.0 V:
  charge first via the charger USB, do not load a depleted cell.
- **P2 charger alone:** USB into TP4056, battery connected. LEDs: red =
  charging, blue/green = full (varies by board). Meter OUT+/OUT− follows
  the cell (~3–4.2 V).
- **P3 boost alone (ESP NOT connected):** IN+ from charger OUT+, IN− to
  common GND. Turn the pot to read **5.00 V** on OUT, then verify a second
  time. The pot is multiturn — tiny moves, count them; the wrong direction
  climbs past 30 V and that kills the ESP instantly with no second chance.
  Re-verify 5.00 V after ANY pot touch, every time, no exceptions.
- **P4 first power:** boost OUT (verified 5.00 V) → ESP 5V pin, GND to the
  star point, USB unplugged. Watch serial: boot, `# ok: SD mounted`,
  record. Any heat/smell/smoke → pull the battery lead immediately, then
  inspect.
- **P5 measurements (the actual battery stage):** (1) record-hours: start a
  timer, let it record until cutoff, note hours + file count; (2) upload
  behavior on battery: force a close/upload cycle, watch for resets mid-POST
  (brownout = boost current limit or thin power wires — shorten/thicken);
  (3) recharge: TP4056 USB, red→full LED, time it. Report all three numbers
  — they size the product battery.

## 5. Troubleshooting

- `# halted: no SD` → VCC on the 5V-OUT pad (not the side 5V pin — input-only
  on this variant)? CS→10 seated? SCK/MISO/MOSI order (12/13/11 — same-name
  to same-name)? Card FAT32 (not exFAT)? Try another card, shorter wires,
  reseat every jumper. `sd_test.ino` isolates card/bus from mic code.
- `# halted: i2s init` → mic table (§0), L/R→GND first suspect.
- WAV plays at wrong speed → INMP441 clock issue (reseat SCK/WS); size check
  (32 KB/s) distinguishes empty vs slow files.
- Upload `-> -1` / timeouts → laptop IP changed (DHCP!) — set a static IP or
  re-check `ipconfig`; receiver running?
