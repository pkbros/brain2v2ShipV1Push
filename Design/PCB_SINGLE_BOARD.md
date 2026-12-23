# Single-Board Pendant — True SMD Design, all parts on one PCB (2026-11-20)

> Scope: ONE compact PCB with **all components placed directly on the board** by
> an SMD assembly service. No breakout/perfboard modules pasted on top.
> Replaces the 2–3 stacked dot perfboards + ~40 hand-soldered wires.
> Work only inside `Design/`. Pin map is read-only from `firmware/pendant_v1`.

---

## 1. Locked decisions (this session)

| Topic | Decision |
|---|---|
| Board count | **One single PCB** |
| Assembly | **SMD assembly service** places all parts |
| Integration | **Bare components directly on the PCB** — not modules on top |
| MCU | ESP32-S3 as a castellated SiP module (see §2) + onboard USB-UART |
| Boost | **Small 3 V→5 V step-up IC/module circuit** (replaces XL6009); exact part TBD |
| Mic | Bare INMP441 (LGA-6) placed directly, acoustic port to board edge |
| Charge | TP4056 + DW01 protection placed directly |
| Storage | MicroSD push-pull holder directly on board |
| Battery | Li-Po + JST connector directly on board |
| Layers | **2-layer** recommended (GND plane); 1-layer is a false economy here |
| Re-flash | **Onboard CH343P + USB-C + auto-reset** so it flashes like the devkit |
| Mic geometry | **v2 enclosure: DX=0, DY=44 mm** (fixes right-side blind spot); TWO mics, not one |
| Mic orientation | Both mics **flat on PCB** with acoustic port holes; the **enclosure** must preserve the "top faces mouth, front faces world" exposure the baffle-veto needs |

---

## 2a. MIC GEOMETRY — the single most important correction (2026-11-20)

The draft originally had **one** mic — wrong. The pipeline needs **two** INMP441s with a
measured baseline. Tracker line 12 / `mic_position.md`: current front (−15, 0), top
(0, +29), baseline 32.6 mm, tilt 27.3° — this causes the **right-side blind spot**
(tracker 69/186/294).

**New board uses the recorded v2 requirement** (tracker 186/294): DX=0 (front mic
directly below top mic), DY as large as fits. A 50×50 mm board cannot fit the ≥45 mm
target with 5.8 mm mic packages — **44 mm is the ceiling** (50−2×2.9). Predicted with
the tracker's model: owner +126 µs vs friend-right-0.3 m +97 µs → **+29 µs gap** vs
today's **−7 µs inversion**. Blind spot fixed by geometry.

**Mic orientation matters (user 2026-11-20):** the 90°-rotated top mic facing the
mouth is better at hearing the owner, and the firmware's **Front-Baffle Directivity
Veto** (`BAFFLE_MIN_DIFF_DB=-2.0`) *depends* on the two mics having different acoustic
exposure. On a flat PCB both packages face the same way, so the **enclosure must
provide the baffle/channel** (upper port routed toward the mouth, lower port forward).
Flat mics + port holes are fine electrically; the directional difference is an
enclosure job, not a PCB job.

**Cost of this change (plan it, don't do it silently):** v2 geometry changes the TDoA
lag distributions → frozen detector thresholds (100 µs / 0.62) and click calibration
must be re-fit. This is **new hardware v2**, not a drop-in for the current board.
Paper data collection continues on the current pendant.

**Visual:** `Design/pendant_single_board.html` — 2 mics with port holes + 44 mm baseline
overlay, 21 front parts + back battery, `?selftest=1` runs 341 geometry checks (PASS).

---

## 2. One honest clarification: what "bare component" means for the MCU
You cannot place a *bare silicon die* ESP32-S3 — the radio needs a certified
module with antenna + RF matching. The standard "directly on the PCB" unit is
the **ESP32-S3-WROOM-1 / WROOM-2** castellated module: it is reflowed onto your
board **exactly like any other SMD part** (it is not a "devkit stuck on top").
This is what "all components on one PCB" normally means in real products.

Everything else is a genuine bare part:
- **CH343P / CP2102N** USB-UART bridge + USB-C + auto-reset transistors
- **TP4056** charger + **DW01 / FS8205A** protection
- **small boost converter IC** (3→5 V; "buck" in chat = boost/step-up)
- **INMP441** LGA-6 digital mic (L/R → GND for mono)
- **MicroSD holder**, **JST battery connector**, button, LED, 220 Ω, caps/resistors

---

## 3. Re-flashing — direct answer to the user's question
**Devkit:** yes, trivial — onboard CH343 bridge + auto-reset → plug USB, flash.

**Bare S3 module:** also reflashable, but the bridge/auto-reset must live on
*your* PCB now. Since everything is on one board, we include:

1. **Onboard CH343P + USB-C + DTR/RTS auto-reset** → behaves exactly like your
   current devkit (`arduino-cli upload -p COMx` still works). Recommended.
2. **Optional native USB** (S3 USB-OTG on GPIO19/20) → no bridge chip, smaller,
   but fussier strapping and changes COM-port behavior. Can offer as a jumper option.
3. **Recovery pads regardless:** expose `UART0 TX/RX + EN + BOOT + GND` as a
   small test pad row. If USB ever fails, any $3 USB-UART dongle recovers it.

**Golden rule: never ship a board without a recovery path.**

---

## 4. Power tree (shared parts, no duplication)
- Cell → TP4056 B+/B− (+ DW01 protection) → 5 V rail
- 5 V rail → ESP module 5V (if used) / SD VCC / boost input
- Small boost → 5.00 V rail (exact role depends on final module choice)
- ESP module's LDO → 3 V3 → mic VDD only (never 5 V to mic)
- One switch loop: TP OUT+ → switch → boost IN+

**Power insight:** a bare S3 module + MicroSD both run at **3.3 V**. If we use a
single 3.3 V LDO from the cell, the 3→5 V boost may be unnecessary. Keep the
boost circuit footprint **DNI (do-not-install)** until confirmed — smaller,
cheaper, longer battery life. User currently wants it, so leave the option open.

---

## 5. Risk / effort — honest note
True board-level design from datasheet reference schematics is a real step up
from perfboard. First revisions commonly need one small spin (wrong footprint,
missing decoupling, antenna keep-out, USB D+/D− swap). Mitigations:
- Copy **reference designs** from ESP32-S3-WROOM-1, TP4056, CH343, INMP441 datasheets.
- Keep 2-layer with solid GND plane; respect antenna keep-out.
- DFM + continuity checks before ordering; order 5–10 cheap prototype boards.
- Keep `pendant_v1` firmware pins unchanged: mic 16/17/18, SD 12/13/11/10,
  **pause button GPIO7**, LEDs 14/15/9 — so bring-up is firmware-free.
  **GPIO4 is the abandoned piezo, NOT the button** — see `PIN_MAP.md`.
- microSD socket is rotated 90° (J2) so the card mouth faces the right board
  edge and nothing blocks insertion.
- Enclosure wiring: JP1 = master power switch (`VBAT_RAW`↔`VBAT`, jumperable),
  J4 = external pause button (GPIO7↔GND, parallel with SW1). Both hand-soldered,
  excluded from SMT pick-and-place.

---

## 6. Open questions to finalize schematic + BOM
1. Exact **3→5 V boost IC** (part number / package / ratios)?
2. Exact **ESP32-S3 module** variant (WROOM-1 N8R2? WROOM-2?) and antenna type
   (PCB trace vs IPEX)?
3. **Battery** connector (JST-PH 2.0 / GH 1.25 / bare) + mAh?
4. **USB-C** with CC resistors + ESD — onboard programming confirmed (§3)?
5. Target **max board size / thickness** for the enclosure?
6. Keep **power switch** + **SD slot at board edge**? (assume yes)

---

## 7. Next steps (after answers)
1. Freeze BOM + footprints → `Design/PCB_BOM.md`.
2. Draw schematic from datasheet reference circuits + frozen pin map.
3. Place + route → Gerbers; run DFM checks; 2 layers, GND plane.
4. Order 5–10 boards; SMD assembly; bring-up with existing `pendant_v1` firmware.
