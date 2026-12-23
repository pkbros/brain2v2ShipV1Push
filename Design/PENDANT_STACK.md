# Pendant-Only Recorder — Stack vs Flat + Perfboard Plan (Design-only)

> Ref (read-only): `../firmware/pendant_rec/README.md` wiring, `COMP_DIMS.MD` hand measurements.
> This file lives in `Design/` only. No edits outside this folder.

## 1. Current wiring (frozen from pendant_rec, do not change pins)

- Mic INMP441: VDD→3V3 (never 5V), GND→GND, SD→GPIO16, WS→GPIO17, SCK→GPIO18, L/R→GND
- SD module (SPI): VCC→5V-OUT pad (~4.7V on USB, NOT side 5V pin), GND→GND, SCK→GPIO12, MISO→GPIO13, MOSI→GPIO11, CS→GPIO10
- Power chain: Li-Po → TP4056+protection → MT3608 boost @5.0V → ESP 5V pin (= same rail SD VCC uses on bench)

Total signal wires pendant needs: 6 (mic) + 6 (SD) + 2 (power rail) + 2 (button/LED later) = ~16 + GND common.

## 2. Flat vs layers — math from your hand scale

| Module | cm | area |
|---|---|---|
| ESP32 devkit | 7.0 × 3.9 | 27.3 cm² |
| SD adapter | 5.0 × 2.5 | 12.5 cm² |
| Battery | 3.7 × 2.5 | 9.3 cm² |
| Charger board | 3.0 × 1.8 | 5.4 cm² |
| Boost 3→5V | 4.5 × 2.3 | 10.4 cm² |
| **Sum (no gaps)** | | **~65 cm²** |

With 3–4 mm gaps + mic + wires + mounting holes, single flat = ~90–100 cm² → roughly **10 × 9 cm**. That is a coaster, not a pendant.

Footprint driver = ESP32 (7.0 × 3.9 cm). Everything must fit inside that shadow to be pendant-like.

**Verdict: you are right — single flat is not possible with current devkit modules. Go stacked sandwich (2–3 layers).**

## 3. Proposed 3-layer sandwich (MVP, wired perfboard)

```
Top (mouth side):    [INMP441 mic port out] + ESP32 USB port out (for flashing/charging)
Mid:                 SD adapter + charger + boost on one perf slice
Bottom (chest side): Battery alone (isolated, no heat sources touching it)
```

- Footprint target: ~7.5 × 4.5 cm (ESP + 5 mm border for lanyard holes + mic port)
- Thickness estimate: ESP 10mm + 5mm standoff + mid (boost is 15mm tall = driver) + 3mm + battery 5mm ≈ 30–35 mm. Chunky matchbox, fine for MVP.
- Mic placement: top edge, port facing mouth (up), NOT sealed behind battery. Keep mic ~pendant top, wires short.
- SD placement: edge-accessible (you must pop card until Stage C upload is solid). Do NOT bury SD in middle of stack.
- Button + LED (later): top edge, LED visible, button pressable through enclosure hole.
- Keep power (boost/charger/battery) on one side, audio数字 (I2S/SPI) on other side of stack to reduce hum pickup.

Why layers work electrically: I2S (16/17/18) + SPI (10/11/12/13) are short-run (<8 cm) point-to-point, no high-speed routing issues on perfboard at these lengths. Length rule from I2C lessons (<50 cm stubs) easily met.

## 4. Brown perfboard replication plan (what I will draw next)

Your brown board = dot perfboard (isolated pads, wire on back). Visual I will make:

1. Top-view component placement map (scaled grid, 2.54 mm pitch assumed until you confirm)
2. Back-side wiring list: one wire per net (e.g. `GPIO16 → MIC_SD`, `GPIO12 → SD_SCK`...), color suggestions, no diagonal crossings where avoidable
3. Power rail plan: single 5V rail + single 3V3 rail + star GND (one meeting point, avoids hum loops)
4. Cut list: where to cut strips (if stripboard) or where NOT to bridge (if dot board)

To draw it exactly I need the missing inputs (see questions next) — board size/pitch/copper pattern + mic/button dims + battery/boost exact variants.
