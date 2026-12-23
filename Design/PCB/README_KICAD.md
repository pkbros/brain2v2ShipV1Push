# Brain2 v2 pendant — KiCad board (single PCB, 40 × 50 mm)

This is the **real KiCad board** for the pendant. Open it in KiCad 10.0.8 and
press **Alt+3** (View → 3D Viewer) to see the fully populated board.

## Files

| File | Purpose |
|---|---|
| `brain2_pendant.kicad_pcb` | **Main deliverable** — 53 footprints, 38 nets, 40×50 mm Edge.Cuts, GND plane, all 3D models linked |
| `PIN_MAP.md` | **Authoritative pin map** — GPIO↔module pad↔net, both button ports, power-switch port, SD rotation, LED polarity. **Read this first.** |
| `brain2_pendant.kicad_pro` | Project settings (DRC constraints tuned to the actual footprint design rules) |
| `brain2_pendant_full.wrl` | Complete board as a VRML mesh (includes the custom mic/battery/JST/inductor models) — open in any VRML viewer |
| `board_3d_preview.pdf` | Rendered 3D views of the assembled board (KiCad `export 3dpdf`) |
| `preview/board_top.svg` | Real 2D footprint render (F.Cu + silk + courtyard + Edge.Cuts) |
| `brain2_pendant.step` | STEP board (stock 3D models only; KiCad STEP export cannot embed VRML) |
| `fab/` | Gerbers, drill file, pick-and-place CSV (front + back), job file |
| `fab/jlc/` | Clean **JLCPCB-ready** subset (essential Gerbers + drill + pos files + `README.txt`); the battery cell is excluded from assembly |
| `drc_report.txt` | DRC output — **0 violations** |
| `build_pcb.py` | Reproducible board generator (`D:\APPS\bin\python.exe -B build_pcb.py`) |
| `solve_placement.py` | Unified 40×50 packing solver (measured footprint sizes, 0.5 mm gap) |
| `footprints/` | Custom footprints: INMP441, battery, JST-PH SMD (local 3D link), 4×4 inductor |
| `3dmodels/` | Dimension-accurate placeholder VRML models (INMP441, battery, JST, inductor) |

## What is DONE

- **One compact PCB, 40 mm wide × 50 mm tall** — hard limit respected. All parts
  fit; extent 39.85 × 50.00 mm, zero courtyard overlaps, zero out-of-bounds.
- **All components placed directly** — no perfboard, no breakout modules pasted
  on. ESP32-S3-WROOM-1-N8R2 is a reflowable castellated module.
- **Two bare INMP441 LGA-9 chips on the BACK (B.Cu)** — the round breakout is
  only a carrier; we mount the 4.72 × 3.76 × 1.00 mm chip directly on the back
  with a **0.65 mm NPTH** in the PCB under its bottom port (sound enters from the
  front). Datasheet-verified 9-pad map (`1=SCK 2=SD 3=WS 4=L/R 5/6/9=GND 7=VDD
  8=CHIPEN→+3V3`); **R11 100 kΩ** pull-down on `I2S_SD`.
  `MK1` port at (20, 4), `MK2` at (20, 46): **DX = 0, DY = 42 mm**, both on the
  board's vertical centreline (x=20). This removes the 27.3° tilt and fixes the
  right-side blind spot. `MK1` L/R → +3V3 (right I2S slot, faces mouth), `MK2`
  L/R → GND (left slot, faces world) — matches `feedSample(carryWord, raw[0])`.
  Port holes are in the drill file as `T5C0.650` (`X20Y-4`, `X20Y-46`).
  The battery JST (J3) is at (6, 7) mm, off the battery footprint so the cell
  is not blocked.
- **Re-flashable** — CH343P (U7) + USB-C (J1) + auto-reset transistors (Q1/Q2)
  + 7-pin UART/BOOT recovery pad row (TP1–TP7).
- **microSD socket rotated 90°** — card mouth faces the right board edge, so
  nothing blocks insertion. See `PIN_MAP.md`.
- **Enclosure-ready ports** (both hand-soldered THT, excluded from SMT
  pick-and-place): **JP1** = master power switch (`BATT_P`↔`VBAT`; jumper it
  if no switch), **J4** = external pause button (GPIO7↔GND, parallel with SW1).
- **Firmware-correct pins** — pause button GPIO7, recording LED GPIO14 active-low,
  I2S 16/17/18 → module pads 9/10/11. The earlier GPIO4 "button" was the
  abandoned piezo; see `PIN_MAP.md` before changing any net.
- **Power chain** — TP4056 + DW01A + FS8205A, MT3608 boost, AP2112K 3V3 LDO.
- **Full 3D** — stock KiCad models for ESP32, USB-C, microSD, SOIC/QFN/SOT,
  LEDs, passives; local dimension-accurate VRML for INMP441 and the 800 mAh
  battery (both on back), JST and inductor. Every footprint has a linked model.
- **100% Routed & DRC-clean** — all 38 nets routed (`route_pcb.py`) across `F.Cu` and `B.Cu` with poured GND planes, thermal reliefs, and stitching vias. **DRC: 0 violations, 0 unconnected items.**

## Remaining physical / mechanical checks before ordering

1. **Schematic.** No `.kicad_sch` yet. The PCB was generated directly from the
   verified placement + netlist (`NETLIST_DIFF.md`). Capture the schematic in KiCad if you want
   schematic/PCB cross-probing.
2. **Battery dimensions.** 37 × 25 × 5 mm from `COMP_DIMS.MD` (3.7 × 2.5 × 0.5 cm).
   The user described the cell as "almost square" — **confirm actual L×W×T** and
   regenerate if different.
3. **WROOM antenna variant.** Assumed `ESP32-S3-WROOM-1` (PCB-trace antenna).
   If the module is WROOM-1U (IPEX), the antenna keep-out changes.
4. **Acoustic enclosure.** Flat mics + PCB port holes need a 3D enclosure that
   routes the upper port toward the mouth and leaves the lower port facing
   forward — the firmware's Front-Baffle Directivity Veto
   (`BAFFLE_MIN_DIFF_DB = -2.0`) depends on that differential exposure.
5. **Firmware retune.** v2 geometry changes the TDoA distributions; the frozen
   detector thresholds (100 µs / 0.62) and click calibration need re-fitting.
   This is new hardware v2, **not a drop-in** for the current pendant. Paper data
   collection stays on the current pendant.

## How to view in 3D

1. Open `D:\APPS\bin\pcbnew.exe` (or KiCad → PCB Editor).
2. File → Open → `D:\projects\brain2v2\Design\brain2_pendant.kicad_pcb`.
3. **View → 3D Viewer** (or **Alt+3**).
4. Rotate with left-drag, zoom with scroll. Toggle the battery/back side with
   the "Flip Board View" button.

If any model shows as missing, check `Preferences → Configure Paths →
KICAD10_3DMODEL_DIR` (should be `D:\APPS\share\kicad\3dmodels`). The custom
models resolve through `${KIPRJMOD}` and must stay in `Design/3dmodels/`.

## Important: custom VRML model scale (fixed 2026-11-21)

KiCad's VRML importer renders our hand-written `.wrl` boxes **2.54× too large**
(stock STEP models are unaffected). The four custom footprints in `footprints/`
therefore carry `(scale (xyz 0.393700787 ...))` in their `(model ...)` block —
that is `1 / 2.54` and makes them render at the true dimensions:

| Custom part | VRML box | Renders as (verified via STL export) |
|---|---|---|
| Battery | 37×25×5 mm | 37×25×5 mm |
| INMP441 | 6.4×5.8×1.45 mm | 6.4×5.8×1.45 mm |
| JST-PH SMD | 6.5×4×3 mm | 6.5×4×3 mm |
| Inductor | 4.65×4.55×1.8 mm | 4.65×4.55×1.8 mm |

The INMP441 placeholder model above is intentionally oversized; the real chip
body is 4.72 × 3.76 × 1.00 mm (LGA-9). The datasheet-verified pad map and the
0.65 mm acoustic port are documented in `PIN_MAP.md`.

Without that scale, the battery becomes ~94×63×13 mm and completely hides the
board in the 3D viewer. If you edit/replace a custom model, **keep the 0.3937
scale**.

**Battery offset (2026-11-21):** the cell is NOT a PCB part — it is taped to the
enclosure and soldered to the JST-PH receptacle (J3) by hand. Its 3D model was
centred on the board plane and poked ~0.9 mm through the front. The BATTERY
footprint's model now has `(offset (xyz 0 0 3))`, which puts it fully behind the
board: battery Z is −5.59…−0.59 mm (0.59 mm clear of the board bottom at Z=0).
It has no copper in the Gerbers and is excluded from the pick-and-place files,
so `fab/jlc/` is clean for JLCPCB. Full-assembly STL bounds are X 0–40,
Y −50–0, Z −5.58–4.91 mm (10.5 mm including the battery behind the board).

**After changing the board file, close and reopen KiCad's 3D viewer** (or the PCB
Editor) — the viewer caches models and will not pick up changes live.
