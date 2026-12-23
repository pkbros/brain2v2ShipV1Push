# Authoritative pin map — Brain2 pendant PCB

Source of truth: `build_pcb.py` (datasheet-verified netlist, **53 footprints / 38 nets**)
and the shipped firmware `ShipV1/firmware/pendant_v1/pendant_v1.ino`.

**Do NOT confuse a module pad number with a GPIO number** — on the
ESP32-S3-WROOM-1 they are different. All nets below use **module pad numbers**.

Earlier docs wrongly put the pause button on **GPIO4** (that was the abandoned
piezo body-vibration sensor). **Do not use GPIO4 for any button.**

## U1 — ESP32-S3-WROOM-1-N8R2 module pads

| Function | GPIO | Module pad | Board net |
|---|---|---|---|
| 3V3 supply | — | 2 | `+3V3` |
| Ground | — | 1, 40, 41 | `GND` |
| Enable | EN | 3 | `EN` |
| Pause / resume push button | 7 | 7 | `BTN` |
| I2S serial data | 16 | 9 | `I2S_SD` |
| I2S word select | 17 | 10 | `I2S_WS` |
| I2S bit clock | 18 | 11 | `I2S_SCK` |
| microSD CS | 10 | 18 | `SD_CS` |
| microSD MOSI | 11 | 19 | `SD_MOSI` |
| microSD SCK | 12 | 20 | `SD_SCK` |
| microSD MISO | 13 | 21 | `SD_MISO` |
| Red recording LED (active LOW) | 14 | **22** | `LED_R` |
| Boot strap | 0 | 27 | `BOOT` |
| UART0 RX (flash bridge) | RXD0 | 36 | `UART_RX` |
| UART0 TX (flash bridge) | TXD0 | 37 | `UART_TX` |

**Critical:** firmware `GPIO16/17/18` are module pads **9/10/11** (not 16/17/18),
and the recording LED `GPIO14` is module pad **22** (not 14).

The firmware also defines `PIN_G = 15` and `PIN_B = 9` for the devkit RGB LED,
but **only D2 (the red recording LED) is populated on this PCB** — green/blue
LEDs have no footprint or net and are not wired.

## Push buttons (two ways to reach the same `BTN` net)

Both are normally-open to GND, active-LOW with `INPUT_PULLUP`
(firmware `pinMode(PIN_BTN, INPUT_PULLUP)`; short press toggles pause/resume).

1. **SW1** — on-board tactile button at (4.5, 36) mm, GPIO7 ↔ GND.
2. **J4** — 2-pin THT port at (14.5, 45.5) mm, bottom edge, pad 1 = `BTN`
   (GPIO7), pad 2 = `GND`. Wire the enclosure button here. J4 is in **parallel**
   with SW1; either or both work.

`EN`/`BOOT` (GPIO0) are the separate reset/flash pair driven by the CH343P
auto-reset circuit and exposed on TP3/TP4 — **not** the pause button.

## External master power switch (JP1)

- **J3** — battery JST-PH receptacle at (6, 7) mm on the back.
  Pad 1 = `BATT_P` (cell +), pad 2 = `BATT_M` (cell −).
- **JP1** — 2-pin THT port at (37.5, 45) mm, bottom-right corner.
  - pad 1 = `BATT_P` — cell positive **and** charger U3 pin 5 + protection U4
    supply. This side stays live so the cell can be charged while the switch is OFF.
  - pad 2 = `VBAT` — feeds the load only: MT3608 boost (U6) → L1 → +5 V → LDO.
- Fit an **SPST switch** between pads 1–2 (open = board off, charging still
  possible). No switch? Solder a jumper across pads 1–2.

JP1 and J4 are hand-soldered THT parts, excluded from SMT pick-and-place but
present in the Gerbers/drill file.

## microSD socket (J2)

Rotated **90°** at (31, 16.5) mm so the card mouth faces the right board edge —
nothing blocks insertion. Signals: pad 2 `SD_CS`, 3 `SD_MOSI`, 4 `+3V3`,
5 `SD_SCK`, 6 `GND`, 7 `SD_MISO`, SH `GND`.

## Dual INMP441 microphones (MK1 / MK2) — bare LGA-9 on B.Cu

The INMP441 is a **bottom-port** mic. We mount the bare chip directly on the
back copper instead of using a breakout carrier:

- Package: **INMP441 LGA-9, 4.72 × 3.76 × 1.00 mm** (DS-INMP441-00 Rev 1.1).
- Acoustic port: **0.65 mm NPTH** at each footprint centre `(0,0)` — sound
  enters from the front of the board, through the hole, into the chip's port.
  Keep the holes clear of copper, components and solder mask.
- **MK1** — (20, 4) mm, TOP mic toward the mouth.
- **MK2** — (20, 46) mm, FRONT mic toward the world.
  Both on the vertical centreline (x=20); **DX = 0, DY = 42 mm** baseline.

Datasource-verified 9-pad map (`connect()` in `build_pcb.py`):

| Pad | Signal | MK1 | MK2 |
|---|---|---|---|
| 1 | SCK | `I2S_SCK` | `I2S_SCK` |
| 2 | SD | `I2S_SD` | `I2S_SD` |
| 3 | WS | `I2S_WS` | `I2S_WS` |
| 4 | L/R | `+3V3` (right slot) | `GND` (left slot) |
| 5 | GND ring | `GND` | `GND` |
| 6 | GND | `GND` | `GND` |
| 7 | VDD | `+3V3` | `+3V3` |
| 8 | CHIPEN | `+3V3` | `+3V3` |
| 9 | GND | `GND` | `GND` |

L/R strapping sets the I2S slot so `feedSample(carryWord, raw[0])` (front first,
top second) matches the wiring. **R11 = 100 kΩ** pull-down on `I2S_SD` keeps the
shared data line from floating when a mic tri-states it.

## Power, charging and protection chain

| Stage | Part | Key connections |
|---|---|---|
| USB input | **J1** USB-C | VBUS on A4/B4/A9/B9; CC1=A5 via **R5 5.1 kΩ**, CC2=B5 via **R6 5.1 kΩ** to GND; D± on A6/A7/B6/B7 |
| Charger | **U3** TP4056 ESOP-8 | pin 4 VCC=`VBUS`, pin 5 BAT=`BATT_P`, pin 8 CE=`VBUS`, pin 2 PROG ← **R4 2 kΩ** (≈580 mA), pins 1/3/9 = GND |
| Cell | **J3** JST-PH | 1=`BATT_P`, 2=`BATT_M` |
| Protection | **U4** DW01A + **U5** FS8205A | U4: 1=`DW_OD`, 2=`DW_CS` (**R7 1 kΩ** to GND), 3=`DW_OC`, 5=`DW_VCC` (**R12 100 Ω** from `BATT_P`; **C6 100 nF** to `BATT_M`), 6=`BATT_M`. U5: 1=`BATT_M`, 3=GND, 2/5=`FET_D12`, 4=`DW_OC`, 6=`DW_OD` — isolates `BATT_M` from GND on fault |
| Switch | **JP1** | 1=`BATT_P`, 2=`VBAT` |
| Boost | **U6** MT3608 + **L1** 10 µH + **D1** SS14 | U6: 1=`SW`, 2=GND, 3=`FB`, 4/5=`VBAT`; L1 `VBAT`→`SW`; D1 cathode=`+5V`, anode=`SW`; **R1 100 kΩ / R2 13.7 kΩ** divider → `+5V` (≈4.98 V). **C1/C12 22 µF** bulk |
| 3V3 LDO | **U2** AP2112K-3.3 | pin 1 VIN=`+5V`, 3 EN=`+5V`, 5 VOUT=`+3V3`, 2=GND; **C13 10 µF** on `+3V3` |

## USB-UART bridge and auto-reset

- **U7** CH343P QFN-16: pad 1 VIO=`+3V3`, 2/17 = GND, 3/9 = `VBUS`,
  4 TXD → `UART_RX`, 5 RXD ← `UART_TX`, 6 V3=`V3_USB` (**C7 100 nF**),
  7 = `USB_DP`, 8 = `USB_DM`, 12 = `DTR`, 13 = `RTS`; **C8/C9** decouple VIO/VBUS.
- **Q1 / Q2** MMBT3904 SOT-23 (1=B, 2=E, 3=C), cross-coupled Espressif reset:
  - **R8 10 kΩ**: `DTR` → Q1 base (`Q1_B`); Q1 emitter=`RTS`, collector=`EN`.
  - **R9 10 kΩ**: `RTS` → Q2 base (`Q2_B`); Q2 emitter=`DTR`, collector=`BOOT`.
  - **R10 10 kΩ** pulls `EN` up to `+3V3`; **C10 1 µF** from `EN` to GND gives
    the power-on RC reset delay.

## Recording LED polarity

Firmware drives LEDs active-LOW (common-anode). On the PCB **D2** is wired:
anode (pad 2) → `+3V3`, cathode (pad 1) → `LED_A` → **R3 220 Ω** → `LED_R`
(GPIO14, module pad 22). Do not rewire active-high — it would invert the
privacy indicator.

## Recovery test pads

Top-right edge: **TP1** `UART_TX`, **TP2** `UART_RX`, **TP3** `EN`,
**TP4** `BOOT`, **TP5** `GND`, **TP6** `+5V`, **TP7** `+3V3`.
