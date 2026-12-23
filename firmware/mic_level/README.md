# Close-talk mic test (DOIT ESP32-S3 N8R2 + INMP441, no new parts)

> Measure the owner-vs-partner loudness GAP at collar height. Your mouth is
> ~15 cm from the band; other people are 1 m+ away — physics says you should
> read several times louder. If the gap holds, the product needs no skin
> contact at all. 20 minutes.

## 1. Wiring — 6 wires, all 3.3V

| INMP441 pin | ESP32-S3 pin | Rule |
|---|---|---|
| VDD | 3V3 | **3.3V ONLY. 5V kills it.** |
| GND | GND (any) | — |
| SD | GPIO16 | Sound data |
| WS | GPIO17 | Timing |
| SCK | GPIO18 | Clock |
| L/R | GND (same rail) | GND = left channel, what the sketch listens to |

```mermaid
flowchart LR
  subgraph MIC["INMP441"]
    MVDD["VDD"]
    MGND["GND"]
    MSD["SD"]
    MWS["WS"]
    MSCK["SCK"]
    MLR["L R"]
  end
  subgraph ESP["DOIT ESP32-S3 N8R2"]
    P3V3["3V3"]
    PGND["GND"]
    P16["GPIO16"]
    P17["GPIO17"]
    P18["GPIO18"]
  end
  MVDD --- P3V3
  MGND --- PGND
  MSD --- P16
  MWS --- P17
  MSCK --- P18
  MLR --- PGND
```

ASCII fallback (same thing):

```
INMP441 VDD ── 3V3 (ESP, never 5V)
INMP441 GND ── GND (ESP) ── INMP441 L/R
INMP441 SD  ── GPIO16 (ESP)
INMP441 WS  ── GPIO17 (ESP)
INMP441 SCK ── GPIO18 (ESP)
```

Mount for bench: tape the mic **high on your collar/shirt near the jaw, port hole facing up toward your mouth**. Exact product position comes later; now we want best case.

## 2. Upload (same board, no extra libraries)

Same Arduino setup (ESP32S3 Dev Module, USB CDC On Boot Enabled). The sketch uses the core's bundled `ESP_I2S` library — nothing to install. Open `mic_level.ino`, Port → COM, Upload. Serial Monitor at 115200 should print:

```
# ambient=0.001234 ok (mic alive — snap fingers near it to see rms jump)
```

- `ambient` tiny but non-zero = alive. Snap fingers by the mic: numbers jump.
- `ambient=0.000000 SILENT` = wiring wrong (recheck table, reseat Duponts).

## 3. Test — same 15 s logger runs, four of them

Close Serial Monitor first, from the project folder:

```powershell
.venv\Scripts\python.exe tools\log_serial.py --port COM5 --mount owner
```

First 5 s at normal room (floor), then the step, Ctrl+C. One run each, **same loudness, same room**:

1. `--mount owner` — YOU count 1–20, mic on your collar facing your mouth.
2. `--mount partner` — PARTNER counts 1–20 from ~1 m away, facing you, same volume. You silent.
3. `--mount walk` — mic on collar, walk in place silent 10 s (clothing/footstep noise check).
4. `--mount rub` — silent, slide the shirt collar over/around the mic 10 s (clothing test).

## 4. Pass or fail (I compute the dB gap from your files)

- Send me the four files. Gap = 20·log10(owner ÷ partner) on sustained means.
- **≥10–12 dB sustained** → proximity ships the product alone. Contact sensor becomes an optional upgrade, not a dependency.
- **6–10 dB** → usable with a spectral (bass-boost) gate added; retest with it.
- **<6 dB** → collar air-mic can't separate reliably → back to contact sensing (piezo at mastoid winner) or dual contact+air ratio.

## 5. Troubleshooting

- `ambient=0.000000 SILENT` → L/R floating (tie firmly to GND), SD/WS/SCK swapped, VDD on 3V3?
- Numbers frozen while clapping → wrong slot (L/R must be GND) or loose SD wire.
- Upload hangs → hold BOOT, tap RESET, release BOOT after upload starts.
- Loud hiss/buzz in rms → USB charger noise; unplug laptop charger.
