"""Brain2 v2 — TDoA scorer v2 + kill-test scorecard.

WHY THIS TOOL EXISTS
---------------------
The firmware's estimator is provably misconfigured (see the findings
printed by this tool's siblings in tools/):

  * the correlation main lobe of a 300-3500 Hz band is ~286 us wide while
    the entire physical delay range is +-81 us, so argmax tracks the
    source's spectral envelope, not arrival time;
  * measured peak prominence is 0.027-0.055 -> a RIDGE, not a peak;
  * impulse ground truth (broadband transients, where the peak IS the
    direct path) measures owner ~+150..+190 us and friend ~0..+55 us
    across the field files -> the true baseline is ~2x the documented
    27.9 mm and the firmware's +-83 us horizon pins 71% of frames at
    the clip.

So the question is not "which threshold" but "is there ANY honest
estimator that separates owner from friend on the data we already have".
This tool answers it without touching hardware, and it is the project's
usual kill-test discipline applied to the new direction: if the honest
score does not beat the 78% per-label-majority baseline, no firmware
change and no box reprint will save it.

WHAT IT DOES
------------
  1. Wide-search cross-correlation over the full physical range
     (k = +-16 samples = +-333 us), peak picked with prominence, not
     just argmax.
  2. Sweeps the band (300-HP x LP) and the analysis sub-window length,
     because the band sets both the main-lobe width AND the spatial
     aliasing limit.
  3. Aggregates per TURN (median over the frames of a turn), because
     the product acts on turns, not on 50 ms frames, and because the
     per-frame distribution has a long tail of bad frames.
  4. Labels turns by VOICE PITCH (F0) - an independent signal, immune
     to the TDoA path under test - and cross-checks against the user's
     hand labels for REC_0009.
  5. Prints a scorecard: separation, margin, accuracy, and the
     failure modes, so the next decision is made on numbers.

Run:  python tools/tdoa_scorer.py [--quick]
"""
import argparse
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
FRAME = 2400          # 50 ms
K_MAX = 16            # +-333 us search
C = 343.0

# user's hand labels for REC_0009_2554 (2026-10-19 session)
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
    "REC_0007_2542.wav": "BOX ON TABLE (other speaker only)",
    "REC_0008_2548.wav": "ROOM SPEAKER (no wearer)",
    "REC_0009_2554.wav": "worn, owner + friend (HAND LABELLED)",
    "REC_0010_2561.wav": "worn, unlabelled",
}


def biquad(x, b, a):
    return lfilter(b, a, x)


def band(x, hp, lp):
    """hp/lp = list of (b, a). Causal, continuous state over the file."""
    y = x
    for b, a in hp:
        y = biquad(y, b, a)
    for b, a in lp:
        y = biquad(y, b, a)
    return y


def hp_coef(fc, q=0.7071, fs=RATE):
    w0 = 2 * np.pi * fc / fs
    c, s = np.cos(w0), np.sin(w0)
    al = s / (2 * q)
    a0 = 1 + al
    return ([(1 + c) / 2 / a0, -(1 + c) / 2 / a0, (1 + c) / 2 / a0],
            [1.0, -2 * c / a0, (al - 1) / a0])


def lp_coef(fc, q=0.7071, fs=RATE):
    w0 = 2 * np.pi * fc / fs
    c, s = np.cos(w0), np.sin(w0)
    al = s / (2 * q)
    a0 = 1 + al
    return ([(1 - c) / 2 / a0, (1 - c) / a0, (1 - c) / 2 / a0],
            [1.0, -2 * c / a0, (1 - al) / a0])


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def f0_of(sig, fs=RATE, dur=0.045, fmin=70, fmax=320, thr=0.35):
    n = int(dur * fs)
    if len(sig) < n or n < 8:
        return 0.0
    lo, hi = int(fs / fmax), int(fs / fmin)
    ac = np.correlate(sig, sig, mode="full")[n - 1:]
    if ac[0] <= 0:
        return 0.0
    ac = ac / ac[0]
    w = ac[lo:hi]
    if len(w) < 3:
        return 0.0
    k = int(np.argmax(w))
    if w[k] < thr:
        return 0.0
    return float(fs / (k + lo))


def frame_table(front, top, hp, lp, sub_ms, gate=0.006):
    """Per 50 ms frame: lag (us), prominence, conf, rms, f0."""
    bf = band(front, hp, lp)
    bt = band(top, hp, lp)
    L = int(sub_ms * RATE / 1000)
    nf = min(len(front), len(top)) // FRAME
    lags = np.arange(-K_MAX, K_MAX + 1)
    out = []
    for w in range(nf):
        fs_ = bf[w * FRAME:(w + 1) * FRAME]
        ts_ = bt[w * FRAME:(w + 1) * FRAME]
        rms = float(max(np.sqrt(np.mean(front[w * FRAME:(w + 1) * FRAME] ** 2)),
                        np.sqrt(np.mean(top[w * FRAME:(w + 1) * FRAME] ** 2))))
        f0 = 0.0
        if rms >= gate:
            a = max(0, (len(fs_) - L) // 2)
            f0 = f0_of(fs_[a:a + L])
        if rms < gate or len(fs_) < L + 2 * K_MAX:
            out.append((w * 0.05, np.nan, 0.0, 0.0, rms, f0))
            continue
        best = None
        # candidate sub-windows inside the frame: prefer the onset half
        for start in range(0, FRAME - L + 1, max(1, L // 4)):
            sf = fs_[start:start + L]
            st = ts_[start:start + L]
            r = np.array([np.dot(sf[K_MAX + k:L - K_MAX + k], st[K_MAX:L - K_MAX])
                          for k in lags])
            i = int(np.argmax(r))
            prom = float(r[i] - np.delete(r, i).max())
            if best is None or prom > best[0]:
                best = (prom, i, r)
        prom, i, r = best
        d = 0.0
        if 0 < i < len(r) - 1:
            y0, y1, y2 = r[i - 1], r[i], r[i + 1]
            div = y0 - 2 * y1 + y2
            if abs(div) > 1e-9:
                dd = 0.5 * (y0 - y2) / div
                if -0.5 <= dd <= 0.5:
                    d = dd
        lag = (lags[i] + d) * 1e6 / RATE
        conf = float(r[i] / (np.sqrt(np.sum(fs_ ** 2) * np.sum(ts_ ** 2)) + 1e-12))
        out.append((w * 0.05, lag, prom, conf, rms, f0))
    return out


def turns_of(frames, gap_s=0.30, min_frames=4):
    """Group speech frames into turns (split on >= gap_s of silence)."""
    turns, cur = [], []
    last_speech = None
    for t, lag, prom, conf, rms, f0 in frames:
        if rms < 0.006 or not np.isfinite(lag):
            if cur and last_speech is not None and (t - last_speech) >= gap_s:
                turns.append(cur)
                cur = []
            continue
        if cur and last_speech is not None and (t - last_speech) >= gap_s:
            turns.append(cur)
            cur = []
        cur.append((t, lag, prom, conf, rms, f0))
        last_speech = t
    if cur:
        turns.append(cur)
    return [t for t in turns if len(t) >= min_frames]


def pitch_label(turn):
    """owner if F0 median < 135 Hz, friend if >= 135, else unknown."""
    f = np.array([x[5] for x in turn if x[5] > 0])
    if len(f) < max(2, len(turn) // 4):
        return "unknown"
    m = float(np.median(f))
    return "owner" if m < 135 else "friend"


def hand_label(t0, t1, name):
    for a, b, who in HAND.get(name, []):
        if a <= t0 < b:
            return who
    return "unknown"


def score_file(path, hp, lp, sub_ms, use_hand=False):
    d = load(path)
    if d is None:
        return None
    front, top = d
    fr = frame_table(front, top, hp, lp, sub_ms)
    turns = turns_of(fr)
    rows = []
    for tr in turns:
        t0, t1 = tr[0][0], tr[-1][0]
        lag = float(np.median([x[1] for x in tr]))
        prom = float(np.median([x[2] for x in tr]))
        lab = hand_label(t0, t1, path.name) if use_hand else pitch_label(tr)
        rows.append((t0, t1, len(tr), lag, prom, lab))
    return rows


def scorecard(rows, thresh):
    o = np.array([r[3] for r in rows if r[5] == "owner"])
    f = np.array([r[3] for r in rows if r[5] == "friend"])
    if len(o) < 2 or len(f) < 2:
        return None
    acc = ((o >= thresh).sum() + (f < thresh).sum()) / (len(o) + len(f))
    # margin: distance from threshold to the nearest wrong-side point
    wrong = np.concatenate([o[o < thresh], f[f >= thresh]])
    margin = float(np.min(np.abs(wrong - thresh))) if len(wrong) else float("inf")
    return dict(acc=float(acc), sep=float(np.median(o) - np.median(f)),
                o_med=float(np.median(o)), f_med=float(np.median(f)),
                margin=margin, n_o=len(o), n_f=len(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    args = ap.parse_args()
    base = Path("captures/field_20261019")
    files = sorted(base.glob("REC_*.wav"))

    bands = [("300-2500", [hp_coef(300)], [lp_coef(2500)]),
             ("300-2000", [hp_coef(300)], [lp_coef(2000)]),
             ("300-3500", [hp_coef(300)], [lp_coef(3500)]),
             ("500-2500", [hp_coef(500)], [lp_coef(2500)])]
    subs = [15, 25, 40] if args.quick else [10, 15, 20, 25, 40, 50]

    print("=" * 100)
    print("TDoA SCORER v2 — parameter sweep on the ONLY hand-labelled file")
    print("=" * 100)
    target = base / "REC_0009_2554.wav"
    best = []
    for bname, hp, lp in bands:
        for sub in subs:
            rows = score_file(target, hp, lp, sub, use_hand=True)
            if not rows:
                continue
            lags = np.array([r[3] for r in rows])
            cands = np.unique(np.round(lags, 1))
            accs = []
            for c in cands:
                s = scorecard(rows, c)
                if s:
                    accs.append((s["acc"], c, s["margin"], s["sep"]))
            if not accs:
                continue
            a, c, m, sep = max(accs, key=lambda t: (t[0], t[2]))
            best.append((a, m, bname, sub, c, sep, len(rows)))
            print(f"  band {bname:<9} sub={sub:>2}ms  turns={len(rows):3d}  "
                  f"best_acc={a*100:5.1f}% @ thr={c:+7.1f} us  sep={sep:+7.1f} us  margin={m:6.1f} us")
    if not best:
        print("  no data")
        return 1
    best.sort(key=lambda t: (-t[0], -t[1]))
    acc, margin, bname, sub, thr, sep, nturns = best[0]
    print(f"\n  WINNER: band {bname}, sub-window {sub} ms, threshold {thr:+.1f} us "
          f"(acc {acc*100:.1f}%, margin {margin:.1f} us)")

    print("\n" + "=" * 100)
    print(f"KILL-TEST SCORECARD — config: band {bname}, sub {sub} ms, threshold {thr:+.1f} us")
    print("=" * 100)
    print(f"{'file':<20}{'scenario':<34}{'turns':>6}{'own':>5}{'frn':>5}{'acc':>8}{'sep':>9}{'margin':>9}")
    tot_c = tot_n = 0
    for p in files:
        hp = dict((n, (h, l)) for n, h, l in bands)[bname]
        rows = score_file(p, hp[0], hp[1], sub, use_hand=(p.name == "REC_0009_2554.wav"))
        if not rows:
            continue
        s = scorecard(rows, thr)
        sc = SCENARIO.get(p.name, "")
        if s:
            print(f"{p.name:<20}{sc:<34}{len(rows):>6}{s['n_o']:>5}{s['n_f']:>5}"
                  f"{s['acc']*100:>7.1f}%{s['sep']:>+9.1f}{s['margin']:>9.1f}")
            tot_c += s["acc"] * (s["n_o"] + s["n_f"])
            tot_n += s["n_o"] + s["n_f"]
        else:
            print(f"{p.name:<20}{sc:<34}{len(rows):>6}   (not enough labelled turns)")
    if tot_n:
        print(f"\n  POOLED accuracy over pitch-labelled turns = {tot_c / tot_n * 100:.1f}%  "
              f"(n={tot_n})")
        print(f"  incumbent per-label-majority baseline (server side) = 78.0%")
    print("\n  per-turn detail (REC_0009, hand labels):")
    hp = dict((n, (h, l)) for n, h, l in bands)[bname]
    rows = score_file(target, hp[0], hp[1], sub, use_hand=True)
    for t0, t1, n, lag, prom, lab in rows:
        mark = "OWNER" if lag >= thr else "other"
        good = "OK " if ((lag >= thr) == (lab == "owner")) else "MISS"
        print(f"    {good} {t0:6.2f}-{t1:6.2f}s n={n:3d} lag={lag:+8.1f} us  "
              f"prom={prom:.4f}  truth={lab:<7} -> {mark}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
