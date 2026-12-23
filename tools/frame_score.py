#!/usr/bin/env python3
"""frame_score.py - score the frame key you marked with frame_review.py.

WORKFLOW
--------
1. Generate the key + Audacity labels:
       python tools/frame_review.py captures\\field_20261020
2. Open the WAV in Audacity, import `*.pred_labels.txt`
   (File > Import > Labels). Listen; note the spans where the device is wrong.
3. Either edit `wrong` in `*.frames.csv` (1 = this 50 ms frame is wrong), or
   pass the wrong spans on the command line:
       python tools/frame_score.py <base>.frames.csv --mark 12.3-14.5,30-31.2 --apply
4. Score:
       python tools/frame_score.py <base>.frames.csv

WHAT THE SCORE MEANS
--------------------
Only frames where the device made a decision (`pred` owner/other) can be
wrong. Frames with `pred=none` are *coverage*, not errors: the device chose
not to decide (below its activity gate, or a turn shorter than 4 frames).
The tool reports both numbers, plus what a different static lag threshold
would have done - that is the "reduce the cone" experiment, measured instead
of guessed.

Outputs
    <base>.errors_labels.txt   Audacity labels of your marked-wrong spans
    printed confusion, per-turn errors, threshold sweep
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

WIN_S = 0.050


def load(path: Path):
    """Load a frames key, tolerating Excel edits: padded headers/values, a BOM,
    an extra annotation column (e.g. `Both`), and `wrong` values like `11`."""
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        hdr = [x.strip() for x in next(r)]
        for line in r:
            if not line:
                continue
            rows.append({hdr[i]: (line[i].strip() if i < len(line) else "")
                         for i in range(len(hdr))})
    return rows


def is_wrong(r) -> bool:
    return (r.get("wrong", "") or "").strip() not in ("", "0")


def is_excluded(r) -> bool:
    # The user may add a column for frames that cannot be scored (e.g. `Both`
    # = both people speaking). Any non-zero annotation excludes the frame.
    v = (r.get("Both", "") or "").strip()
    return v not in ("", "0")


def parse_ranges(text: str):
    out = []
    for part in text.replace(" ", "").split(","):
        if not part:
            continue
        a, b = part.split("-", 1)
        a, b = float(a), float(b)
        if b < a:
            a, b = b, a
        out.append((a, b))
    return out


def apply_marks(rows, ranges, rewrite: bool):
    hit = 0
    for r in rows:
        if r["pred"] == "none":
            continue
        s = float(r["audio_start_s"])
        e = float(r["audio_end_s"])
        if any(s < b and e > a for a, b in ranges):
            if not is_wrong(r):
                r["wrong"] = "1"
                hit += 1
    if rewrite and hit:
        with open(rewrite, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    return hit


def pct(v, q):
    if not v:
        return float("nan")
    v = sorted(v)
    k = (len(v) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def merged_spans(rows, pred=("owner", "other"), wrong_only=False):
    out, start, cur = [], None, None
    for r in rows:
        ok = r["pred"] in pred and (is_wrong(r) if wrong_only else True)
        if ok and start is None:
            start, cur = float(r["audio_start_s"]), r["pred"]
        elif not ok and start is not None:
            out.append((start, float(r["audio_start_s"]), cur))
            start, cur = None, None
    if start is not None:
        out.append((start, float(rows[-1]["audio_end_s"]), cur))
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    path = Path(argv[1])
    rows = load(path)

    # --truth owner|other : no hand marks needed. Use when the ground truth is
    # known by construction (e.g. a take where only the wearer spoke, or a
    # take with no wearer speech at all).
    truth = None
    if "--truth" in argv:
        truth = argv[argv.index("--truth") + 1].strip().lower()
        if truth not in ("owner", "other"):
            print("ERROR: --truth must be owner or other")
            return 2
        n = 0
        for r in rows:
            if r["pred"] == "none" or is_excluded(r):
                continue
            if r["pred"] != truth:
                r["wrong"] = "1"
                n += 1
            else:
                r["wrong"] = "0"
        print(f"truth assumed: every decided frame is '{truth}' "
              f"({n} frames contradict it)")

    if "--mark" in argv:
        ranges = parse_ranges(argv[argv.index("--mark") + 1])
        rewrite = path if "--apply" in argv else None
        n = apply_marks(rows, ranges, rewrite)
        print(f"marked {n} new frames wrong"
              + (f" -> {path}" if rewrite else " (dry run; add --apply to save)"))

    total = len(rows)
    decided = [r for r in rows if r["pred"] != "none" and not is_excluded(r)]
    wrong = [r for r in decided if is_wrong(r)]
    n_dec = len(decided)
    n_wrong = len(wrong)
    print(f"\n{path.name}")
    print(f"  frames {total}   decided {n_dec} ({100.0*n_dec/total:.1f}%)   "
          f"coverage gap {total-n_dec}")
    if not n_dec:
        print("  nothing decided - nothing to score")
        return 1
    print(f"  WRONG {n_wrong}/{n_dec} = {100.0*n_wrong/n_dec:.1f}%  "
          f"(of all frames: {100.0*n_wrong/total:.1f}%)")

    for lab in ("owner", "other"):
        d = [r for r in decided if r["pred"] == lab]
        w = [r for r in d if is_wrong(r)]
        if d:
            print(f"  pred {lab:5s}: {len(w)}/{len(d)} wrong "
                  f"({100.0*len(w)/len(d):.1f}%)")

    # ---- lag distributions: is the threshold separating them? ----
    def lags(sel):
        return [float(r["lag_us"]) for r in sel if r["lag_us"] not in ("", None)]

    print("\n  lag_us distribution (p10 / p50 / p90)")
    for name, sel in (
        ("owner, correct", [r for r in decided if r["pred"] == "owner" and not is_wrong(r)]),
        ("owner, WRONG  ", [r for r in decided if r["pred"] == "owner" and is_wrong(r)]),
        ("other, correct", [r for r in decided if r["pred"] == "other" and not is_wrong(r)]),
        ("other, WRONG  ", [r for r in decided if r["pred"] == "other" and is_wrong(r)]),
    ):
        v = lags(sel)
        if v:
            print(f"    {name}: n={len(v):4d}  "
                  f"{pct(v,.1):6.1f} / {pct(v,.5):6.1f} / {pct(v,.9):6.1f}")
        else:
            print(f"    {name}: n=0")

    # ---- per-turn errors ----
    turns = {}
    for r in decided:
        t = r["turn"]
        if t in ("", None):
            continue
        d = turns.setdefault(t, {"n": 0, "wrong": 0, "pred": r["pred"],
                                 "start": float(r["audio_start_s"]),
                                 "end": float(r["audio_end_s"]),
                                 "lag": []})
        d["n"] += 1
        d["wrong"] += 1 if is_wrong(r) else 0
        d["end"] = float(r["audio_end_s"])
        if r["lag_us"] not in ("", None):
            d["lag"].append(float(r["lag_us"]))
    if turns:
        print("\n  turns (sorted by start)")
        for t, d in sorted(turns.items(), key=lambda kv: kv[1]["start"]):
            med = pct(d["lag"], .5) if d["lag"] else float("nan")
            flag = "  <-- WRONG" if d["wrong"] else ""
            print(f"    T{t:>3} {d['start']:7.2f}-{d['end']:7.2f}s "
                  f"n={d['n']:4d} pred={d['pred']:5s} "
                  f"lag_med={med:6.1f} wrong={d['wrong']:4d}{flag}")

    # ---- threshold sweep: what would a stricter cone do? ----
    # Ground truth is recoverable for every DECIDED frame: correct => pred is
    # the truth, wrong => the opposite label is the truth.
    truth = []
    for r in decided:
        if r["lag_us"] in ("", None):
            continue
        is_owner = r["pred"] == "owner"
        if is_wrong(r):
            is_owner = not is_owner
        truth.append((float(r["lag_us"]), is_owner))
    if truth:
        n_owner = sum(1 for _, own in truth if own)
        n_other = len(truth) - n_owner
        if n_owner == 0 or n_other == 0:
            print(f"\n  threshold sweep skipped: needs both classes "
                  f"(owner={n_owner}, other={n_other}). Mark the false-green "
                  f"frames first.")
            truth = []
    if truth:
        lags_all = [t[0] for t in truth]
        candidates = sorted({round(x, 0) for x in
                             [pct(lags_all, q / 20) for q in range(1, 20)]})
        best = None
        for thr in candidates:
            err = sum(1 for lag, own in truth if (lag >= thr) != own)
            if best is None or err < best[1]:
                best = (thr, err)
        print("\n  static-threshold sweep on decided frames "
              "(what a stricter cone would score)")
        for thr in candidates:
            err = sum(1 for lag, own in truth if (lag >= thr) != own)
            mark = "  <-- best" if best and thr == best[0] else ""
            print(f"    thr {thr:6.1f} us -> {100.0*err/len(truth):5.1f}% wrong "
                  f"({err}/{len(truth)}){mark}")
        print(f"    note: excludes {total-n_dec} undecided frames; a higher "
              f"threshold will also lower coverage.")

    # ---- error spans for listening again ----
    errs = merged_spans(rows, wrong_only=True)
    if errs:
        lab = path.with_suffix(".errors_labels.txt")
        with open(lab, "w", encoding="utf-8") as f:
            for a, b, name in errs:
                f.write(f"{a:.3f}\t{b:.3f}\tWRONG {name}\n")
        print(f"\n  wrong spans: {len(errs)}  -> {lab.name}")
        for a, b, name in errs:
            print(f"    {a:7.2f}-{b:7.2f}s  ({b-a:5.2f}s)  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
