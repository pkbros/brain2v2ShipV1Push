"""Brain2 v2 — the two decisions that actually matter, settled on real audio.

WHAT I ALREADY KNOW (measured, tools/tdoa_*.py):
  * The v3 firmware searched k in [-4,+4] and clipped to +-81.2 us. The
    measured owner delays are +124..+185 us, so 71% of frames were pinned
    at the clip. The horizon was simply too small.
  * The correlation peak in a real room is a broad RIDGE (normalized
    prominence 0.003-0.05), not a sharp peak. A per-frame validity gate
    therefore rejects ~99% of frames. The offline scorer that reached
    92.3% per-turn accuracy did NOT gate per frame: it took the argmax
    over a wide range and took the MEDIAN over the frames of a turn.
  * 48 kHz header verified honest (mains harmonics 49.8/99.6/148.7 Hz),
    F0 1.10x vs the 16 kHz corpus, band ends ~13 kHz. No time compression.
  * Level-matched subsets keep +75..+105 us separation, so the lag is
    NOT loudness in disguise (the loudness ban is respected).
  * Absolute threshold does not transfer across sessions (REC_0005 owner
    median +78 us vs REC_0009 +150 us) but the per-session CLUSTER
    SEPARATION does: 80% -> 95% pooled.

THE TWO OPEN QUESTIONS (settled here):
  Q-A  SEARCH WIDTH: how many samples either side?
  Q-B  BAND: 300-2500 Hz (below the aliasing limit for a 50 mm baseline)
       vs 300-3500 Hz (the v3 band, which the offline scorer used).

Method: identical to the firmware, per-turn median, session-adaptive
threshold, scored on the hand labels.

Run:  python tools/tdoa_sweep.py
"""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
FRAME = 2400
SUB = 1200
TURN_GAP_S = 0.30
MIN_TURN_FRAMES = 4

HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP = {2000: ([0.014401, 0.028803, 0.014401], [1.0, -1.632991, 0.690596]),
      2500: ([0.021621, 0.043241, 0.021621], [1.0, -1.543118, 0.629601]),
      3500: ([0.039279, 0.078558, 0.039279], [1.0, -1.366408, 0.523525])}

HAND = {
    "REC_0009_2554.wav": [
        (0.0, 29.0, "owner"), (29.0, 39.0, "friend"), (39.0, 43.0, "owner"),
        (43.0, 44.8, "friend"), (44.8, 47.0, "owner"), (47.0, 48.0, "friend"),
        (48.0, 52.1, "owner"),
    ],
}
SCEN = {
    "REC_0004_2517.wav": "worn, unlabelled", "REC_0005_2531.wav": "worn, unlabelled",
    "REC_0006_2535.wav": "worn, unlabelled", "REC_0007_2542.wav": "BOX ON TABLE",
    "REC_0008_2548.wav": "ROOM SPEAKER", "REC_0009_2554.wav": "worn, owner+friend (HAND)",
    "REC_0010_2561.wav": "worn, unlabelled",
}


def chain(x, lp_hz):
    lb, la = LP[lp_hz]
    y = lfilter(HP_B, HP_A, x)
    y = lfilter(lb, la, y)
    y = lfilter(lb, la, y)
    return y


def frame_lags(front, top, k_max, lp_hz):
    bf, bt = chain(front, lp_hz), chain(top, lp_hz)
    nf = min(len(front), len(top)) // FRAME
    out = []
    for w in range(nf):
        fs_ = bf[w * FRAME:(w + 1) * FRAME]
        ts_ = bt[w * FRAME:(w + 1) * FRAME]
        rms = float(max(np.sqrt(np.mean(front[w * FRAME:(w + 1) * FRAME] ** 2)),
                        np.sqrt(np.mean(top[w * FRAME:(w + 1) * FRAME] ** 2))))
        if rms < 0.006:
            out.append(None)
            continue
        e0 = np.sum(fs_[:SUB] ** 2) + np.sum(ts_[:SUB] ** 2)
        e1 = np.sum(fs_[SUB:] ** 2) + np.sum(ts_[SUB:] ** 2)
        sf = fs_[:SUB] if e0 >= e1 else fs_[SUB:]
        st = ts_[:SUB] if e0 >= e1 else ts_[SUB:]
        r = np.array([np.dot(sf[k_max + k:SUB - k_max + k], st[k_max:SUB - k_max])
                      for k in range(-k_max, k_max + 1)])
        i = int(np.argmax(r))
        tau = float(i - k_max)
        if 0 < i < len(r) - 1:
            y0, y1, y2 = r[i - 1], r[i], r[i + 1]
            div = y0 - 2 * y1 + y2
            if abs(div) > 1e-9:
                d = 0.5 * (y0 - y2) / div
                if -0.5 <= d <= 0.5:
                    tau += d
        out.append(tau * 1e6 / RATE)
    return out


def turns_of(lags):
    turns, cur, last = [], [], None
    for idx, lag in enumerate(lags):
        t = idx * 0.05
        if lag is None:
            if cur and last is not None and (t - last) > TURN_GAP_S:
                turns.append(cur); cur = []
            continue
        if cur and last is not None and (t - last) > TURN_GAP_S:
            turns.append(cur); cur = []
        cur.append((t, lag))
        last = t
    if cur:
        turns.append(cur)
    return [x for x in turns if len(x) >= MIN_TURN_FRAMES]


def f0_of(sig, start, dur=0.045, fmin=70, fmax=320, thr=0.35):
    n = int(dur * RATE)
    a, b = start, start + n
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
    return RATE / (k + lo)


def truth(name, t0, t1):
    if name not in HAND:
        return None
    c = {"owner": 0.0, "friend": 0.0}
    for a, b, w in HAND[name]:
        lo, hi = max(a, t0), min(b, t1)
        if hi > lo:
            c[w] += hi - lo
    if c["owner"] + c["friend"] == 0:
        return None
    return "owner" if c["owner"] >= c["friend"] else "friend"


def evaluate(files, k_max, lp_hz, abs_thr, rel_thr):
    """Per-turn median + session-adaptive threshold; returns labelled turns."""
    out = []
    for p in files:
        with wave.open(str(p), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        front, top = pcm[0::2], pcm[1::2]
        lags = frame_lags(front, top, k_max, lp_hz)
        sess_max, thr = 0.0, abs_thr
        for tr in turns_of(lags):
            med = float(np.median([x[1] for x in tr]))
            if med > sess_max:
                sess_max = med
                thr = max(abs_thr, sess_max * rel_thr)
            is_owner = med >= thr
            t0, t1 = tr[0][0], tr[-1][0]
            lab = truth(p.name, t0, t1)
            src = "hand"
            if lab is None:
                f0s = [f0_of(front, int(t * 20) * FRAME) for t, _ in tr]
                f0s = [v for v in f0s if v > 0]
                f0m = float(np.median(f0s)) if len(f0s) >= 2 else 0
                lab = "owner" if 90 <= f0m < 135 else ("friend" if f0m >= 140 else None)
                src = "pitch"
            if lab:
                out.append((p.name, t0, t1, med, lab, is_owner, src, thr))
    return out


def main():
    base = Path("captures/field_20261019")
    files = sorted(base.glob("REC_*.wav"))
    print("=" * 104)
    print("Q-A/Q-B SWEEP — search width x band, per-turn median + session-adaptive threshold")
    print("=" * 104)
    print(f"{'k_max':>6}{'horizon_us':>12}{'band':>8}{'n_turns':>9}{'correct':>9}{'accuracy':>10}"
          f"{'own_med':>10}{'frn_med':>10}{'sep':>9}")
    results = []
    for k_max in (8, 12, 16, 20, 24):
        for lp_hz in (2000, 2500, 3500):
            rows = evaluate(files, k_max, lp_hz, 110.0, 0.62)
            if not rows:
                continue
            ok = sum(1 for r in rows if r[5] == (r[4] == "owner"))
            own = [r[3] for r in rows if r[4] == "owner"]
            frn = [r[3] for r in rows if r[4] == "friend"]
            om = float(np.median(own)) if own else float("nan")
            fm = float(np.median(frn)) if frn else float("nan")
            results.append((ok / len(rows), k_max, lp_hz, len(rows), om, fm))
            print(f"{k_max:>6}{k_max*1e6/RATE:>12.1f}{lp_hz:>8}{len(rows):>9}{ok:>9}"
                  f"{ok/len(rows)*100:>9.1f}%{om:>+10.1f}{fm:>+10.1f}{om-fm:>+9.1f}")
    results.sort(key=lambda t: -t[0])
    best_acc, best_k, best_lp, best_n, best_om, best_fm = results[0]
    print(f"\n  WINNER: k_max={best_k} (horizon +-{best_k*1e6/RATE:.0f} us), band {best_lp} Hz")
    print(f"           accuracy {best_acc*100:.1f}% over {best_n} labelled turns "
          f"(owner {best_om:+.1f} us, friend {best_fm:+.1f} us)")

    print("\n" + "=" * 104)
    print(f"PER-TURN DETAIL at the winning config")
    print("=" * 104)
    rows = evaluate(files, best_k, best_lp, 110.0, 0.62)
    for name, t0, t1, med, lab, is_owner, src, thr in rows:
        ok = "OK  " if is_owner == (lab == "owner") else "MISS"
        print(f"  {ok} {name:<20} {t0:6.2f}-{t1:6.2f}s lag={med:+8.1f} us thr={thr:6.1f} "
              f"truth={lab:<7}({src}) -> {'OWNER' if is_owner else 'other'}")

    # sensitivity of the threshold
    print("\n" + "=" * 104)
    print("THRESHOLD SENSITIVITY at the winning config")
    print("=" * 104)
    print(f"  {'abs_thr':>9}{'rel_thr':>9}{'correct':>9}{'accuracy':>10}")
    for abs_thr in (0.0, 60.0, 90.0, 110.0, 130.0):
        for rel in (0.0, 0.50, 0.62, 0.70):
            rows = evaluate(files, best_k, best_lp, abs_thr, rel)
            if not rows:
                continue
            ok = sum(1 for r in rows if r[5] == (r[4] == "owner"))
            print(f"  {abs_thr:>9.0f}{rel:>9.2f}{ok:>9}{ok/len(rows)*100:>9.1f}%")
    print("\n  A wide plateau = the result does not depend on a tuned knob.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
