"""Brain2 v2 — serial logger + live fuzz meter for `firmware/mpu_only`
and `firmware/piezo_test` (auto-detects 7-col accel CSV vs 2-col ADC CSV).

Run from the repo root (D:\\projects\\brain2v2):

    pip install pyserial
    python tools\\log_serial.py --port COM5 --mount collar

Saves every line to captures/<mount>_YYYYMMDD_HHMMSS.csv and prints a SLOW
fuzz number (~2/sec) so you don't have to read 500 fast lines:

    fuzz=0.041 |##                          n=512

Stay silent for the first 5 s (it measures your noise floor), then do the
step (count 1-20, walk, ...). Ctrl+C stops and prints floor vs peak.

IMPORTANT: close Arduino Serial Monitor / Plotter FIRST — only one program
can hold the COM port at a time.
"""

import argparse
import math
import sys
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path


GUIDES = {
    # Piezo owner-tag decision run: mastoid clip, shirt on. ~75 s total.
    # Logger announces each step, auto-marks the file, quits itself at the end.
    "piezo": [
        ("silence", 10, "STAY SILENT — sit still, hands off the sensor"),
        ("speak", 15, "COUNT 1-20 ALOUD at normal volume"),
        ("silence2", 5, "SILENT — mouth closed, stay still"),
        ("walk", 10, "WALK IN PLACE — silent, mouth closed"),
        ("silence3", 5, "SILENT — stay still"),
        ("partner", 10, "PARTNER counts 1-20 from 1 m — YOU stay silent"),
        ("silence4", 5, "SILENT — stay still"),
        ("rub", 10, "RUB and SHIFT the shirt collar over the sensor — silent"),
    ],
    # Jaw-gate run: MPU on MASTOID (no in-ear allowed), tests jaw-motion band
    # (1-8 Hz, large) instead of voice band. MPU is good at this; voice band failed.
    "jaw": [
        ("silence", 10, "STAY SILENT — sit still, jaw relaxed, hands off"),
        ("speak", 15, "COUNT 1-20 ALOUD — chew each word clearly"),
        ("silence2", 5, "SILENT — jaw relaxed, stay still"),
        ("chew", 10, "CHEW food or gum VIGOROUSLY — silent, lips closed"),
        ("silence3", 5, "SILENT — jaw relaxed, stay still"),
        ("walk", 10, "WALK IN PLACE — mouth closed, jaw relaxed"),
        ("silence4", 5, "SILENT — jaw relaxed, stay still"),
        ("partner", 10, "PARTNER counts 1-20 from 1 m — YOU still and silent"),
    ],
    # Dual-mic directional separation run:
    # Mic 1 (Front/World): L/R -> GND (Left channel)
    # Mic 2 (Top/Mouth):   L/R -> 3V3 (Right channel)
    # ~70 s total: tests owner mouth proximity vs forward partner vs room & walk noise
    "dual_mic": [
        ("silence", 10, "STAY SILENT — measure ambient room noise floor"),
        ("owner", 20, "COUNT 1-20 ALOUD — normal conversation level facing top mic"),
        ("silence2", 5, "SILENT — lips closed, stay still"),
        ("partner", 20, "PARTNER counts 1-20 from 1 m away facing front mic (or play audio) — YOU silent"),
        ("silence3", 5, "SILENT — stay still"),
        ("walk", 10, "WALK IN PLACE / RUSTLE CLOTHING — silent, mouth closed"),
    ],
}


def parse_dual_mic(line):
    """Parses dual_mic lines:
    9-col: t_ms,rms_front,rms_top,diff_db,lag_us,corr_conf,elev_deg,azim_deg,source_class
    4-col: t_ms,rms_front,rms_top,diff_db
    """
    p = line.split(",")
    if not p[0].strip().lstrip("-").isdigit():
        return None
    try:
        if len(p) >= 9:
            return {
                "t_ms": int(p[0]), "rf": float(p[1]), "rt": float(p[2]),
                "diff_db": float(p[3]), "lag_us": float(p[4]), "conf": float(p[5]),
                "elev": float(p[6]), "azim": float(p[7]), "s_class": int(p[8])
            }
        elif len(p) == 4:
            return {
                "t_ms": int(p[0]), "rf": float(p[1]), "rt": float(p[2]),
                "diff_db": float(p[3]), "lag_us": 0.0, "conf": 0.0,
                "elev": 0.0, "azim": 0.0, "s_class": 0
            }
        return None
    except ValueError:
        return None


def parse_data(line):
    """7-col accel 't_ms,ax,ay,az,...' -> (ax, ay, az);
    4-col accel 't_ms,ax,ay,az' (dual_tag) -> (ax, ay, az);
    2-col 't_ms,adc|rms' (piezo/mic) -> (adc, 0, 0). None if not data."""
    p = line.split(",")
    if not p[0].strip().lstrip("-").isdigit():
        return None
    try:
        if len(p) == 7:
            return (float(p[1]), float(p[2]), float(p[3]))
        if len(p) == 4:
            return (float(p[1]), float(p[2]), float(p[3]))
        if len(p) == 2:
            return (float(p[1]), 0.0, 0.0)
        return None
    except ValueError:
        return None


def main():
    ap = argparse.ArgumentParser(description="Log serial data + live monitor.")
    ap.add_argument("--port", required=True, help="e.g. COM3 (see Arduino IDE > Tools > Port)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--mount", default="capture",
                    help="label for this run: dual_mic | desk | throat | collar | partner | walk")
    ap.add_argument("--guide", default="",
                    help="scripted run with on-screen prompts + auto-marks + auto-quit. options: dual_mic | piezo | jaw")
    ap.add_argument("--outdir", default="captures", help="capture dir (run from repo root)")
    args = ap.parse_args()

    try:
        import serial
    except ImportError:
        print("need pyserial first:  pip install pyserial");
        return 1

    outdir = Path(args.outdir)
    if not outdir.is_absolute():
        # Resolve relative to the repo root (parent of tools/), not the shell CWD,
        # so captures never scatter when PowerShell sits in another folder.
        outdir = Path(__file__).resolve().parent.parent / outdir
    outdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    # Sanitize mount for filenames.
    safe = "".join(c if (c.isalnum() or c in "-_") else "_" for c in args.mount)
    path = outdir / f"{safe}_{stamp}.csv"

    try:
        ser = serial.Serial(args.port, args.baud, timeout=1)
    except Exception as e:
        print(f"can't open {args.port}: {e}")
        print("is Arduino Serial Monitor/Plotter still open? Close it and retry.")
        try:
            from serial.tools import list_ports
            print("available ports:", [p.device for p in list_ports.comports()] or "(none seen)")
        except Exception:
            pass
        return 1

    print(f"logging {args.port} @ {args.baud} -> {path}")
    print("first 5 s: STAY SILENT (floor measure). Then do the step. Ctrl+C stops.")
    print("MARKERS: type a word + Enter anytime (e.g. silence, speak, walk, partner,")
    print("  rub, stop) — it lands timestamped in the file. Mark every segment change!")

    marks = []  # (wall_time, text) typed by the user mid-run
    stop_keys = threading.Event()

    def _keys():
        try:
            for line in sys.stdin:
                if stop_keys.is_set():
                    break
                text = line.strip()
                if text:
                    marks.append((time.time(), text))
        except Exception:
            pass

    threading.Thread(target=_keys, daemon=True).start()
    time.sleep(2)  # let USB settle; skip boot garbage
    ser.reset_input_buffer()

    guide = GUIDES.get(args.guide) if args.guide else None
    if args.guide and guide is None:
        print(f"unknown guide '{args.guide}'. options: {sorted(GUIDES)}")
        return 1
    gbounds, gidx, gstart, gtick = [], -1, None, None
    if guide:
        t = 0.0
        for _label, dur, _instr in guide:
            gbounds.append((t, t + dur))
            t += dur
        print(f"GUIDED RUN '{args.guide}': {len(guide)} steps, {int(t)}s. Do what it says — it quits itself.")

    is_dual_mic = (args.guide == "dual_mic") or ("dual_mic" in args.mount.lower())
    win = deque(maxlen=50)   # ~100 ms of deviation samples
    base = None              # slow gravity+posture baseline
    t0 = time.time()
    floor_vals = []
    peak = 0.0
    n = 0
    last_show = t0

    try:
        with open(path, "w", newline="") as f:
            while True:
                raw = ser.readline().decode("utf-8", "replace").strip()
                while marks:  # drain user-typed segment markers first
                    ts, text = marks.pop(0)
                    f.write(f"# mark {int(ts * 1000)} {text}\n")
                    f.flush()
                    print(f"[mark] {text}")
                if guide:
                    if gstart is None:
                        gstart = time.time()
                    el = time.time() - gstart
                    while gidx + 1 < len(gbounds) and el >= gbounds[gidx + 1][0]:
                        gidx += 1
                        label, _dur, instr = guide[gidx]
                        f.write(f"# mark {int(time.time() * 1000)} {label}\n")
                        f.flush()
                        print(f"\n===== {label.upper()} — {instr} =====")
                        gtick = None
                    if gidx + 1 >= len(gbounds) and el >= gbounds[-1][1]:
                        print("\n===== DONE — stopping now. File saved, you can unplug. =====")
                        break
                    if gidx >= 0:
                        left = int(gbounds[gidx][1] - el + 0.999)
                        if left != gtick and left >= 0:
                            gtick = left
                            print(f"  [{guide[gidx][0]}] {left}s left")
                if not raw:
                    continue
                f.write(raw + "\n")
                if raw.startswith("#"):
                    print(raw)  # firmware messages pass through
                    if "dual_mic" in raw:
                        is_dual_mic = True
                    continue

                if is_dual_mic:
                    dm = parse_dual_mic(raw)
                    if dm is None:
                        continue
                    n += 1
                    now = time.time()
                    if now - last_show >= 0.25:
                        last_show = now
                        rf, rt, d_db = dm["rf"], dm["rt"], dm["diff_db"]
                        lag_us, elev = dm["lag_us"], dm["elev"]
                        s_class = dm["s_class"]
                        if s_class == 1:
                            lbl = ">>> OWNER (Above Mouth)"
                        elif s_class == 2:
                            lbl = "<<< FRONT PARTNER"
                        elif s_class == 3:
                            lbl = "<-> SIDE WALKER"
                        elif rt > 0.004 or rf > 0.004:
                            lbl = "=== AMBIENT SPEECH"
                        else:
                            lbl = "... quiet"
                        print(f"front={rf:0.4f} top={rt:0.4f} diff={d_db:+5.1f}dB lag={lag_us:+5.1f}us elev={elev:+4.0f}°  {lbl}")
                    continue

                acc = parse_data(raw)
                if acc is None:
                    continue
                n += 1
                mag = math.sqrt(acc[0] ** 2 + acc[1] ** 2 + acc[2] ** 2)
                base = mag if base is None else base + 0.002 * (mag - base)
                dev = abs(mag - base)
                win.append(dev)
                fuzz = math.sqrt(sum(d * d for d in win) / len(win))
                peak = max(peak, fuzz)
                now = time.time()
                if now - t0 < 5.0:
                    floor_vals.append(fuzz)
                if now - last_show >= 0.5:
                    last_show = now
                    bar = "#" * min(40, int(fuzz / 0.05))
                    tag = "FLOOR..." if now - t0 < 5.0 else ""
                    print(f"fuzz={fuzz:0.3f} |{bar:<40} n={n} {tag}")
    except KeyboardInterrupt:
        pass
    finally:
        stop_keys.set()
        ser.close()

    print("---- stopped ----")
    print(f"file: {path}  lines: {n}")
    if is_dual_mic:
        print("To score this dual-mic run:")
        print(f"    .venv\\Scripts\\python.exe tools\\score_dual_mic.py {path}")
        return 0

    floor = (sum(floor_vals) / len(floor_vals)) if floor_vals else float("nan")
    print(f"floor (first 5 s silent): {floor:0.3f}   peak: {peak:0.3f}")
    if floor_vals and peak > 0:
        print(f"suggested threshold ~ {floor * 3:0.3f}  (3x floor; tune later)")
        ratio = peak / floor if floor > 0 else float("inf")
        print(f"peak/floor = {ratio:0.1f}x  (>=5x PASS, 2-5x WEAK, ~1x FAIL)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
