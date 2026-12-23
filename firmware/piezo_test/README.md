# Piezo collar test (DOIT ESP32-S3 N8R2 + 27mm disc, no mic yet)

> Same question as the MPU test, better ear: does YOUR voice shake the
> collarbone spot loudly while silence/partner/walk stay flat — now measured
> through a vibration sensor instead of a motion sensor. 15 minutes + logger.

## 0. Parts (besides ESP + disc)

| Part | Value | Why |
|---|---|---|
| Resistor ×2 | **1 MΩ** — 4-band: brown-black-green; 5-band: brown-black-black-yellow | Divider: parks the ADC pin at mid-rail 1.65V so voice wiggles both ways |
| Resistor ×1 | **10 kΩ** — 4-band: brown-black-orange; 5-band: brown-black-black-red | Safety: limits current if the disc spikes (taps/knocks) |
| Capacitor ×1 | **100 nF ceramic** (marked `104`) | Blocks DC, lets voice vibration through |
| Breadboard + jumpers | — | No soldering needed |

All four cost pennies; any Arduino starter kit has them. Order search terms (India):
`resistor kit 1/4W 600pcs` + `ceramic capacitor assortment kit` (or one
`electronics component starter kit`). While they ship, do §0.5 — no parts needed.

## 0.5 No parts yet? Prove the disc is alive with your multimeter (2 min)

Your DC-mode reading of zero means NOTHING — vibration wiggles + and − equally
fast, and DC mode averages that to zero. You must use **AC voltage mode**:

1. Meter dial to **V~** (AC volts), lowest range (200 mV or 2 V).
2. Probes across the disc wires (red/black either way).
3. Lay the disc on the big speaker, play music: expect **tens–hundreds of mV AC** jumping with the beat. Tap it lightly: spike. → disc alive.
4. Now press the disc on your front throat, count 1–20: note the mV while counting vs silent. Same on the collarbone spot. That ratio IS the experiment — throat mV vs collar mV vs silence.

If speaker + AC mode still shows ~0.0 mV, the disc is cracked/dead — try a spare from the pack. If it shows millivolts, the disc was never the problem; order the parts and continue below.

## 1. Wiring — the disc makes AC, the resistors give it a home

The piezo makes tiny +/− voltage when it bends — but the ESP pin only reads 0–3.3V, so the two 1M resistors hold the pin at 1.65V (reads ~2048) and your voice dances around it. The cap keeps the resistors' DC out of the disc; the 10k softens spikes.

| From | Through | To |
|---|---|---|
| Piezo RED | 100nF cap, then 10k resistor | GPIO4 |
| GPIO4 | 1M resistor | 3V3 |
| GPIO4 | 1M resistor | GND |
| Piezo BLACK | direct wire | GND |

```mermaid
flowchart LR
  subgraph PZ["Piezo disc 27mm"]
    PR["RED wire"]
    PB["BLACK wire"]
  end
  subgraph BB["Breadboard"]
    C1["100nF cap"]
    R3["10k resistor"]
    R1["1M resistor"]
    R2["1M resistor"]
    N4["GPIO4 node"]
  end
  subgraph ESP["DOIT ESP32-S3 N8R2"]
    P4["GPIO4 ADC"]
    P3V3["3V3"]
    PGND["GND"]
  end
  PR --- C1
  C1 --- R3
  R3 --- N4
  N4 --- P4
  N4 --- R1
  R1 --- P3V3
  N4 --- R2
  R2 --- PGND
  PB --- PGND
```

ASCII fallback (same thing):

```
Piezo RED ── 100nF ── 10k ──┬── GPIO4
                            ├── 1M ── 3V3
                            └── 1M ── GND
Piezo BLACK ──────────────── GND
```

Mount: brass side DOWN toward skin (ceramic+red wires face out), small tape ring holding the rim — center must be free to flex. Same silicone-nub trick pressing it to the collarbone spot. Don't bend or crease the disc, they crack.

### No wires on your disc? Solder two on (5 min)

Anatomy: big gold **brass** plate + smaller silver **ceramic** wafer bonded on it. Convention (matches most pre-wired discs): **brass = RED (signal path, toward the cap), ceramic-silver = BLACK (toward GND)**. For our AC measurement reversed polarity works identically (it only flips the wave upside down; loudness math can't tell) — just pick one and be consistent.

1. Wire: sacrifice a male-male Dupont jumper — cut in half, strip 3 mm. Two free wires, pinned ends for the breadboard.
2. Iron ~300–350 °C, **2–3 seconds per joint max** — lingering heat kills the ceramic. Pre-tin the wire end first.
3. Brass pad: dab flux if you have it, quick touch near the rim (not center). Ceramic pad: lightest possible touch on the silver, barely melt and lift.
4. Tape both wires to the disc edge as strain relief — a tug must pull tape, never the solder joint.

## 2. Upload (same board, no libraries)

Same Arduino setup as the MPU test (ESP32S3 Dev Module, USB CDC On Boot Enabled). Open `piezo_test.ino`, Port → COM, Upload. Serial Monitor at 115200 should print:

```
# bias=2048 ok (mid-rail — circuit correct, speak to see numbers jump)
```

- `bias` 1500–2600 = circuit right. Numbers jump when you hum/count with the disc on throat.
- `bias` near 0 or 4095 = divider wrong/missing (recheck the two 1M + GND/3V3).
- Flat ~2048 while tapping the disc = cap/series path broken (recheck RED→cap→10k→GPIO4).

## 3. Test — ONE guided run, logger bosses you around (~75 s, piezo only)

Close Serial Monitor first, from the project folder:

```powershell
.venv\Scripts\python.exe tools\log_serial.py --port COM5 --mount piezo_mastoid --guide piezo
```

The logger prints what to do and when — SILENCE, COUNT 1-20, WALK, PARTNER counts, RUB collar — with a countdown per step, stamps every segment into the single file, and **quits itself at the end** with DONE. No typing, no Ctrl+C timing, nothing to remember. One file, everything labeled inside. (Swap COM5 for your port from Arduino IDE → Tools → Port.)

Disc goes on the **mastoid** (behind-ear clip spot), shirt on, before you run it.

Guided script covers silence, speech, walk, partner, and rub in one ~75 s run — the old manual per-mount runs below are superseded (kept for reference):

1. ~~`--mount throat` — disc on front throat, count 1–20. Ceiling reference.~~
2. ~~`--mount collar` — disc on collarbone lower-right.~~
3. ~~`--mount partner` — you silent, partner counts.~~
4. ~~`--mount walk` — collar spot, walk in place + head turns.~~
5. ~~`--mount rub` — slide/shift the shirt collar over the band.~~

## 4. Pass or fail (I score the marked segments per condition)

- PASS → mastoid speech clearly above floor, partner/walk/rub clearly below speech. Product lives — next: TAG_LIVE threshold firmware on the clip.
- WEAK → speech only ~2x floor. Try: more nub pressure, re-run guided.
- FAIL (~1x, or rub ≥ speech) → contact sensing can't beat clothing at the mastoid either → better MEMS part (SISTC/Knowles) or form rethink.

## 5. Troubleshooting

- Multimeter shows 0 V on the disc → you are on **DC mode**. Vibration is AC: dial to **V~**, lowest range (§0.5).
- `bias` wrong → divider resistors (right values? right rails? GPIO4 not GPIO8/9).
- Numbers stuck at 0/4095 while speaking → disc shorted (RED touching BLACK) or cracked disc (swap spare).
- Loud 50 Hz hum in fuzz → USB charger noise; unplug laptop charger, run on battery.
- Tapping the desk spikes huge → normal, piezo loves knocks; the 10k keeps the ESP safe. Don't hammer it on purpose.
