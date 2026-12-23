# Single-Board Pendant — BOM + 40 × 50 mm PCB (2026-11-21)

> This board is a real KiCad design (`PCB/build_pcb.py`, `PCB/brain2_pendant.kicad_pcb`):
> **53 footprints, 38 nets**, 40 mm wide × 50 mm tall, 2-layer. All parts below are
> placed directly on it. Battery is a mechanical footprint on the back (taped to
> the enclosure, hand-soldered to J3); power switch and EN/BOOT buttons are covered
> by JP1 and the CH343P auto-reset circuit.
>
> Firmware pins are authoritative — see `PCB/PIN_MAP.md`: mic 16/17/18 (module
> pads 9/10/11), SD 12/13/11/10, **pause button GPIO7** (GPIO4 was the abandoned
> piezo — do not use), **recording LED GPIO14 active-LOW** (module pad 22).

---

## 1. Footprint inventory (53)

| Group | References | Count |
|---|---|---|
| ICs / module | U1, U2, U3, U4, U5, U6, U7 | 7 |
| Microphones | MK1, MK2 (bare INMP441 LGA-9, on B.Cu) | 2 |
| Connectors / ports | J1 (USB-C), J2 (microSD), J3 (battery JST), J4 (button), JP1 (power switch) | 5 |
| Switch / battery | SW1 (tactile), BAT1 (mechanical, no copper) | 2 |
| Diode / LED / inductor | D1 (SS14), D2 (LED_REC), L1 (10 µH) | 3 |
| Transistors | Q1, Q2 (MMBT3904) | 2 |
| Capacitors | C1–C13 | 13 |
| Resistors | R1–R12 | 12 |
| Test pads | TP1–TP7 | 7 |
| **Total** | | **53** |

The 38 nets are: `GND`, `+3V3`, `+5V`, `VBUS`, `BATT_P`, `BATT_M`, `VBAT`,
`DW_VCC`, `DW_OD`, `DW_OC`, `DW_CS`, `FET_D12`, `SW`, `FB`, `PROG`, `V3_USB`,
`I2S_SCK`, `I2S_WS`, `I2S_SD`, `SD_CS`, `SD_SCK`, `SD_MOSI`, `SD_MISO`,
`BTN`, `LED_R`, `LED_A`, `UART_TX`, `UART_RX`, `EN`, `BOOT`, `USB_DP`,
`USB_DM`, `CC1`, `CC2`, `DTR`, `RTS`, `Q1_B`, `Q2_B`.

---

## 2. BOM

| Ref | Part | Package / value | Qty | Notes |
|---|---|---|---|---|
| U1 | ESP32-S3-WROOM-1-N8R2 | castellated module 18 × 25.5 mm | 1 | 8 MB flash + 2 MB PSRAM; antenna keep-out at module end |
| U2 | AP2112K-3.3 | SOT-23-5 | 1 | 5 V → 3.3 V LDO for module / SD / mics |
| U3 | TP4056 | ESOP-8 (with EP) | 1 | Li-ion charger; PROG = R4 2 kΩ (≈580 mA) |
| U4 | DW01A | SOT-23-6 | 1 | Cell protection IC |
| U5 | FS8205A | SOT-23-6 | 1 | Dual FET, isolates BATT_M from GND on fault |
| U6 | MT3608 | SOT-23-6 | 1 | 3 → 5 V boost, 1.2 MHz |
| U7 | CH343P | QFN-16 (1EP) | 1 | USB-UART bridge + DTR/RTS auto-reset |
| MK1, MK2 | INMP441 | **LGA-9, 4.72 × 3.76 × 1.00 mm** | 2 | Bare chips on B.Cu; **0.65 mm NPTH** port at centre; L/R → +3V3 / GND |
| J1 | USB Type-C receptacle | 16-pin SMD, top-mount | 1 | CC1/CC2 → 5.1 kΩ to GND (R5/R6) |
| J2 | microSD holder | push-pull, 8+1 pin | 1 | Rotated 90°, card mouth at board edge |
| J3 | JST-PH 2.0 receptacle | SMD, back side | 1 | Cell connection (1=BATT_P, 2=BATT_M) |
| J4 | Pause button port | 2-pin 2.54 mm THT | 1 | GPIO7 ↔ GND, parallel with SW1; hand-soldered, excluded from SMT |
| JP1 | Power switch port | 2-pin 2.54 mm THT | 1 | SPST between BATT_P and VBAT; jumper if no switch |
| SW1 | Tactile button | 6 × 6 mm SMD | 1 | On-board pause/resume, GPIO7 |
| BAT1 | Li-Po 800 mAh | bare leads → J3, mechanical footprint only | 1 | Taped to enclosure, back side; no copper, excluded from SMT |
| D1 | Schottky diode | SS14 (SMA) | 1 | Boost output diode |
| D2 | LED (red) | 0603 | 1 | Recording indicator, active-LOW on GPIO14 |
| L1 | Power inductor | 10 µH, ~4 × 4 mm, ≥1 A | 1 | MT3608 boost inductor |
| Q1, Q2 | NPN transistor | MMBT3904 SOT-23 | 2 | Cross-coupled auto-reset (1=B, 2=E, 3=C) |
| C1, C12 | Bulk capacitor | 22 µF 0805 | 2 | +5 V / VBAT bulk |
| C13 | Bulk capacitor | 10 µF 0805 | 1 | +3V3 bulk |
| C2–C11 | Decoupling capacitor | 100 nF / 1 µF 0603 | 10 | Mic, SD, module, CH343P, DW01A, EN |
| R1, R2 | Feedback resistor | 100 kΩ / 13.7 kΩ 0603 | 2 | MT3608 divider → +5.00 V |
| R3 | LED current limit | 220 Ω 0603 | 1 | D2 series resistor |
| R4 | PROG resistor | 2 kΩ 0603 | 1 | TP4056 charge current |
| R5, R6 | CC pull-down | 5.1 kΩ 0603 | 2 | USB-C CC1 / CC2 |
| R7 | Sense resistor | 1 kΩ 0603 | 1 | DW01A CS to GND |
| R8, R9 | Base resistor | 10 kΩ 0603 | 2 | Auto-reset Q1 / Q2 base |
| R10 | Pull-up resistor | 10 kΩ 0603 | 1 | EN → +3V3 |
| R11 | Pull-down resistor | 100 kΩ 0603 | 1 | I2S_SD tri-state bias |
| R12 | Supply resistor | 100 Ω 0603 | 1 | BATT_P → DW01A VCC |
| TP1–TP7 | Test pad | D1.5 mm | 7 | UART_TX/RX, EN, BOOT, GND, +5V, +3V3 |

---

## 3. Shared rails (no duplicated parts)

- Cell (J3) → TP4056 (+ DW01A/FS8205A) → `BATT_P` → JP1 → `VBAT`.
- `VBAT` → MT3608 + L1 + SS14 → **`+5V`** rail (+ R1/R2 divider).
- `+5V` → AP2112K-3.3 → **`+3V3`** rail → WROOM-1, SD and both mics (never 5 V to mic).
- USB-C `VBUS` feeds the charger and CH343P; CC1/CC2 pulled down via R5/R6.
- One B.Cu GND plane replaces the perfboard's black jumper wires.

---

## 4. Power note

Feeding the WROOM-1 from a single LDO off the cell would make the MT3608 boost
optional (SD also runs at 3.3 V). The boost is kept as requested; it can be made
DNI later if the smallest/cheapest board is preferred.

---

## 5. Still open before fab

1. Exact **battery L×W×T** — must fit on the back within the 40 × 50 mm outline.
2. **Antenna variant** — PCB-trace WROOM-1 assumed; WROOM-1U (IPEX) changes keep-out.
3. Confirm the enclosure provides the top/front mic exposure the front-baffle
   veto depends on, and routes both 0.65 mm port holes to open air.
