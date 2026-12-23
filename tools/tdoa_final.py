"""Brain2 v2 — FINAL TDoA scorecard: corrected labels + cross-file robustness.

Two fixes over tools/tdoa_scorecard.py:
  1. A turn's truth is decided by the MAJORITY of its frames, not by the
     turn's first frame. The old rule mislabelled the turn that starts
     0.45 s before a hand-label boundary (38.55 s) and produced a
     phantom MISS.
  2. Cross-file robustness: a single ABSOLUTE threshold only works if the
     wearer's mouth sits at the same distance in every session. This
     reports, per file, the separation (physics quality) and the accuracy
     at (a) a global threshold and (b) a per-session adaptive one.

Run:  python tools/tdoa_final.py
"""
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from tdoa_deep import analyze  # noqa: E402
from tdoa_scorecard import f0_frame, load, turns  # noqa: E402

BASELINE = 78.0
HAND = {
    "REC_0009_2554.wav": [
        (0.0, 29.0, "owner"), (29.0, 39.0, "friend"), (39.0, 43.0, "owner"),
        (43.0, 44.8, "friend"), (44.8, 47.0, "owner"), (47.0, 48.0, "friend"),
        (48.0, 52.1, "owner"),
    ],
}


def truth_of(name, t0, t1):
    """Majority-of-frames truth from the hand labels."""
    if name not in HAND:
        return None
    counts = {"owner": 0.0, "friend": 0.0}
    for a, b, who in HAND[name]:
        lo, hi = max(a, t0), min(b, t1)
        if hi > lo:
            counts[who] += hi - lo
    if counts["owner"] + counts["friend"] == 0:
        return None
    return "owner" if counts["owner"] >= counts["friend"] else "friend"


def main():
    base = Path("captures/field_20261019")
    data = {}
    for p in sorted(base.glob("REC_*.wav")):
        front, top = load(p)
        rows = analyze(p)
        if not rows:
            continue
        for r in rows:
            r["f0"] = f0_frame(front, r["w"] * 2400)
        recs = []
        for t in turns(rows):
            t0, t1 = t[0]["t"], t[-1]["t"]
            lag = float(np.median([r["lag_ext"] for r in t]))
            f0s = [r["f0"] for r in t if r["f0"] > 0]
            f0m = float(np.median(f0s)) if len(f0s) >= 2 else 0.0
            hand = truth_of(p.name, t0, t1)
            pitch = ("owner" if 90 <= f0m < 135 else
                     "friend" if f0m >= 140 else None)
            lab = hand or pitch
            recs.append((t0, t1, len(t), lag, f0m, lab, "hand" if hand else "pitch"))
        data[p.name] = recs

    print("=" * 104)
    print("FINAL TDoA SCORECARD — per-turn median of wide-search lag")
    print("=" * 104)
    key = "REC_0009_2554.wav"
    recs = data[key]
    hand = [r for r in recs if r[5] in ("owner", "friend")]
    o = np.array([r[3] for r in hand if r[5] == "owner"])
    f = np.array([r[3] for r in hand if r[5] == "friend"])
    print(f"\nA) {key} — HAND LABELS ({len(hand)} turns, majority-of-frames truth)")
    print(f"   owner  n={len(o):2d} median {np.median(o):+7.1f} us  range [{o.min():+.1f}, {o.max():+.1f}]")
    print(f"   friend n={len(f):2d} median {np.median(f):+7.1f} us  range [{f.min():+.1f}, {f.max():+.1f}]")
    best = None
    for c in np.unique(np.round(np.concatenate([o, f]), 1)):
        acc = ((o >= c).sum() + (f < c).sum()) / (len(o) + len(f))
        wrong = np.concatenate([o[o < c], f[f >= c]])
        margin = float(np.min(np.abs(wrong - c))) if len(wrong) else float("inf")
        if best is None or (acc, margin) > (best[0], best[1]):
            best = (acc, margin, c)
    acc, margin, c = best
    print(f"   BEST threshold {c:+.1f} us -> accuracy {acc*100:.1f}%  margin {margin:.1f} us")
    print(f"   separation {np.median(o)-np.median(f):+.1f} us   vs baseline {BASELINE:.0f}%  "
          f"=> {'PASS' if acc*100>BASELINE else 'FAIL'}")
    for t0, t1, n, lag, f0m, lab, src in hand:
        mark = "OWNER" if lag >= c else "other"
        ok = "OK  " if ((lag >= c) == (lab == "owner")) else "MISS"
        print(f"     {ok} {t0:6.2f}-{t1:6.2f}s n={n:3d} lag={lag:+8.1f} us f0={f0m:6.1f}Hz "
              f"truth={lab:<7} -> {mark}")

    print(f"\nB) CROSS-FILE: separation and threshold transfer")
    print(f"   {'file':<20}{'turns':>6}{'own':>5}{'frn':>5}{'own_med':>9}{'frn_med':>9}"
          f"{'sep':>9}{'acc@glob':>10}{'acc@adapt':>11}")
    glob_ok = glob_n = ad_ok = ad_n = 0
    for name, recs in data.items():
        sel = [r for r in recs if r[5] in ("owner", "friend")]
        if not sel:
            continue
        oo = np.array([r[3] for r in sel if r[5] == "owner"])
        ff = np.array([r[3] for r in sel if r[5] == "friend"])
        if len(oo) < 2 or len(ff) < 2:
            print(f"   {name:<20}{len(recs):>6}{len(oo):>5}{len(ff):>5}   (single speaker only)")
            continue
        sep = float(np.median(oo) - np.median(ff))
        ag = ((oo >= c).sum() + (ff < c).sum()) / (len(oo) + len(ff))
        # adaptive: threshold = midpoint between the two cluster medians
        cad = (float(np.median(oo)) + float(np.median(ff))) / 2
        aa = ((oo >= cad).sum() + (ff < cad).sum()) / (len(oo) + len(ff))
        glob_ok += ag * (len(oo) + len(ff)); glob_n += len(oo) + len(ff)
        ad_ok += aa * (len(oo) + len(ff)); ad_n += len(oo) + len(ff)
        print(f"   {name:<20}{len(recs):>6}{len(oo):>5}{len(ff):>5}"
              f"{np.median(oo):>+9.1f}{np.median(ff):>+9.1f}{sep:>+9.1f}"
              f"{ag*100:>9.1f}%{aa*100:>10.1f}%")
    if glob_n:
        print(f"\n   POOLED @ global threshold ({c:+.1f} us)  = {glob_ok/glob_n*100:.1f}%  (n={glob_n})")
        print(f"   POOLED @ per-session adaptive        = {ad_ok/ad_n*100:.1f}%  (n={ad_n})")
        print(f"   incumbent per-label majority         = {BASELINE:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
