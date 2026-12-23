# Brain2 v2 pendant — complete PCB design dossier

Single-file description of the whole board: specifications, layer stack, the
complete component placement, the complete netlist (every pin of every part),
routing statistics, pin map, assembly order and design rules. This file is
generated directly from the production KiCad board file, so the placement and
netlist below are exactly what is fabricated.

**How to use this file:** sections 3 (placement) and 4 (netlist) are the full
design. Together they let any EDA tool or person rebuild the board with no
other input — place each part at its coordinate on the stated side, then
connect every net exactly as listed. Section 6 gives the pin-level intent
behind those nets. Binary artefacts (Gerbers, drill, KiCad project, 3D) are
deliberately not included because they cannot travel in a text file; ask the
owner for `brain2_pendant_BUILDER_PACK.zip` if you need them.

| | |
|---|---|
| Board | `brain2_pendant.kicad_pcb` (KiCad 10 / PCB format 20260206) |
| Size | 40 mm × 50 mm, rectangular outline, 1.6 mm FR-4 |
| Layers | 2 copper (F.Cu top, B.Cu bottom), 1 oz |
| Footprints | 53 |
| Nets | 38 |
| Routed | 885 track segments, 0 arcs, 207 vias, 2 copper zones |
| DRC | **0 violations, 0 unconnected items** |
| Function | dual-microphone TDoA voice pendant with recording, microSD logging, USB-C charging and USB-C serial/flash |

Coordinates are millimetres in KiCad board space: origin at the top-left of the
outline, **X grows right, Y grows down**. `Side` is the copper layer the part is
soldered to (`top` = F.Cu, `bottom` = B.Cu). Rotation is degrees counter-clockwise.

---

## 1. Architecture

```
USB-C J1 --VBUS--> U3 TP4056 --BATT_P--> J3 LiPo cell (+)
                       |                     |
                       |                     +-- U4 DW01A + U5 FS8205A --> GND
                       |                                   (protection)
                       +-- BATT_P -- JP1 master switch --> VBAT
                                                           |
                                    U6 MT3608 boost --> +5V
                                                           |
                                    U2 AP2112K-3.3 --> +3V3
                                                           |
                    U1 ESP32-S3-WROOM-1-N8R2 <--------------+
                     |   |     |                              |
                     |   |     +-- microSD J2 (SPI, 3.3 V) ---+
                     |   +-------- MK1 / MK2 INMP441 (I2S) ---+
                     +------------ U7 CH343P USB-UART (DTR/RTS auto-reset)
```

Chain in words: USB-C 5 V feeds the TP4056 linear charger; the cell is
protected by a DW01A + dual-MOSFET FS8205A pair; the master switch JP1 selects
the cell for the load; an MT3608 boost makes 5 V; an AP2112K LDO makes the
3.3 V rail for the ESP32-S3 module, both microphones and the SD card. A CH343P
USB-UART bridge gives serial plus the two-transistor DTR/RTS auto-reset so the
board can be flashed over USB-C without touching a button.

Acoustic geometry (firmware-critical): the two bare INMP441 microphones are on
the **bottom** side and listen through **0.65 mm NPTH holes** in the PCB at
`(20, 4)` and `(20, 46)`, giving a mic baseline of **DY = 42 mm, DX = 0**.
MK1 (top of board) faces the mouth, MK2 (bottom) faces the world; the firmware
baffle veto depends on that differential exposure.

---

## 2. Layer stack and fabrication

| Item | Value |
|---|---|
| Stack | 1.6 mm FR-4, 2 copper layers, 1 oz (35 µm) |
| Minimum track / clearance | 0.15 mm / 0.15 mm (all routing uses ≥ 0.2 mm where space allows) |
| Via | 0.6 mm pad, 0.3 mm drill, tented both sides |
| Surface finish | **ENIG recommended** (0.5 mm QFN and 0.4 mm LGA pads) |
| Mask / silk | green / white |
| NPTH | 2 × **0.65 mm** acoustic ports at `(20, 4)` and `(20, 46)`, plus mounting holes |
| Copper zones | GND pour on F.Cu and B.Cu, stitched |
| Castellated edges | none |
| Impedance control | none (no high-speed differential pair; USB is full-speed) |

---

## 3. Complete component placement

Every part, its value, its package, the side it sits on and its board
coordinates. This table plus the netlist in §4 is enough to rebuild the board
exactly.

| Ref | Value | Footprint / package | Side | X (mm) | Y (mm) | Rot | Group |
|---|---|---|---|---|---|---|---|
| **BAT1** | LiPo_800mAh | `BATTERY_800mAh` | bottom | 20 | 25 | 180° | Battery (mechanical model) |
| **C1** | 22uF | `C_0805_2012Metric` | top | 28 | 26.2 | 0° | Regulator |
| **C2** | 100nF | `C_0603_1608Metric` | top | 24 | 4.2 | 0° | Power in |
| **C3** | 100nF | `C_0603_1608Metric` | top | 24 | 6.4 | 0° | Power in |
| **C4** | 100nF | `C_0603_1608Metric` | top | 15.5 | 2 | 0° | Power in |
| **C5** | 100nF | `C_0603_1608Metric` | top | 15.5 | 4.2 | 0° | Regulator |
| **C6** | 100nF | `C_0603_1608Metric` | top | 32.5 | 46.2 | 0° | Battery + protection |
| **C7** | 100nF | `C_0603_1608Metric` | top | 17.5 | 38.5 | 0° | USB-UART |
| **C8** | 100nF | `C_0603_1608Metric` | top | 17.5 | 34.5 | 0° | MCU |
| **C9** | 1uF | `C_0603_1608Metric` | top | 17.5 | 36.5 | 0° | MCU |
| **C10** | 1uF | `C_0603_1608Metric` | top | 6.5 | 4.2 | 0° | USB-UART |
| **C11** | 100nF | `C_0603_1608Metric` | top | 22 | 24.5 | 0° | Battery + protection |
| **C12** | 22uF | `C_0805_2012Metric` | top | 37.8 | 34.5 | 0° | MCU |
| **C13** | 10uF | `C_0805_2012Metric` | top | 37.8 | 26 | 0° | Regulator |
| **D1** | SS14 | `D_SMA` | top | 34.5 | 29.8 | 0° | Battery + protection |
| **D2** | LED_REC | `LED_0603_1608Metric` | top | 2.5 | 2 | 0° | Controls / switch / LED |
| **J1** | USB_C_16P | `USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal` | top | 6.35 | 44.5 | 0° | Power in |
| **J2** | microSD | `microSD_HC_Hirose_DM3D-SF` | top | 31 | 16.5 | 90° | microSD |
| **J3** | JST_PH_2P_BAT | `J3` | bottom | 6 | 7 | 180° | Battery + protection |
| **J4** | PAUSE_BTN_PORT | `J4` | top | 14.5 | 45.5 | 0° | Controls / switch / LED |
| **JP1** | PWR_SW_PORT | `JP1` | top | 37.5 | 45 | 0° | Controls / switch / LED |
| **L1** | 10uH | `L1` | top | 28 | 34.5 | 0° | Battery + protection |
| **MK1** | INMP441_TOP | `INMP441` | bottom | 20 | 4 | 180° | Microphones |
| **MK2** | INMP441_FRONT | `INMP441` | bottom | 20 | 46 | 180° | Microphones |
| **Q1** | MMBT3904 | `SOT-23` | top | 22.2 | 32 | 0° | USB-UART |
| **Q2** | MMBT3904 | `SOT-23` | top | 22.2 | 36 | 0° | USB-UART |
| **R1** | 100k | `R_0603_1608Metric` | top | 27.5 | 29 | 0° | Battery + protection |
| **R2** | 13.7k | `R_0603_1608Metric` | top | 27.5 | 31 | 0° | Battery + protection |
| **R3** | 220R | `R_0603_1608Metric` | top | 2.5 | 4.2 | 0° | Controls / switch / LED |
| **R4** | 2k | `R_0603_1608Metric` | top | 24.5 | 46.2 | 0° | Power in |
| **R5** | 5.1k | `R_0603_1608Metric` | top | 14.2 | 41 | 0° | Power in |
| **R6** | 5.1k | `R_0603_1608Metric` | top | 18 | 41 | 0° | Power in |
| **R7** | 1k | `R_0603_1608Metric` | top | 28.5 | 46.2 | 0° | Battery + protection |
| **R8** | 10k | `R_0603_1608Metric` | top | 22 | 26.8 | 0° | USB-UART |
| **R9** | 10k | `R_0603_1608Metric` | top | 22 | 28.8 | 0° | USB-UART |
| **R10** | 10k | `R_0603_1608Metric` | top | 6.5 | 2 | 0° | USB-UART |
| **R11** | 100k | `R_0603_1608Metric` | top | 24 | 2 | 0° | Microphones |
| **R12** | 100R | `R_0603_1608Metric` | top | 28.5 | 38.2 | 0° | Battery + protection |
| **SW1** | PAUSE_BTN | `SW_SPST_TL3342` | top | 4.5 | 36 | 0° | Controls / switch / LED |
| **TP1** | UART_TX | `TestPoint_Pad_D1.5mm` | top | 28 | 2 | 0° | Test pads |
| **TP2** | UART_RX | `TestPoint_Pad_D1.5mm` | top | 31 | 2 | 0° | Test pads |
| **TP3** | EN | `TestPoint_Pad_D1.5mm` | top | 34 | 2 | 0° | Test pads |
| **TP4** | BOOT | `TestPoint_Pad_D1.5mm` | top | 37 | 2 | 0° | Test pads |
| **TP5** | GND | `TestPoint_Pad_D1.5mm` | top | 28 | 5.2 | 0° | Test pads |
| **TP6** | +5V | `TestPoint_Pad_D1.5mm` | top | 31 | 5.2 | 0° | Test pads |
| **TP7** | +3V3 | `TestPoint_Pad_D1.5mm` | top | 34 | 5.2 | 0° | Test pads |
| **U1** | ESP32-S3-WROOM-1-N8R2 | `ESP32-S3-WROOM-1` | top | 10 | 19 | 0° | MCU |
| **U2** | AP2112K-3.3 | `SOT-23-5` | top | 33.5 | 26 | 0° | Regulator |
| **U3** | TP4056 | `SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm` | top | 24.5 | 41.8 | 0° | Power in |
| **U4** | DW01A | `SOT-23-6` | top | 31.2 | 41.8 | 0° | Battery + protection |
| **U5** | FS8205A | `SOT-23-6` | top | 36.2 | 40.5 | 0° | Battery + protection |
| **U6** | MT3608 | `SOT-23-6` | top | 33.5 | 34.5 | 0° | Battery + protection |
| **U7** | CH343P | `QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm` | top | 13 | 36.5 | 0° | USB-UART |

Note: `MK1` and `MK2` are **bare INMP441 LGA-9** chips (4.72 × 3.76 × 1.00 mm)
on the bottom copper, with their acoustic port over the drilled hole. They are
not breakout modules. `J2` is the microSD socket, rotated so the card mouth
faces the board's right edge. `JP1` and `J4` are through-hole wire ports for the
master power switch and the external pause button. `BAT1` is a **mechanical/3D
placeholder only** for the 800 mAh pouch cell — it has no copper pads and is
not soldered; the cell connects through `J3`.

---

## 4. Complete netlist

Net name → every pad on that net, written as `REF.pad`. This is the electrical
truth of the board.

- **`+3V3`** (19 distinct pads): `C2.1`, `C3.1`, `C4.1`, `C5.1`, `C8.1`, `C11.1`, `C13.1`, `D2.2`, `J2.4`, `MK1.4`, `MK1.7`, `MK1.8`, `MK2.7`, `MK2.8`, `R10.1`, `TP7.1`, `U1.2`, `U2.5`, `U7.1`
- **`+5V`** (6 distinct pads): `C1.1`, `D1.1`, `R1.1`, `TP6.1`, `U2.1`, `U2.3`
- **`BATT_M`** (4 distinct pads): `C6.2`, `J3.2`, `U4.6`, `U5.1`
- **`BATT_P`** (4 distinct pads): `J3.1`, `JP1.1`, `R12.1`, `U3.5`
- **`GND`** (47 distinct pads): `C1.2`, `C2.2`, `C3.2`, `C4.2`, `C5.2`, `C7.2`, `C8.2`, `C9.2`, `C10.2`, `C11.2`, `C12.2`, `C13.2`, `J1.A1`, `J1.A12`, `J1.B1`, `J1.B12`, `J1.SH` ×4, `J2.6`, `J2.SH` ×4, `J3.MP` ×2, `J4.2`, `MK1.5` ×4, `MK1.6`, `MK1.9`, `MK2.4`, `MK2.5` ×4, `MK2.6`, `MK2.9`, `R2.2`, `R4.2`, `R5.2`, `R6.2`, `R7.2`, `R11.2`, `SW1.2` ×2, `TP5.1`, `U1.1`, `U1.40`, `U1.41` ×13, `U2.2`, `U3.1`, `U3.3`, `U3.9`, `U5.3`, `U6.2`, `U7.17`, `U7.2`
- **`V3_USB`** (2 distinct pads): `C7.1`, `U7.6`
- **`VBAT`** (5 distinct pads): `C12.1`, `JP1.2`, `L1.1`, `U6.4`, `U6.5`
- **`VBUS`** (9 distinct pads): `C9.1`, `J1.A4`, `J1.A9`, `J1.B4`, `J1.B9`, `U3.4`, `U3.8`, `U7.3`, `U7.9`
- **`BOOT`** (3 distinct pads): `Q2.3`, `TP4.1`, `U1.27`
- **`BTN`** (3 distinct pads): `J4.1`, `SW1.1` ×2, `U1.7`
- **`CC1`** (2 distinct pads): `J1.A5`, `R5.1`
- **`CC2`** (2 distinct pads): `J1.B5`, `R6.1`
- **`DTR`** (3 distinct pads): `Q2.2`, `R8.1`, `U7.12`
- **`DW_CS`** (2 distinct pads): `R7.1`, `U4.2`
- **`DW_OC`** (2 distinct pads): `U4.3`, `U5.4`
- **`DW_OD`** (2 distinct pads): `U4.1`, `U5.6`
- **`DW_VCC`** (3 distinct pads): `C6.1`, `R12.2`, `U4.5`
- **`EN`** (5 distinct pads): `C10.1`, `Q1.3`, `R10.2`, `TP3.1`, `U1.3`
- **`FB`** (3 distinct pads): `R1.2`, `R2.1`, `U6.3`
- **`FET_D12`** (2 distinct pads): `U5.2`, `U5.5`
- **`I2S_SCK`** (3 distinct pads): `MK1.1`, `MK2.1`, `U1.11`
- **`I2S_SD`** (4 distinct pads): `MK1.2`, `MK2.2`, `R11.1`, `U1.9`
- **`I2S_WS`** (3 distinct pads): `MK1.3`, `MK2.3`, `U1.10`
- **`LED_A`** (2 distinct pads): `D2.1`, `R3.2`
- **`LED_R`** (2 distinct pads): `R3.1`, `U1.22`
- **`PROG`** (2 distinct pads): `R4.1`, `U3.2`
- **`Q1_B`** (2 distinct pads): `Q1.1`, `R8.2`
- **`Q2_B`** (2 distinct pads): `Q2.1`, `R9.2`
- **`RTS`** (3 distinct pads): `Q1.2`, `R9.1`, `U7.13`
- **`SD_CS`** (2 distinct pads): `J2.2`, `U1.18`
- **`SD_MISO`** (2 distinct pads): `J2.7`, `U1.21`
- **`SD_MOSI`** (2 distinct pads): `J2.3`, `U1.19`
- **`SD_SCK`** (2 distinct pads): `J2.5`, `U1.20`
- **`SW`** (3 distinct pads): `D1.2`, `L1.2`, `U6.1`
- **`UART_RX`** (3 distinct pads): `TP2.1`, `U1.36`, `U7.4`
- **`UART_TX`** (3 distinct pads): `TP1.1`, `U1.37`, `U7.5`
- **`USB_DM`** (3 distinct pads): `J1.A7`, `J1.B7`, `U7.8`
- **`USB_DP`** (3 distinct pads): `J1.A6`, `J1.B6`, `U7.7`

`MK1.5 ×4` / `MK2.5 ×4` are the four sides of the mic's ground ring pad;
`J1.SH ×4` and `J2.SH ×4` are the connector shield tabs; `U1.41 ×N` is the
module's repeated thermal/ground pad array. Every net on the board has at least
two pads, so there are no dangling nets.

---

## 5. Pin map — ESP32-S3-WROOM-1-N8R2 (U1)

Module pad numbers are **not** GPIO numbers. The firmware sees the GPIO number
on the right.

| Module pad | GPIO | Net | Function |
|---|---|---|---|
| 1 | GND | `GND` | ground |
| 2 | 3V3 supply | `+3V3` | module 3.3 V input, from U2 |
| 3 | EN | `EN` | reset, R10/C10 RC + Q1 |
| 7 | GPIO7 | `BTN` | pause button, to GND, internal pull-up |
| 9 | GPIO16 | `I2S_SD` | mic data in |
| 10 | GPIO17 | `I2S_WS` | mic word select |
| 11 | GPIO18 | `I2S_SCK` | mic bit clock |
| 18 | GPIO10 | `SD_CS` | microSD chip select |
| 19 | GPIO11 | `SD_MOSI` | microSD MOSI |
| 20 | GPIO12 | `SD_SCK` | microSD clock |
| 21 | GPIO13 | `SD_MISO` | microSD MISO |
| 22 | GPIO14 | `LED_R` | recording LED, **active LOW** |
| 27 | GPIO0 | `BOOT` | download-mode strap, pulled up, Q2 pulls low |
| 36 | GPIO44 / RXD0 | `UART_RX` | CH343P TXD → ESP RX |
| 37 | GPIO43 / TXD0 | `UART_TX` | ESP TX → CH343P RXD |
| 40 | GND | `GND` | ground |
| 41 | GND | `GND` | ground |

Unlisted module pads are unused GPIO (pads 4–6, 8, 12–17, 23–26, 28–35, 38)
left unconnected, plus the antenna-side pads. `GPIO15`, `GPIO9` and `GPIO3`
exist on the module but are not used; the firmware's green/blue LEDs are not
populated on this board. `GPIO4` is deliberately unused (it was the abandoned
piezo sensor, not a button).

---

## 6. Pin map — the other ICs

### U3 TP4056 (SOP-8, USB-C Li-ion charger)

| Pin | Name | Net | Note |
|---|---|---|---|
| 1 | TEMP | GND | temperature sensing disabled |
| 2 | PROG | R4 → GND | R4 = 2 kΩ, ~580 mA charge current |
| 3 | GND | GND | |
| 4 | VCC | VBUS | 5 V from USB-C |
| 5 | BAT | BATT_P | to cell + and JP1 |
| 6 | STDBY | LED / open | charge-complete indicator (optional) |
| 7 | CHRG | LED / open | charging indicator (optional) |
| 8 | CE | VBUS | charger enabled |

### U4 DW01A (SOT-23-6, single-cell protector)

| Pin | Name | Net |
|---|---|---|
| 1 | OD | `DW_OD` → U5 gate (discharge FET) |
| 2 | CS | `DW_CS` → R7 1 kΩ to GND (over-current sense) |
| 3 | OC | `DW_OC` → U5 gate (charge FET) |
| 4 | TD | GND (test delay, tied low) |
| 5 | VCC | `DW_VCC` → R12 100 Ω from `BATT_P`, C6 100 nF to `BATT_M` |
| 6 | GND | `BATT_M` |

### U5 FS8205A (SOT-23-6, dual N-MOSFET)

Common-drain pair wired as the DW01A's back-to-back protection switch between
the cell negative (`BATT_M`) and board ground: pad 1 = `BATT_M`, pad 3 = GND,
pads 2/5 are the shared drain (`FET_D12`), pad 4 = `DW_OC`, pad 6 = `DW_OD`.
On an over-current or over-discharge fault it isolates the cell from the load.

### U6 MT3608 (SOT-23-6, boost converter)

| Pin | Name | Net | Note |
|---|---|---|---|
| 1 | SW | `SW` | switching node: L1 and D1 anode |
| 2 | GND | GND | |
| 3 | FB | `FB` | R1/R2 divider, 100 kΩ / 13.7 kΩ → 4.98 V |
| 4 | EN | `VBAT` | on whenever the master switch is closed |
| 5 | IN | `VBAT` | from JP1 |
| 6 | NC | — | not connected |

Boost output goes through D1 (SS14) to `+5V`, with C1/C12 22 µF bulk.

### U2 AP2112K-3.3 (SOT-23-5, 600 mA LDO)

| Pin | Name | Net |
|---|---|---|
| 1 | VIN | +5V |
| 2 | GND | GND |
| 3 | EN | +5V |
| 4 | NC | — |
| 5 | VOUT | +3V3 |

### U7 CH343P (QFN-16, USB → UART)

| Pin | Name | Net | Note |
|---|---|---|---|
| 1 | VIO | +3V3 | IO supply follows the ESP32 rail |
| 2 | GND | GND | |
| 3 | VDD5 / VBUS | VBUS | USB present |
| 4 | TXD | UART_RX | into ESP32 RX |
| 5 | RXD | UART_TX | from ESP32 TX |
| 6 | V3 | V3_USB | internal 3.3 V regulator, C7 decoupling |
| 7 | UD+ | USB_DP | with J1 A6/B6 |
| 8 | UD− | USB_DM | with J1 A7/B7 |
| 9 | VDD5 | VBUS | |
| 12 | DTR | DTR | → Q1 base via R8 |
| 13 | RTS | RTS | → Q2 base via R9 |
| 17 | EPAD | GND | thermal pad, must be soldered |

Auto-reset: `DTR → R8 → Q1` pulls **EN** low, `RTS → R9 → Q2` pulls **BOOT**
low, cross-coupled so the standard esptool reset sequence works. Manual
recovery is available on the `TP1`–`TP7` pads.

### MK1 / MK2 INMP441 (bare LGA-9)

| Pad | Name | Connection |
|---|---|---|
| 1 | SCK | I2S_SCK |
| 2 | SD | I2S_SD (with R11 100 kΩ pull-down) |
| 3 | WS | I2S_WS |
| 4 | L/R | MK1 → +3V3 (**right** channel), MK2 → GND (**left** channel) |
| 5 | GND | GND ring |
| 6 | GND | GND |
| 7 | VDD | +3V3 |
| 8 | CHIPEN | +3V3 (always enabled) |
| 9 | GND | GND |

Both chips share SCK/WS/SD; only L/R differs, which is what makes them a
stereo pair on one I2S bus.

### J1 USB-C (16-pin, top-mounted)

`VBUS` = A4/A9/B4/B9, `GND` = A1/A12/B1/B12 + shield, `CC1` = A5 with R5 5.1 kΩ,
`CC2` = B5 with R6 5.1 kΩ, `D+` = A6/B6, `D−` = A7/B7. No USB-PD, no SuperSpeed
pairs — a plain 5 V sink, so a USB-A→C cable also works.

### J2 microSD, J3 battery, JP1, J4, SW1

- `J2` microSD in SPI mode: CS/MOSI/SCK/MISO = GPIO10/11/12/13, 3.3 V logic.
- `J3` JST-PH 2-pin: 1 = `BATT_P` (cell +), 2 = `BATT_M` (cell −, through protection).
- `JP1` 2-pin wire port for the master power switch: 1 = `BATT_P`, 2 = `VBAT`.
- `J4` 2-pin wire port for the external pause button, parallel with `SW1`, on `BTN`/`GND`.
- `SW1` the on-board pause button, same `BTN`/`GND` net.

---

## 7. Bill of materials

| Ref | Value | Package | Notes |
|---|---|---|---|
| BAT1 | LiPo_800mAh | BATTERY_800mAh | 800 mAh pouch cell — mechanical model only, not soldered |
| C1 | 22uF | C_0805_2012Metric | 22 µF ceramic, 10 V or better (0805) |
| C2 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C3 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C4 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C5 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C6 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C7 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C8 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C9 | 1uF | C_0603_1608Metric | 1 µF ceramic, 16 V (0603) |
| C10 | 1uF | C_0603_1608Metric | 1 µF ceramic, 16 V (0603) |
| C11 | 100nF | C_0603_1608Metric | 100 nF ceramic, 25 V (0603) |
| C12 | 22uF | C_0805_2012Metric | 22 µF ceramic, 10 V or better (0805) |
| C13 | 10uF | C_0805_2012Metric | 10 µF ceramic, 10 V or better (0805) |
| D1 | SS14 | D_SMA | 1 A 40 V Schottky, SMA |
| D2 | LED_REC | LED_0603_1608Metric | red 0603 LED, recording indicator (active LOW) |
| J1 | USB_C_16P | USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal | 16-pin USB-C receptacle, top mount, 5 V sink only |
| J2 | microSD | microSD_HC_Hirose_DM3D-SF | push-push microSD socket, SPI mode |
| J3 | JST_PH_2P_BAT | J3 | JST-PH 2-pin battery connector, SMD |
| J4 | PAUSE_BTN_PORT | J4 | 2-pin THT wire port, external pause button |
| JP1 | PWR_SW_PORT | JP1 | 2-pin THT wire port, master power switch |
| L1 | 10uH | L1 | 10 µH power inductor, ≥ 1 A saturation |
| MK1 | INMP441_TOP | INMP441 | bare I2S MEMS mic, bottom port, LGA-9 |
| MK2 | INMP441_FRONT | INMP441 | bare I2S MEMS mic, bottom port, LGA-9 |
| Q1 | MMBT3904 | SOT-23 | NPN SOT-23, auto-reset transistor |
| Q2 | MMBT3904 | SOT-23 | NPN SOT-23, auto-reset transistor |
| R1 | 100k | R_0603_1608Metric | boost feedback divider / mic data pull-down, 1 % |
| R2 | 13.7k | R_0603_1608Metric | boost feedback divider, 1 % |
| R3 | 220R | R_0603_1608Metric | LED series resistor, 1 % |
| R4 | 2k | R_0603_1608Metric | charge-current set (I = 1200/R), 1 % |
| R5 | 5.1k | R_0603_1608Metric | USB-C CC pull-down, 1 % |
| R6 | 5.1k | R_0603_1608Metric | USB-C CC pull-down, 1 % |
| R7 | 1k | R_0603_1608Metric | protection sense resistor, 1 % |
| R8 | 10k | R_0603_1608Metric | auto-reset base / EN pull-up, 1 % |
| R9 | 10k | R_0603_1608Metric | auto-reset base / EN pull-up, 1 % |
| R10 | 10k | R_0603_1608Metric | auto-reset base / EN pull-up, 1 % |
| R11 | 100k | R_0603_1608Metric | boost feedback divider / mic data pull-down, 1 % |
| R12 | 100R | R_0603_1608Metric | protection VCC filter resistor, 1 % |
| SW1 | PAUSE_BTN | SW_SPST_TL3342 | tactile switch, 3 × 4 mm |
| TP1 | UART_TX | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| TP2 | UART_RX | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| TP3 | EN | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| TP4 | BOOT | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| TP5 | GND | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| TP6 | +5V | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| TP7 | +3V3 | TestPoint_Pad_D1.5mm | 1.5 mm test pad, 1 mm drill |
| U1 | ESP32-S3-WROOM-1-N8R2 | ESP32-S3-WROOM-1 | ESP32-S3 module, 8 MB flash / 2 MB PSRAM, PCB antenna, 3.3 V |
| U2 | AP2112K-3.3 | SOT-23-5 | 600 mA LDO, 3.3 V fixed |
| U3 | TP4056 | SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm | 1 A linear Li-ion charger, ESOP-8 (solder the thermal pad) |
| U4 | DW01A | SOT-23-6 | single-cell Li-ion protection IC |
| U5 | FS8205A | SOT-23-6 | dual N-MOSFET, DW01A companion |
| U6 | MT3608 | SOT-23-6 | 2 A, 1.2 MHz boost converter |
| U7 | CH343P | QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm | USB→UART bridge, 0.5 mm QFN-16 (solder the EPAD) |

Passives are 0603 unless the package column says 0805. `BAT1` is not a
purchased part — it is the 3D placeholder for the cell, which connects through
`J3`.

---

## 8. Assembly order

1. **Bottom side first** (it has the two mics): `MK1`, `MK2`, then the bottom
   passives, then reflow. Do not plug the 0.65 mm acoustic holes with paste —
   keep the stencil apertures for those pads only.
2. **Top side**: `U7` (QFN-16), `U1` (module), `U3`, `U4`, `U5`, `U6`, `U2`,
   `J1`, `J2`, `L1`, `D1`, then all 0402/0603 passives, LEDs, `SW1`, `TP1`–`TP7`.
3. **Through-hole / connectors last**: `JP1`, `J4`, and the `J3` battery lead.
4. **Never reflow the cell.** Connect the battery after all soldering and after
   the first power-up checks below.

## 9. Bring-up checklist

1. No battery, no cell. USB-C in. Measure **VBUS = 5 V**, then **+5V ≈ 5 V** at
   the boost output (needs JP1 closed and a cell or bench supply on `BATT_P`).
2. Measure **+3V3 = 3.3 V** at `U2` pin 5. Check quiescent current is sane.
3. Connect a bench supply set to 3.7 V / 100 mA on `BATT_P`/`GND` (protection
   is between `BATT_M` and GND — do not bypass it when testing the real cell).
4. Plug USB-C into a PC: it should enumerate as a CH343 serial port.
5. Flash: `esptool.py --chip esp32s3 write_flash ...` or the Arduino IDE; verify
   auto-reset works without pressing BOOT.
6. Serial console at 115200 baud — expect boot log.
7. Mic check: stream I2S, confirm MK1 lands on the **right** channel and MK2 on
   the **left** (L/R strapping: MK1 → +3V3, MK2 → GND).
8. SD check: mount a FAT32 card, confirm read/write.
9. Button: `BTN` reads HIGH idle, LOW when pressed.

---

## 10. Mechanical / enclosure constraints

- Overall outline **40 × 50 mm**, all parts inside it; tallest parts on the
  bottom are the mics (1.0 mm) and the battery lead.
- Top-side height is dominated by `J1` USB-C (3.2 mm) and `J2` microSD (1.5 mm);
  keep the enclosure's top wall ≥ 4 mm above the board there.
- The battery (≈ 37 × 25 × 5 mm pouch) sits behind the board; the two mic
  acoustic holes must stay clear of it — route the battery lead around, not over
  the holes at `(20, 4)` and `(20, 46)`.
- Mouth-facing port: over MK1 (top of board). World-facing port: over MK2
  (bottom of board). The enclosure must not seal either one; the firmware
  `BAFFLE_MIN_DIFF_DB = -2.0` veto depends on the pressure difference.

---

## 11. Repro / regeneration

The board is code-generated, no schematic:

```bash
python -B build_pcb.py        # place 53 footprints + assign 38 nets -> .kicad_pcb
python -B route_pcb.py        # hybrid A* router: tracks, vias, GND pours
python -B make_labels.py      # descriptive silkscreen text (keeps real refs/values)
python -B make_component_map.py
kicad-cli pcb drc --severity-all --output drc_report.txt brain2_pendant.kicad_pcb
```

Expected: `Found 0 violations`, `Found 0 unconnected items`.

---

## 12. Open points

- **No schematic** exists; this document plus the netlist is the schematic.
- The WROOM variant is assumed to be `ESP32-S3-WROOM-1` (PCB antenna). If the
  physical part is `-1U` (IPEX), the antenna keep-out changes.
- Cell dimensions are from `COMP_DIMS.MD` (37 × 25 × 5 mm) but were described
  by the owner as "almost square" — confirm against the real cell.
- v2 mic geometry (DY = 42 mm) changes TDoA distributions; detection thresholds
  must be re-fitted before this board replaces the current pendant.

---

*Generated 2026-12-07 from `brain2_pendant.kicad_pcb`.*
