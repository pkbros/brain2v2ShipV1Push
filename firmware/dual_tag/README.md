# Dual-stream owner-gate test (DOIT ESP32-S3 N8R2 + MPU mastoid + INMP441 air)

> **HISTORICAL EXPERIMENT — the premise was abandoned.** Motion-sensor owner
> gating did not survive testing (speak 2.3x, but walk 6.1x and chew 8.7x on
> the same sensor), so the product moved to two air mics and arrival time.
> See `brain2v2.md` §2 and `firmware/dual_mic_rec_v4/`.

> The jaw run showed: speak IS visible in jaw motion (2.3x), but so are walk
> (6.1x) and chew (8.7x @20-85 Hz). No single threshold survives that. The gate
> that does: **jaw moving AND mic hearing speech = owner. Either alone = not.**
> This sketch streams BOTH sensors on ONE clock so the conjunction is testable.

## 1. Wiring — both tables at once (11 wires, all 3.3V)

MPU: VCC→3V3 (**never 5V**), GND→GND, SDA→GPIO5, SCL→GPIO6, AD0→GND.
XDA/XCL/INT empty. Mic: VDD→3V3, GND→GND, SD→GPIO16, WS→GPIO17, SCK→GPIO18,
L/R→GND. (Full diagrams live in `firmware/mpu_only/README.md` and
`firmware/mic_level/README.md`.)

Mount: MPU taped on **mastoid** (same as jaw run); mic high on collar near
jaw facing mouth (same as mic runs). One ESP on the desk between them —
bench jumpers reach both.

## 2. Upload (same board, no extra libraries)

`dual_tag.ino`, Port → COM, Upload. Serial Monitor at 115200 should print:

```
# MPU WHO_AM_I=0x70
# ok: dual streaming. Same logger + --guide jaw.
```

Then two line shapes interleaved: `t_ms,ax,ay,az` (~250 Hz) and `t_ms,rms`
(100 ms mic windows @10 Hz), sharing firmware millis = synchronized.

## 3. Test — `--guide jaw` again, one file

Close Serial Monitor first, from the project folder:

```powershell
.venv\Scripts\python.exe tools\log_serial.py --port COM5 --mount dual_jaw --guide jaw
```

Same 70 s: silence / count / silence / chew / silence / walk / silence /
partner counts. The logger already parses both line shapes into the one file.

## 4. What gets computed (per marked segment)

Jaw-envelope × mic-envelope correlation: expect HIGH during speak (both move
together), LOW during walk (jaw moves, mic quiet), LOW during partner (mic
busy, jaw still), HIGH during chew only if anyone talks over it (the accepted
hole — voiceprint tiebreak covers it). If speak-correlation separates from
the other three, the gate ships as thresholds on the clip; if not, the clip
dies and it's voiceprint-on-pendant with no further hardware debate.

## 5. Troubleshooting

- `# halted: no MPU` → same as mpu_only (SDA→5, SCL→6, AD0→GND, reseat).
- `# halted: i2s init` → same as mic_level (L/R→GND firmly, SD→16).
- Only one line shape flowing → the other sensor's wires; both inits print ok first.
