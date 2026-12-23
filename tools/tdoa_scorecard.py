"""Brain2 v2 — TDoA kill-test scorecard (per TURN, on existing data).

BUILT ON THE VALIDATED ESTIMATOR
---------------------------------
The wide-search correlation in tools/tdoa_deep.py is the estimator that
already passed the ground-truth checks:
  * level-matched separation +75..+105 us (NOT loudness in disguise),
  * impulse ground truth: owner +168 us vs friend +25 us, 89.2% pooled,
  * 48 kHz header verified honest (mains harmonics 49.8/99.6/148.7 Hz).

This tool adds what the project actually needs to make a decision:
PER-TURN aggregation (the product acts on turns, not 50 ms frames) and a
threshold scorecard against hand labels, with the 78% per-label-majority
server baseline as the bar to beat.

NO HARDWARE, NO NEW RECORDING. Existing WAVs only.

Run:  python tools/tdoa_scorecard.py
"""
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from tdoa_deep import analyze  # noqa: E402

RATE = 48000
BASELINE = 78.0   # incumbent server-side per-label majority

HAND = {
    "REC_0009_2554.wav": [
        (0.0, 29.0, "owner"), (29.0, 39.0, "friend"), (39.0, 43.0, "owner"),
        (43.0, 44.8, "friend"), (44.8, 47.0, "owner"), (47.0, 48.0, "friend"),
        (48.0, 52.1, "owner"),
    ],
}
SCENARIO = {
    "REC_0004_2517.wav": "worn, unlabelled",
    "REC_0005_2531.wav": "worn, unlabelled",
    "REC_0006_2535.wav": "worn, unlabelled",
    "REC_0007_2542.wav": "BOX ON TABLE (other speaker)",
    "REC_0008_2548.wav": "ROOM SPEAKER (no wearer)",
    "REC_0009_2554.wav": "worn, owner + friend (HAND LABELLED)",
    "REC_0010_2561.wav": "worn, unlabelled",
}


def f0_frame(sig, start, dur=0.045, fmin=70, fmax=320, thr=0.35):
    n = int(dur * RATE)
    a = start
    b = a + n
    if a < 0 or b > len(sig):
        return 0.0
    seg = sig[a:b]
    if np.sqrt(np.mean(seg ** 2)) < 0.006:
        return 0.0
    seg = seg - seg.mean()
    ac = np.correlate(seg, seg, mode="full")[n - 1:]
    if ac[0] <= 0:
        return 0.0
    ac = ac / ac[0]
    lo, hi = int(RATE / fmax), int(RATE / fmin)
    w = ac[lo:hi]
    if len(w) < 3:
        return 0.0
    k = int(np.argmax(w))
    if w[k] < thr:
        return 0.0
    return float(RATE / (k + lo))


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def turns(rows, gap_frames=6, min_frames=4):
    """Group speech frames into turns using the FRAME INDEX (gaps = silence)."""
    out, cur = [], []
    for r in rows:
        if cur and r["w"] - cur[-1]["w"] > gap_frames:
            out.append(cur)
            cur = []
        cur.append(r)
    if cur:
        out.append(cur)
    return [t for t in out if len(t) >= min_frames]


def main():
    base = Path("captures/field_20261019")
    files = sorted(base.glob("REC_*.wav"))

    print("=" * 100)
    print("TDoA KILL-TEST SCORECARD — per-turn median of wide-search lag, existing data only")
    print("=" * 100)

    allrows = {}
    for p in files:
        front, top = load(p)
        rows = analyze(p)
        if not rows:
            continue
        for r in rows:
            r["f0"] = f0_frame(front, r["w"] * 2400)
        trs = turns(rows)
        recs = []
        for t in trs:
            lag = float(np.median([r["lag_ext"] for r in t]))
            prom = float(np.median([r.get("conf_ext", 0) for r in t]))
            f0s = [r["f0"] for r in t if r["f0"] > 0]
            f0m = float(np.median(f0s)) if len(f0s) >= 2 else 0.0
            if p.name in HAND:
                lab = "?"
                for a, b, who in HAND[p.name]:
                    if a <= t[0]["t"] < b:
                        lab = who
                        break
            else:
                lab = ("owner" if 90 <= f0m < 135 else
                       "friend" if f0m >= 140 else "unknown")
            recs.append((t[0]["t"], t[-1]["t"], len(t), lag, prom, f0m, lab))
        allrows[p.name] = recs
        print(f"  {p.name:<20} frames={len(rows):5d} turns={len(recs):3d}  "
              f"{SCENARIO.get(p.name,'')}")

    # ---- threshold sweep on the hand-labelled file ----
    key = "REC_0009_2554.wav"
    recs = allrows.get(key, [])
    hand = [r for r in recs if r[6] in ("owner", "friend")]
    print("\n" + "=" * 100)
    print(f"THRESHOLD SWEEP — {key} (hand labels, {len(hand)} turns)")
    print("=" * 100)
    best = None
    lags = np.array([r[3] for r in hand])
    for c in np.unique(np.round(lags, 1)):
        o = np.array([r[3] for r in hand if r[6] == "owner"])
        f = np.array([r[3] for r in hand if r[6] == "friend"])
        if len(o) < 2 or len(f) < 2:
            continue
        acc = ((o >= c).sum() + (f < c).sum()) / (len(o) + len(f))
        wrong = np.concatenate([o[o < c], f[f >= c]])
        margin = float(np.min(np.abs(wrong - c))) if len(wrong) else float("inf")
        if best is None or (acc, margin) > (best[0], best[1]):
            best = (acc, margin, c, o, f)
    if best is None:
        print("  no labelled turns")
        return 1
    acc, margin, c, o, f = best
    print(f"  BEST: threshold {c:+.1f} us  accuracy {acc*100:.1f}%  margin {margin:.1f} us")
    print(f"    owner  n={len(o):2d}  median {np.median(o):+7.1f} us  "
          f"range [{o.min():+.1f}, {o.max():+.1f}]")
    print(f"    friend n={len(f):2d}  median {np.median(f):+7.1f} us  "
          f"range [{f.min():+.1f}, {f.max():+.1f}]")
    print(f"    separation {np.median(o)-np.median(f):+.1f} us")
    print(f"    incumbent baseline (per-label majority, server side) = {BASELINE:.1f}%")
    verdict = "PASS" if acc * 100 > BASELINE else "FAIL"
    print(f"    VERDICT vs baseline: {verdict}")

    print(f"\n  per-turn detail at threshold {c:+.1f} us:")
    for t0, t1, n, lag, prom, f0m, lab in recs:
        if lab == "?":
            continue
        mark = "OWNER" if lag >= c else "other"
        ok = "OK  " if ((lag >= c) == (lab == "owner")) else "MISS"
        print(f"    {ok} {t0:6.2f}-{t1:6.2f}s n={n:3d} lag={lag:+8.1f} us "
              f"f0={f0m:6.1f}Hz truth={lab:<7} -> {mark}")

    # ---- pooled over pitch-labelled turns in all files ----
    print("\n" + "=" * 100)
    print("POOLED OVER ALL FILES (pitch labels, threshold from the hand-labelled file)")
    print("=" * 100)
    tot_ok = tot_n = 0
    for name, recs in allrows.items():
        sel = [r for r in recs if r[6] in ("owner", "friend")]
        if not sel:
            continue
        o = np.array([r[3] for r in sel if r[6] == "owner"])
        f = np.array([r[3] for r in sel if r[6] == "friend"])
        if len(o) < 2 or len(f) < 2:
            print(f"  {name:<20} (needs both speakers; owner={len(o)} friend={len(f)})")
            continue
        acc = ((o >= c).sum() + (f < c).sum()) / (len(o) + len(f))
        tot_ok += acc * (len(o) + len(f))
        tot_n += len(o) + len(f)
        print(f"  {name:<20} owner={len(o):2d} friend={len(f):2d}  acc={acc*100:5.1f}%  "
              f"own med={np.median(o):+7.1f}  frn med={np.median(f):+7.1f}  "
              f"sep={np.median(o)-np.median(f):+6.1f} us")
    if tot_n:
        print(f"\n  POOLED = {tot_ok/tot_n*100:.1f}%  (n={tot_n} turns)  vs baseline {BASELINE:.1f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
