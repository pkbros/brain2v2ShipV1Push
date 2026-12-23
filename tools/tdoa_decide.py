#!/usr/bin/env python3
"""tdoa_decide.py - replay the firmware's owner decision offline.

Rebuilds the turns from the telemetry CSV exactly like the firmware does
(active frames, 300 ms gap, minimum 4 frames), applies the current rule

    thr   = max(OWNER_DELAY_ABS_US, session_max * OWNER_DELAY_REL)
    owner = (turn median lag >= thr) AND (turn mean diff_db >= OWNER_MIN_DIFF_DB)

and writes the verdicts. With --score it also grades them against a hand-marked
key (same format as frame_review.py's .frames.csv) or against a known truth
(--truth owner|other).

USAGE
    .venv\\Scripts\\python.exe tools\\tdoa_decide.py captures\\field_20261021\\REC_0006_2645.csv
    .venv\\Scripts\\python.exe tools\\tdoa_decide.py <csv> --truth other
    .venv\\Scripts\\python.exe tools\\tdoa_decide.py <csv> --score <base>.frames.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

# firmware constants (keep in sync with dual_mic_rec_v4.ino)
OWNER_DELAY_ABS_US = 120.0
OWNER_DELAY_REL = 0.62
OWNER_MIN_DIFF_DB = 0.5
OWNER_MIN_CONF = 0.84
OWNER_GATE_DIFF_DB = 0.8      # per-frame incidence gate (top mic's lobe)
OWNER_GATE_MIN_FRAMES = 4     # 200 ms of evidence
MIN_TURN_FRAMES = 4
TURN_GAP_FRAMES = 6          # 300 ms at 50 ms per frame
SLICE_FRAMES = 40            # 2 s decision slice (never longer)
FRAME_S = 0.050


def read_telemetry(path: Path):
    """Return (frames, meta). frames: list of dicts with lag/prom/conf/act/diff."""
    frames, meta = [], {}
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if not line:
            continue
        if line.startswith("#"):
            body = line[1:].strip()
            for tok in body.split():
                if "=" in tok:
                    k, v = tok.split("=", 1)
                    meta[k] = v
            continue
        c = line.split(",")
        if c[0] != "F":
            continue
        frames.append(dict(wall_ms=int(c[1]), rms_f=float(c[2]), rms_t=float(c[3]),
                           diff=float(c[4]), lag=float(c[5]), prom=float(c[6]),
                           conf=float(c[7]), edge=int(c[8]), active=int(c[9]),
                           a_ms=int(c[11]) if len(c) > 11 else -1))
    return frames, meta


def build_turns(frames, slice_frames=SLICE_FRAMES):
    """Firmware turn logic: a decision slice opens on the first active frame,
    closes after TURN_GAP_FRAMES with no active frame, and never grows beyond
    `slice_frames` active frames (2 s) - a continuous-noise recording would
    otherwise be judged as one giant turn on one median."""
    turns, cur, last = [], [], None
    for i, f in enumerate(frames):
        if f["active"]:
            cur.append((i, f))
            last = i
        elif last is not None and (i - last) >= TURN_GAP_FRAMES:
            if len(cur) >= MIN_TURN_FRAMES:
                turns.append(cur)
            cur = []
            last = None
        if len(cur) >= slice_frames:
            if len(cur) >= MIN_TURN_FRAMES:
                turns.append(cur)
            cur = []
    if len(cur) >= MIN_TURN_FRAMES:
        turns.append(cur)
    out = []
    for t in turns:
        gate = [x for x in t if x[1]["diff"] >= OWNER_GATE_DIFF_DB]
        out.append(dict(start=t[0][0] * FRAME_S, end=(t[-1][0] + 1) * FRAME_S,
                        med=sorted(x[1]["lag"] for x in t)[len(t) // 2],
                        dmean=sum(x[1]["diff"] for x in t) / len(t),
                        conf=sum(x[1]["conf"] for x in t) / len(t),
                        gate_n=len(gate),
                        gate_med=(sorted(x[1]["lag"] for x in gate)[len(gate) // 2]
                                   if len(gate) >= OWNER_GATE_MIN_FRAMES else None),
                        gate_conf=(sum(x[1]["conf"] for x in gate) / len(gate)
                                   if len(gate) >= OWNER_GATE_MIN_FRAMES else None),
                        n=len(t)))
    return out


def decide(turns, abs_floor=OWNER_DELAY_ABS_US, rel=OWNER_DELAY_REL,
           diff_min=OWNER_MIN_DIFF_DB, conf_min=OWNER_MIN_CONF):
    thr = abs_floor
    sess_max = 0.0
    for t in turns:
        if t["med"] > sess_max:
            sess_max = t["med"]
            thr = max(abs_floor, sess_max * rel)
        t["thr"] = thr
        slice_owner = (t["med"] >= thr) and (t["dmean"] >= diff_min) \
            and (t["conf"] >= conf_min)
        if t["gate_med"] is not None:
            t["owner"] = (t["gate_med"] >= thr) and (t["gate_conf"] >= conf_min)
            t["decided_by"] = "gate"
        else:
            t["owner"] = slice_owner
            t["decided_by"] = "slice"
    return turns


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", help="telemetry CSV (REC_*.csv)")
    ap.add_argument("--truth", choices=("owner", "other"),
                    help="known truth for every decided frame")
    ap.add_argument("--score", help="frames key with hand marks (.frames.csv)")
    ap.add_argument("--floor", type=float, default=OWNER_DELAY_ABS_US)
    ap.add_argument("--diff-min", type=float, default=OWNER_MIN_DIFF_DB)
    ap.add_argument("--out", default="", help="write decisions CSV here")
    args = ap.parse_args(argv[1:])

    path = Path(args.csv)
    frames, meta = read_telemetry(path)
    turns = decide(build_turns(frames), abs_floor=args.floor, diff_min=args.diff_min)

    base = path.with_suffix("")
    out = Path(args.out) if args.out else base.with_name(base.name + ".decisions.csv")
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["start_s", "end_s", "frames", "lag_med_us", "diff_db", "thr_us",
                    "verdict", "gate_frames", "decided_by"])
        for t in turns:
            w.writerow([f"{t['start']:.2f}", f"{t['end']:.2f}", t["n"], f"{t['med']:.1f}",
                        f"{t['dmean']:+.2f}", f"{t['thr']:.1f}",
                        "owner" if t["owner"] else "other", t.get("gate_n", 0),
                        t.get("decided_by", "")])
    lab = base.with_name(base.name + ".decisions_labels.txt")
    with open(lab, "w", encoding="utf-8") as f:
        for t in turns:
            f.write(f"{t['start']:.3f}\t{t['end']:.3f}\t"
                    f"{'OWNER' if t['owner'] else 'OTHER'}\n")

    print(f"{path.name}: {len(frames)} frames, {len(turns)} turns, "
          f"floor {args.floor:.0f} us, diff gate {args.diff_min:+.1f} dB")
    for t in turns:
        flag = "  <-- OWNER" if t["owner"] else ""
        print(f"  {t['start']:7.2f}-{t['end']:7.2f}s n={t['n']:4d} "
              f"lag_med={t['med']:7.1f} diff={t['dmean']:+6.2f} dB thr={t['thr']:6.1f}{flag}")
    print(f"  decisions: {out.name}, labels: {lab.name}")

    # grading
    key = args.score
    truth_map = None
    if args.truth:
        truth_map = {i: args.truth for i, f in enumerate(frames) if f["active"]}
    elif key:
        key = Path(key)
        if not key.exists():
            print(f"ERROR: key not found: {key}")
            return 2
        truth_map = {}
        with open(key, encoding="utf-8-sig", newline="") as f:
            r = csv.reader(f)
            hdr = [x.strip() for x in next(r)]
            for line in r:
                if not line:
                    continue
                row = {hdr[i]: (line[i].strip() if i < len(line) else "")
                       for i in range(len(hdr))}
                if row["pred"] == "none":
                    continue
                if (row.get("Both", "") or "").strip() not in ("", "0"):
                    continue
                wrong = (row.get("wrong", "") or "").strip() not in ("", "0")
                truth_map[int(row["frame"])] = (
                    ("other" if row["pred"] == "owner" else "owner") if wrong
                    else row["pred"])
    if truth_map is None:
        return 0

    tp = fp = tn = fn = 0
    for t in turns:
        i0 = int(round(t["start"] / FRAME_S))
        i1 = int(round(t["end"] / FRAME_S))
        truth = [truth_map[i] for i in range(i0, min(i1, len(frames))) if i in truth_map]
        if not truth:
            continue
        truth_owner = sum(1 for x in truth if x == "owner") >= len(truth) / 2
        if t["owner"] and truth_owner:
            tp += 1
        elif t["owner"] and not truth_owner:
            fp += 1
        elif not t["owner"] and truth_owner:
            fn += 1
        else:
            tn += 1
    tot = tp + fp + tn + fn
    print(f"\n  graded on {tot} turns: correct {tp + tn}, false-owner {fp}, "
          f"owner-missed {fn}")
    if tot:
        print(f"  accuracy {100*(tp+tn)/tot:.1f}% | false-owner {fp} | owner recall "
              f"{100*tp/max(1,tp+fn):.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
