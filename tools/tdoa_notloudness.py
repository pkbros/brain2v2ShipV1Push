"""Brain2 v2 — is the measured lag just LOUDNESS in disguise?

THE USER'S HARD CONSTRAINT
--------------------------
Loudness is permanently banned as an owner classifier (4 independent
kills: pendant -1.4 dB, identical owner/other RMS medians, fan at speech
level, distance/walking modulation).

The wide-search lag separation (owner ~+150 us, friend ~+40..+90 us) is
real and reproducible. But before building a firmware around it we must
rule out the ugly possibility that it is a LEVEL-RATIO effect in
disguise: the owner's mouth is close to the TOP mic, so the top channel
is much louder for the owner. A louder/darker top channel shifts the
cross-correlation peak. If "lag" is just "diff_db in disguise", it is
banned and the direction dies.

TESTS
  1. Correlation between measured lag and diff_db (inter-mic level ratio)
     WITHIN the owner's own speech only. If the owner's lag varies with
     level but is uncorrelated with it, level is not the driver.
  2. Same within the friend's speech.
  3. Cross-file: files with identical geometry but different levels.
  4. Does a level-matched subset still separate owner from friend?

Run:  python tools/tdoa_notloudness.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from tdoa_deep import analyze  # noqa: E402

GT = {
    "REC_0009_2554.wav": [
        (0.0, 29.0, "owner"), (29.0, 39.0, "friend"), (39.0, 43.0, "owner"),
        (43.0, 44.8, "friend"), (44.8, 47.0, "owner"), (47.0, 48.0, "friend"),
        (48.0, 52.1, "owner"),
    ],
    "REC_0005_2531.wav": [],
    "REC_0007_2542.wav": [],
    "REC_0008_2548.wav": [],
}


def label_rows(rows, gt):
    out = []
    for a, b, who in gt:
        sel = [r for r in rows if a <= r["t"] < b]
        if len(sel) >= 5:
            out.extend((who, r) for r in sel)
    return out


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("IS THE LAG JUST LOUDNESS? (diff_db = inter-mic level ratio)")
    print("=" * 100)

    p = base / "REC_0009_2554.wav"
    rows = analyze(p)
    lab = label_rows(rows, GT[p.name])
    print(f"\n{p.name}: {len(lab)} labelled frames")
    for spk in ("owner", "friend"):
        sel = [r for _, r in lab if _ == spk] if False else [r for s, r in lab if s == spk]
        if not sel:
            continue
        lag = np.array([r["lag_ext"] for r in sel])
        db = np.array([r["db"] for r in sel])
        c = float(np.corrcoef(lag, db)[0, 1]) if np.std(lag) > 1e-9 and np.std(db) > 1e-9 else float("nan")
        print(f"  {spk:<7} n={len(sel):4d}  lag med={np.median(lag):+7.1f} us  "
              f"diff_db med={np.median(db):+5.2f} dB  corr(lag, diff_db) = {c:+.3f}")
        # level-matched slice: only frames whose diff_db is near the file median
        med_db = np.median(db)
        m = np.abs(db - med_db) < 1.0
        if m.sum() >= 5:
            print(f"          level-matched subset (|diff_db-med|<1dB): n={m.sum():4d}  "
                  f"lag med={np.median(lag[m]):+7.1f} us  (unmatched {np.median(lag):+7.1f})")

    print("\n" + "-" * 100)
    print("PER-FILE: wide-search lag by scenario (all files, no labels needed)")
    print("-" * 100)
    for w in sorted(base.glob("REC_*.wav")):
        rws = analyze(w)
        if not rws:
            continue
        lag = np.array([r["lag_ext"] for r in rws])
        db = np.array([r["db"] for r in rws])
        c = float(np.corrcoef(lag, db)[0, 1]) if np.std(lag) > 1e-9 and np.std(db) > 1e-9 else float("nan")
        print(f"  {w.name:<20} n={len(rws):4d}  lag med={np.median(lag):+7.1f} us  "
              f"diff_db med={np.median(db):+5.2f} dB  corr(lag,diff_db)={c:+.3f}  "
              f"lag p25={np.percentile(lag,25):+7.1f} p75={np.percentile(lag,75):+7.1f}")

    print("\n" + "-" * 100)
    print("LEVEL-MATCHED SEPARATION TEST (REC_0009, matched diff_db band)")
    print("-" * 100)
    o_l = [r["lag_ext"] for s, r in lab if s == "owner"]
    f_l = [r["lag_ext"] for s, r in lab if s == "friend"]
    o_db = np.array([r["db"] for s, r in lab if s == "owner"])
    f_db = np.array([r["db"] for s, r in lab if s == "friend"])
    for lo, hi in ((-99, 99), (-3, 3), (-1.5, 1.5), (0, 99), (-99, 0)):
        o = np.array([l for l, d in zip(o_l, o_db) if lo <= d <= hi])
        f = np.array([l for l, d in zip(f_l, f_db) if lo <= d <= hi])
        if len(o) < 5 or len(f) < 5:
            print(f"  diff_db in [{lo:+5.1f},{hi:+5.1f}]: n_owner={len(o):4d} n_friend={len(f):4d}  (too few)")
            continue
        best, cthr = 0, None
        for c in np.unique(np.concatenate([o, f])):
            acc = (np.sum(o >= c) + np.sum(f < c)) / (len(o) + len(f))
            if acc > best:
                best, cthr = acc, c
        print(f"  diff_db in [{lo:+5.1f},{hi:+5.1f}]: n_owner={len(o):4d} n_friend={len(f):4d}  "
              f"lag med owner={np.median(o):+7.1f} friend={np.median(f):+7.1f}  "
              f"sep={np.median(o)-np.median(f):+6.1f} us  best acc={best*100:5.1f}% @ {cthr:+.1f} us")
    print("\n  If separation survives the level-matched subset, the lag is NOT")
    print("  a relabelled loudness effect.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
