# Netlist diff — working perfboard vs. 53-footprint PCB

Side-by-side verification of the **working perfboard build** (`PENDANT_PERFBOARD.md`
+ shipped firmware `ShipV1/firmware/pendant_v1/pendant_v1.ino`) against the
**datasheet-verified PCB netlist** (`PCB/build_pcb.py`).

Legend: **Match** = same electrical function; **Equivalent** = same function,
different part/implementation; **Delta** = intentional change; **Stale doc** =
perfboard markdown is out of date, the firmware + PCB agree.

Where the historical perfboard notes conflict with the shipped firmware, the
**firmware and PCB are authoritative** (documented in `PCB/PIN_MAP.md`).

---

## 1. Power / charging

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| USB input | TP4056 Type-C port faces outward, charge while cased (`PERF §2 #16`, `§7`) | `J1` USB-C 16-pin: `VBUS` on A4/B4/A9/B9, CC1=A5 via **R5 5.1 kΩ**, CC2=B5 via **R6 5.1 kΩ** to GND | Match (+ CC pull-downs per USB-C spec) |
| Charger | TP4056 module ("with protection / DW01 long board") | `U3` TP4056 ESOP-8; pin 4=`VBUS`, pin 5=`BATT_P`, pin 8 CE=`VBUS`, pin 2 PROG ← **R4 2 kΩ** (≈580 mA) | Match (module → discrete IC) |
| Cell | 800 mAh bare, cell → charger B+/B−, no solder on tabs (`PERF §2 #14`, `§7`) | `J3` JST-PH: 1=`BATT_P`, 2=`BATT_M`; `BAT1` mechanical footprint on B.Cu (no copper, hand-soldered) | Match |
| Master power switch | Charge without opening the stack; OUT-pad parks alone as USB bench rail (`PERF §7`) | `JP1`: 1=`BATT_P` (stays live for charging), 2=`VBAT` (load only); SPST, jumper if unused | Match |

## 2. Protection

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| Protection IC | DW01 protection on the TP4056 module (`PERF §2 #14`, `§7`) | `U4` DW01A + `U5` FS8205A; pin 2 CS ← **R7 1 kΩ** to GND, pin 5 VCC ← **R12 100 Ω** from `BATT_P` (**C6 100 nF** to `BATT_M`) | Match |
| Cell negative | Charger B− shared with system GND | `BATT_M` isolated from GND by FS8205A (`U5` 1=`BATT_M`, 3=GND, 4=`DW_OC`, 6=`DW_OD`) | Match |

## 3. Boost / 3.3 V LDO

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| 5 V boost | XL6009 adjustable, set **5.00 V** no-load before wiring (`PERF §7`, `§2 #2`) | `U6` MT3608 + `L1` 10 µH + `D1` SS14; **R1 100 kΩ / R2 13.7 kΩ** divider → `+5V` (≈4.98 V); C1/C12 22 µF bulk | Equivalent (same 5 V rail; MT3608 chosen per user answer) |
| 3.3 V rail | ESP devkit 3V3 pin (onboard LDO) → mic VDD only | `U2` AP2112K-3.3: VIN/EN=`+5V`, VOUT=`+3V3`; C13 10 µF. Feeds module, SD and mics | Match (external LDO added) |

## 4. ESP32-S3-WROOM-1 (U1)

| Function | Perfboard + firmware | PCB netlist (module pad) | Status |
|---|---|---|---|
| Module | DOIT ESP32-S3 N8R2 devkit | `U1` ESP32-S3-WROOM-1-N8R2 (castellated) | Match |
| I2S SD / WS / SCK | GPIO16 / 17 / 18 (`ino` 52–54) | pads **9 / 10 / 11** = `I2S_SD` / `I2S_WS` / `I2S_SCK` | Match |
| SD CS / MOSI / SCK / MISO | GPIO10 / 11 / 12 / 13 (`ino` 58–61) | pads **18 / 19 / 20 / 21** = `SD_CS` / `SD_MOSI` / `SD_SCK` / `SD_MISO` | Match |
| Pause button | `PERF` says GPIO4; firmware `PIN_BTN = 7` (`ino` 64) | pad **7** = `BTN` | **Stale doc** — firmware + PCB agree GPIO7 |
| Recording LED | `PERF` says GPIO7 LED; firmware `PIN_R = 14` (`ino` 65) | pad **22** = `LED_R` | **Stale doc** — firmware + PCB agree GPIO14 |
| UART0 | devkit USB-UART | pads **36 / 37** = `UART_RX` / `UART_TX` (RXD0 / TXD0) | Match |
| Enable / boot | devkit RST / BOOT | pad **3** = `EN`, pad **27** = `BOOT` | Match |
| Power / ground | devkit 5V / 3V3 / GND pins | pad 2=`+3V3`, pads 1/40/41=`GND` | Match |
| RGB LED | firmware `PIN_G = 15`, `PIN_B = 9` | not populated (only D2 red LED) | Delta — green/blue LEDs unused on PCB |

## 5. Dual INMP441 I2S

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| Mic count | `PERF`: one INMP441 breakout; firmware reads two channels `raw_front` / `raw_top` (`ino` 747–756) | `MK1` + `MK2`, two bare mics | Delta — PCB adds the second mic the firmware already expects |
| Package | ~1.5 cm breakout module | Bare **INMP441 LGA-9, 4.72 × 3.76 × 1.00 mm** on B.Cu | Equivalent |
| Acoustic port | breakout carrier hole | **0.65 mm NPTH** at footprint centre: MK1 (20, 4), MK2 (20, 46) | Match (hole moved onto main PCB) |
| Pin map | module-level VDD/GND/SD/WS/SCK/L-R | 1=SCK, 2=SD, 3=WS, 4=L/R, 5/6/9=GND, 7=VDD, 8=CHIPEN→+3V3 | Match (datasheet DS-INMP441-00 Rev 1.1) |
| L/R slot strapping | L–R jumpered to GND (single left slot) | MK1 L/R → `+3V3` (right), MK2 L/R → `GND` (left) | Delta — splits the two mics into the two I2S slots |
| Data bus | 3 short runs GPIO16/17/18 `PERF §2 #5–7` | shared `I2S_SCK` / `I2S_WS` / `I2S_SD` + **R11 100 kΩ** pull-down on `I2S_SD` | Match + tri-state bus bias added |

## 6. microSD SPI

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| Signals | SCK=12, MISO=13, MOSI=11, CS=10 (`ino` 58–61) | `J2` pad 5=`SD_SCK`, 7=`SD_MISO`, 3=`SD_MOSI`, 2=`SD_CS` | Match |
| Card VCC | 5 V rail (`PERF §2 #2`) | `+3V3` (`J2` pad 4) | Delta — SD powered at 3.3 V on PCB |
| Card access | slot overhangs board edge (`PERF §4`) | `J2` rotated 90°, card mouth at right edge | Match |

## 7. Pause button

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| GPIO | `PERF` says GPIO4; firmware GPIO7 `INPUT_PULLUP`, short press toggles pause (`ino` 64, 912–923) | pad 7 = `BTN` | **Stale doc** — firmware + PCB agree GPIO7 |
| Hardware | external tactile button, leg 2 to GND (`PERF §2 #12`) | `SW1` on-board tactile (4.5, 36) + `J4` 2-pin enclosure port (14.5, 45.5), both NO to GND, in parallel | Match (+ both options provided) |

## 8. Recording LED

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| GPIO | `PERF` says GPIO7 via 220 Ω; firmware `PIN_R = 14`, LED active-LOW (`ino` 65, 156–161) | pad 22 = `LED_R` → **R3 220 Ω** → D2 cathode | **Stale doc** — firmware + PCB agree GPIO14 |
| Polarity | `PERF` draws LED+ via resistor (active-high) | Common-anode: D2 pad 2 → `+3V3`, pad 1 → `LED_A` → R3 → `LED_R` (active-LOW) | **Stale doc** — PCB matches firmware active-LOW |
| Count | one reserve LED (`PERF §2 #13`) | one populated LED (`D2`) | Match |

## 9. CH343P auto-reset

| Item | Perfboard + firmware | PCB netlist | Status |
|---|---|---|---|
| USB-UART bridge | devkit onboard USB-UART (COM port) | `U7` CH343P QFN-16: pad 1=`+3V3`, 2/17=GND, 3/9=`VBUS`, 6=`V3_USB` (C7), 7=`USB_DP`, 8=`USB_DM` | Equivalent (discrete bridge) |
| Serial pins | devkit UART0 to ESP | `U7` 4 TXD → `UART_RX`, 5 RXD ← `UART_TX` | Match |
| DTR / RTS | devkit DTR/RTS auto-download circuit | `U7` 12=`DTR`, 13=`RTS` | Match |
| Reset transistors | devkit cross-coupled pair | `Q1`/`Q2` MMBT3904; **R8/R9 10 kΩ** base resistors, **R10 10 kΩ** EN pull-up, **C10 1 µF** EN RC delay | Equivalent (discrete) |
| Recovery pads | devkit USB reflash | `TP1`–`TP7`: UART_TX/RX, EN, BOOT, GND, +5V, +3V3 | Match |

---

## Summary of intentional differences / stale perfboard notes

1. **Pause button GPIO4 → GPIO7** — perfboard Rev A/B notes are stale; the shipped
   firmware uses GPIO7 and the PCB routes pad 7. GPIO4 was the abandoned piezo.
2. **LED GPIO7 → GPIO14, active-LOW** — perfboard reserve note is stale; firmware
   uses GPIO14 common-anode, PCB matches with R3 220 Ω.
3. **Two mics instead of one** — firmware already decodes a stereo front/top pair;
   PCB adds MK2 and straps L/R to opposite slots (R11 biases the shared SD line).
4. **Boost XL6009 → MT3608** — same 5 V rail, part swapped per user choice.
5. **microSD VCC 5 V → 3.3 V** — PCB powers the card from the `+3V3` rail.
6. **Discrete protection, bridge and power switch** — TP4056+DW01A+FS8205A,
   CH343P + Q1/Q2, and JP1 replace the corresponding perfboard modules/wires.
