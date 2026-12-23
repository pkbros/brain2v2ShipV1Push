# Pendant Perfboard Build — Dot Board, Full Stack (wire-replication map)

> Dot board (isolated pads) assumed, 2.54 mm pitch. Full stack on pendant confirmed.
> All refs read-only from `../firmware/pendant_rec/`. Outputs only in `Design/`.

## 0. What you confirmed

- Board: brown dot perfboard, isolated pads (no cuts needed, wires on back)
- Dims updated: mic 1.5×1.5×1, button 0.5×0.5×0.3, LED 0.5×0.5×1 cm
- Goal: all 5 modules + mic + button/LED ride on the pendant

## 1. Board cut

Cut 2 slices from your brown board, each **32 holes × 20 holes ≈ 8.1 × 5.1 cm** (2.54 mm pitch).

- TOP slice: ESP32 + mic + button + LED
- BOTTOM slice: SD adapter + charger + boost + battery (taped, not soldered)
- Join with 4× M3 nylon standoffs, 12 mm tall, one per corner (holes 2,2 / 2,19 / 31,2 / 31,19)
- USB end + SD card slot must both face OUTWARD (opposite edges if possible, same edge if wear demands it)

If your brown board is smaller than 32×20, tell me the exact hole count and I will re-pack. Do not proceed with a smaller cut until re-packed — ESP alone is ~28×16 holes.

## 2. Wiring overview

```mermaid
flowchart LR
  subgraph TOP["TOP slice - ESP32 + mic"]
    ESP["ESP32-S3"]
    MIC["INMP441"]
    BTN["Button to GPIO4"]
    LED["LED via 220R to GPIO7"]
  end
  subgraph BOT["BOTTOM slice - power + SD"]
    SDCARD["SD module"]
    CHG["TP4056 charger"]
    BST["MT3608 boost 5V"]
    BAT["Li-Po cell taped"]
  end
  MIC --- ESP
  BTN --- ESP
  LED --- ESP
  SDCARD --- ESP
  BAT --- CHG
  CHG --- BST
  BST --- ESP
  BST --- SDCARD
```

Netlist — one wire per row, build in this order (power last):

| # | Net | From | To | Wire color suggestion | Notes |
|---|---|---|---|---|---|
| 1 | GND star | ESP GND (any) | BOTTOM star point (single pad cluster) | black | all GNDs meet here, then one wire up to TOP |
| 2 | 5V rail | BST OUT+ (set 5.0V first, no load) | ESP 5V pin + SD VCC | red | star at BOTTOM, single riser up to TOP |
| 3 | 3V3 mic | ESP 3V3 | MIC VDD | orange | never 5V to mic |
| 4 | MIC GND | ESP GND | MIC GND + MIC L-R jumper | black | solder L-R to GND right on mic module |
| 5 | I2S SD | GPIO16 | MIC SD | yellow | keep under 5 cm |
| 6 | I2S WS | GPIO17 | MIC WS | green | keep under 5 cm |
| 7 | I2S SCK | GPIO18 | MIC SCK | blue | keep under 5 cm |
| 8 | SPI SCK | GPIO12 | SD SCK | yellow | riser TOP to BOTTOM, one edge |
| 9 | SPI MISO | GPIO13 | SD MISO | green | riser, same edge as #8 |
| 10 | SPI MOSI | GPIO11 | SD MOSI | blue | riser, same edge |
| 11 | SPI CS | GPIO10 | SD CS | white | riser, same edge |
| 12 | BTN (reserve) | GPIO4 | button leg 1, leg 2 to GND | white | firmware later, INPUT_PULLUP |
| 13 | LED (reserve) | GPIO7 | 220R → LED+ , LED- → GND | red-black | firmware later |
| 14 | BATT | BAT+ / BAT- | CHG B+ / B- | red-black twisted | taped cell, no solder on cell tabs unless spot-welded |
| 15 | CHG→BST | CHG OUT+ / OUT- | BST IN+ / IN- | red-black | short |
| 16 | USB charge | CHG USB port faces outward | — | — | charge without opening stack |

Total risers TOP↔BOTTOM: 6 wires (5V, GND, SCK, MISO, MOSI, CS) bundled on ONE edge as a short ribbon. Everything else stays on its own slice.

## 3. TOP slice placement (top view, USB facing YOU = south edge)

Grid: columns 1-32 left→right, rows 1-20 top→bottom. Each cell = one hole.

```
Row 01 (top edge, mouth side):
  cols 02-07 : MIC (1.5cm = ~6 holes). Port faces NORTH (out of pendant).
               Leave 1-hole gap around mic, no tall parts within 2 holes.

Rows 03-18, cols 08-23:
  ESP32 (7.0cm ≈ 28 holes long, 3.9cm ≈ 15 holes wide).
  Place length NORTH-SOUTH: USB at row 18 (south edge, accessible).
  Antenna end (if marked) at row 03 (north, away from mic wires).
  Solder via header pins, component side UP, pins down through board.

Rows 18-19, cols 25-26: BUTTON (tactile, pressable from edge)
Rows 18-19, cols 28-29: LED + 220R resistor flat (LED dome up, visible)
  Keep button/LED within 3 holes of ESP GPIO4/GPIO7 ends to keep wires short.
```

Back-side wires TOP (solder side, keep flat, no blobs bridging neighbor pads):
- GPIO16→MIC SD, GPIO17→MIC WS, GPIO18→MIC SCK: three parallel short runs, north edge.
- 3V3→MIC VDD, GND→MIC GND: twisted pair if possible.
- GPIO4→BTN→GND, GPIO7→220R→LED→GND: south-east corner only.
- 5V riser + GND riser + 4× SPI risers: exit at EAST edge (cols 31-32, rows 06-12), bundle with tape, down to BOTTOM east edge.

## 4. BOTTOM slice placement (top view, SD slot facing NORTH = same side as mic)

```
Rows 01-06, cols 02-21:
  SD ADAPTER (5.0cm ≈ 20 holes × 2.5cm ≈ 10 holes).
  Card slot overhangs NORTH edge by 3mm so you can pull the card without opening stack.
  Until Stage C upload is trusted, SD must stay removable.

Rows 09-20, cols 02-11:
  BOOST 4.5×2.3cm (≈18×9 holes). Tall inductor UP (away from battery).
  Set output to 5.0V BEFORE connecting anything (multimeter on OUT+/OUT-).

Rows 09-20, cols 14-25:
  CHARGER 3.0×1.8cm (≈12×7 holes). USB port faces SOUTH (opposite SD, so you can charge while wearing or on desk).
  Must be TP4056 WITH protection (DW01 chip, longer board). If yours is bare, stop and tell me.

Solder side (under BOTTOM slice):
  BATTERY 3.7×2.5cm taped with double-sided foam to solder side, wires to CHG B+/B-.
  No heat sources touching battery. No solder on cell, only on charger pads.
  Foam tape = also vibration damping for mic (pendant rub was -3.1 dB killer in bench tests).
```

Back-side wires BOTTOM:
- Star GND: pick ONE cluster near center (e.g. rows 08, cols 12-13), all black wires meet there.
- Star 5V: BST OUT+ → one pad → two wires (to SD VCC, to TOP riser). Do not daisy-chain through SD module.
- CHG OUT → BST IN: short, twisted.
- SPI risers arrive at EAST edge, fan out to SD SCK/MISO/MOSI/CS in under 4 cm each.

## 5. Build order (so a fault never hides)

1. Cut 2 slices, dry-fit all modules with Blu-tack, check USB + SD access + mic port clearance. Photo it.
2. Set boost to 5.0V alone (battery/charger → boost, meter on output, tiny pot turn). Lock with nail polish dot.
3. Wire BOTTOM power only (BAT→CHG→BST→5V/GND stars), meter 5V rail, no ESP/SD yet.
4. Wire TOP mic only (ESP + mic, USB power from laptop, SD/battery disconnected). Flash pendant_rec Stage A, expect `# ambient floor` + WAV on SD via temporary bench SD? Actually SD lives on BOTTOM — for this step use a flying SD on breadboard or skip SD and check serial RMS only.
5. Add 6 risers + BOTTOM SD, full Stage A record test (WAV plays, 32KB/s).
6. Stage B chunking test (talk-silence-talk → 2 files), then Stage C upload.
7. Add button/LED last (no firmware yet, just continuity test to GND/GPIO).
8. Foam-tape battery, close stack, wear-test rub noise (rub was 2× owner voice on bench — soft mount matters).

## 6. Still needed from you (to finalize hole-exact map)

1. Brown board exact hole count (e.g. 30×20? 40×28?) + photo of back copper (confirm truly isolated, no strips).
2. ESP32 devkit pin physical order photo (top, both rows readable) — GPIO numbers alone are not enough to map holes.
3. Battery: mAh + wire connector (JST? bare leads?) + does your DOIT board have a JST socket?
4. Boost: fixed-5V or adjustable pot? Charger: protection version (DW01 long board) or short bare board?
5. Max pendant thickness you will wear (2 cm? 3.5 cm?) — decides 12 mm vs 20 mm standoffs + whether battery goes under or beside.

## 7. Rev B — your answers applied (2026-10-03)

Stock is **45×35 holes (≈11.4×8.9 cm)**. Slices are **portrait 26×34 (≈6.6×8.6 cm)**, USB south = DevKitC-1 image, no rotation (so you never mirror pins).
One stock yields ONE slice + spare L — **buy one more brown board** for the sandwich (or prove flat-bench on stock #1 first, then buy).

- **Interactive visual (the diagram): open `Design/pendant_pcb.html`** by double-clicking it (no server needed). 4 views: flat bench (full 45×35, no cut) / TOP slice / BOTTOM slice / stock cut plan. Dots = holes, rectangles = modules to scale, colored lines = back-side point-to-point wires (any path OK if endpoints match, no bridges). Hover any wire for its net, uncheck legend boxes to isolate a net, Print button for a bench printout. Verified: JS syntax clean + all pin-to-pin refs resolve (0 failures, 22+22 ESP pins).
- **West rail order, top→bottom** (from `../firmware/ESP32-S3_DevKitC-1_pinlayout_v1.1.jpg`, assumed ≈ your DOIT — beep-test GND first): 3V3, 3V3, RST, GPIO4, GPIO5, GPIO6, GPIO7, GPIO15, **GPIO16, GPIO17, GPIO18**, GPIO8, GPIO3, GPIO46, GPIO9, **GPIO10, GPIO11, GPIO12, GPIO13**, GPIO14, 5V0, GND. Used: 16/17/18 mic · 10/11/12/13 SD · 4 button · 7 LED(+220Ω) · 3V3 mic-only · 5V0 input from boost · GND star. NOTE: pinout is from the DevKitC-1 image, not your exact DOIT — if any silkscreen label differs, your board's print wins.
- **Boost = XL6009 adjustable (blue pot).** Turn the screw with meter on OUT+/OUT−, no load, until **5.00V**, then nail-polish dot. Same role as the MT3608 assumed earlier, bigger package.
- **Charger = TP4056 Type-C, B+/B− (to cell) + OUT+/OUT− (to boost IN).** USB-C faces outward so you can charge cased.
- **Battery 800 mAh bare, ESP has no JST** — cell goes to charger B+/B− ONLY (never to ESP), connected LAST, foam-taped on the solder side with strain relief. No solder on live cell tabs.
- **OUT-pad flying lead gets its own PARK hole** (marked in every view). It is the USB bench rail — live on USB, dead on battery — so it parks alone and NEVER joins the boost 5V rail.
- **Build in two stages:** Stage 1 = flat bench on full stock (charger + cell on desk via flying leads, prove pendant_rec A→B→C). Stage 2 = cut/stack with the 6-wire west-edge ribbon (5V, GND, SCK, MISO, MOSI, CS). 12 mm M3 nylon standoffs, SD slot + both USBs outside the edge, mic port north.

## 8. Rev C — clean rebuild (2026-10-03, your screenshot feedback)

The Rev B visual was spaghetti (diagonal wires, overlapping labels). Rebuilt `pendant_pcb.html` from scratch following standard perfboard-drawing conventions (DIYLC / perfboard.app / graph-paper method):

- **Schematic first, layout second** — a Schematic tab shows what-connects-to-what (not to scale), with 5V and GND as rails; a dot on a rail is a join, a crossing without a dot is not.
- **Front vs Back as separate labeled views** — Front = parts only, Back = solder-side wires only (components shown as ghosts). Never mirror in your head.
- **Square corners only, along hole rows/columns** — no diagonals (desk flying leads excepted, drawn dashed-curved and labeled).
- **Power and ground first as straight buses**, everything else routes between them.
- **One wire at a time** — the Back view defaults to build mode: big banner names wire k/N with exact holes (`12L` = column 12, row L), wire color, and cut length (≈ holes × 2.54mm + slack). Arrow keys step, checking a row off advances.
- **Coordinates + cut lengths** — every table row lists from→to holes and ≈cm to cut.
- **Battery last** — build order sorts buses first, cell connections last.
- Verified: JS syntax clean, 0 wire-ref failures, 0 schematic-port failures, 0 length failures, mermaid 1/0.
