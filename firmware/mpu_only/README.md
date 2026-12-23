# MPU-only test (DOIT ESP32-S3 N8R2 + MPU6050, no mic yet)

> Prove the collarbone spot shakes when YOU speak and stays flat when others speak.
> 4 wires, USB power, Arduino IDE. 30 minutes.

## 1. Wiring — your 8-pin module, only 5 connect

Your module (GY-521 style: VCC GND SCL SDA XDA XCL AD0 INT) — connect these:

| MPU6050 pin | ESP32-S3 pin | Rule |
|---|---|---|
| VCC | 3V3 | **3.3V ONLY. 5V kills the sensor.** |
| GND | GND (any) | — |
| SDA | GPIO5 | Data (moved from GPIO8 — 8/9 died on this board, see §6) |
| SCL | GPIO6 | Clock (moved from GPIO9) |
| AD0 | GND (same rail) | Forces address 0x68 the sketch expects |

Leave these **empty** (tape the ends so they don't touch anything):

| MPU6050 pin | Why empty |
|---|---|
| XDA, XCL | Aux bus for an external compass — not used |
| INT | Interrupt pin — sketch doesn't need it |

```mermaid
flowchart LR
  subgraph ESP["DOIT ESP32-S3 N8R2"]
    P3V3["3V3"]
    PGND["GND"]
    PSDA["GPIO5 SDA"]
    PSCL["GPIO6 SCL"]
  end
  subgraph MPU["MPU6050 module"]
    MVCC["VCC"]
    MGND["GND"]
    MSDA["SDA"]
    MSCL["SCL"]
    MAD0["AD0"]
  end
  P3V3 --- MVCC
  PGND --- MGND
  PSDA --- MSDA
  PSCL --- MSCL
  MAD0 --- MGND
```

ASCII fallback (same thing):

```
MPU6050 VCC ── 3V3 (ESP, never 5V)
MPU6050 GND ── GND (ESP) ── MPU6050 AD0
MPU6050 SDA ── GPIO5 (ESP)
MPU6050 SCL ── GPIO6 (ESP)
```

Flat side of the MPU against skin, Z-axis pointing into skin (see §4).

## 2. Arduino IDE setup (once)

1. File → Preferences → Additional boards manager URLs, add:
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
2. Tools → Board → Boards Manager → install **esp32 by Espressif**.
3. Tools → Board → esp32 → **ESP32S3 Dev Module**.
4. Tools settings: USB CDC On Boot → **Enabled**, Flash Size → **8MB**, PSRAM → **QSPI / Enabled**, CPU → 240 MHz. Leave the rest default.
5. Open `mpu_only.ino` from this folder. No sensor libraries needed (raw-register driver talks to 6050 and 6500/9250 clones alike). Tools → Port → your COM port (data cable, not charge-only). Upload (if it waits: hold BOOT, tap RESET, release BOOT).
7. Tools → Serial Monitor → **115200 baud**. You should see `# ok: MPU6050 found` then CSV lines.

## 3. What the numbers mean

Each line: `t_ms,ax,ay,az,gx,gy,gz`. Accel in m/s². Sitting still, one accel axis reads ~9.8 (gravity) and the line looks flat. When YOU hum/count with the sensor on your throat or collarbone, the trace gets fuzzy/thick — that fuzz is your voice buzz. Partner speaking should leave YOUR trace flat.

Tip: Tools → Serial Plotter shows the fuzz visually better than numbers.

## 4. The 5-minute test (same script, 3 mounts) — logger does the writing

Nub: stick a 5–8 mm silicone/eraser foot on the MPU back so it presses a 1-cm skin spot (not shirt). Tape snug, no bouncing.

You do NOT copy-paste fast numbers. A logger saves everything and shows one slow fuzz number:

```powershell
# from the repo root, Serial Monitor CLOSED (one program per COM port):
# first time only:
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
# every run:
.venv\Scripts\python.exe tools\log_serial.py --port COM5 --mount collar
# first 5 s stay silent (floor), then count 1-20. Ctrl+C stops.
```

One run per step (`--mount desk|throat|collar|partner|walk`). Files land in `captures/<mount>_<time>.csv` — that folder IS the Phase 0a evidence.

1. **Desk baseline:** `--mount desk`, sensor flat on table, silent 30 s. Note the floor fuzz.
2. **Throat:** `--mount throat`, nub on front throat beside Adam's apple. Count 1–20 aloud. Expect big peak. This is the ceiling.
3. **Collarbone PRODUCT:** `--mount collar`, nub on collarbone under collar (try center, then 3 cm right toward jaw — separate runs). Count 1–20 same loudness. Compare peak vs step 2.
4. **Partner:** `--mount partner`, you silent, partner counts aloud 20 cm away. Should stay near floor. Fuzz here = mistag risk.
5. **Walk:** `--mount walk`, sensor on collarbone, walk in place silent. Wobble ok if clearly below step-3 peak.

## 5. Pass or fail (logger prints it: peak/floor)

- PASS (≥5x) → collarbone peak obviously above desk/partner/walk. Next: full tag firmware (mic joins, threshold auto-tags).
- WEAK (2–5x) → barely above walking. Try: tighter mount, side-near-jaw spot, louder count, reseat wires. Re-run.
- FAIL (~1x) → collarbone looks like desk even speaking loudly. Note the spot → we trigger piezo Plan B, same shell.

## 6. Troubleshooting

- `MPU6050 not found` → VCC on 3V3 (not 5V)? GND connected? SDA→5, SCL→6 (not swapped)? AD0→GND? Reseat Dupont wires (90% of failures), try another cable, re-upload.
- No COM port → charge-only USB cable. Swap cable. Install CP210x/CH343 driver if Device Manager shows unknown device.
- Numbers frozen/flat while tapping sensor → wrong address or loose SDA/SCL. Wiggle-test each wire.
- Upload hangs → hold BOOT, tap RESET, release BOOT after upload starts.
