"""Brain2 v2 — TDoA estimator kill-test bench (offline, on real field audio).

WHY A BENCH
-----------
The firmware picks argmax of a bandpassed cross-correlation. Two facts
kill that method outright:

  1. Correlation main-lobe width ~ 1/BW. For a 300-3500 Hz band that is
     ~286 us. The ENTIRE physical delay range of this geometry is
     +-81 us. The "peak" we search for lives INSIDE one broad lobe whose
     maximum is set by the source's spectral envelope, not by arrival
     time. Measured prominence of that peak: 0.027-0.055 (a ridge).
  2. Opening the search window to +-16 samples does not help: the argmax
     then lands at +125..+180 us, i.e. BEYOND the +81.2 us physical
     maximum of a 27.86 mm baseline. It is tracking a late reflection or
     an envelope lobe, not the direct path.

So threshold tuning is not a fix; the ESTIMATOR has to change. This bench
races candidate estimators on the real field recordings and scores them
against the only hand-labelled file we have (REC_0009_2554).

Candidates
----------
  gcc   : GCC-PHAT (whitened cross-spectrum) argmax, extended search
  slope : weighted least-squares fit of cross-spectrum PHASE vs frequency
  slope_hi : same, restricted to a higher band (1.2-3.5 kHz)
  slope_phat : same but with PHAT whitening before the phase fit

Scoring: per-frame and per-turn separation between the hand-labelled
owner windows and the hand-labelled friend windows.

Usage:  python tools/tdoa_bench.py
"""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
WIN = 2400
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.039279, 0.078558, 0.039279]
LP_A = [1.0, -1.366408, 0.523525]
US = 1e6 / RATE
K_MAX = 16

# REC_0009_2554 hand labels (user timeline, 2026-10-19 field session).
GT_0009 = [
    (0.0, 29.0, "owner"),
    (29.0, 39.0, "friend_front"),
    (39.0, 43.0, "owner"),
    (43.0, 44.8, "friend_beside"),
    (44.8, 47.0, "owner"),   # user correction: 44.8-45.8 is the owner
    (47.0, 48.0, "friend_beside"),
    (48.0, 52.1, "owner"),
]


def bandpass(x):
    return lfilter(LP_B, LP_A, lfilter(LP_B, LP_A, lfilter(HP_B, HP_A, x)))


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def cross_spectrum(bfs, bts, n_fft=4096):
    n_fft = max(n_fft, 1 << int(np.ceil(np.log2(len(bfs) * 4))))
    F = np.fft.rfft(bfs, n_fft)
    T = np.fft.rfft(bts, n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / RATE)
    return freqs, F * np.conj(T)


def est_gcc(freqs, cross, f_lo=300.0, f_hi=3500.0):
    band = (freqs >= f_lo) & (freqs <= f_hi)
    g = np.zeros_like(cross)
    g[band] = cross[band] / (np.abs(cross[band]) + 1e-12)
    cc = np.fft.irfft(g, n=len(g) * 2 - 2)
    lags = np.fft.fftfreq(len(cc), d=1.0 / RATE)
    sel = (lags >= -K_MAX * US) & (lags <= K_MAX * US)
    if sel.sum() < 5:
        return None
    l, v = lags[sel], cc[sel]
    i = int(np.argmax(v))
    return dict(tau=float(l[i]), prom=float(v[i] - np.median(v)), conf=float(v[i] / (np.abs(v).max() + 1e-12)))


def est_slope(freqs, cross, f_lo=300.0, f_hi=3500.0, phat=False, trim=15):
    band = (freqs >= f_lo) & (freqs <= f_hi)
    x = freqs[band]
    c = cross[band].copy()
    if phat:
        c = c / (np.abs(c) + 1e-12)
    y = np.angle(c)
    w = np.abs(c)
    if len(w) > 20 and trim:
        keep = w >= np.percentile(w, trim)
        x, y, w = x[keep], y[keep], w[keep]
    sw = w.sum()
    mx = (w * x).sum() / sw
    my = (w * y).sum() / sw
    vx = (w * (x - mx) ** 2).sum()
    if vx <= 0:
        return None
    b = (w * (x - mx) * (y - my)).sum() / vx
    a = my - b * mx
    resid = y - (a + b * x)
    return dict(tau=float(-b / (2 * np.pi) * 1e6),
                rms=float(np.sqrt((w * resid ** 2).sum() / sw)),
                n=int(len(x)))


def analyze(p):
    d = load(p)
    if d is None:
        return None
    front, top = d
    nwin = min(len(front) // WIN, len(top) // WIN)
    bpf, bpt = bandpass(front), bandpass(top)
    out = []
    for w in range(nwin):
        fs = front[w * WIN:(w + 1) * WIN]
        ts = top[w * WIN:(w + 1) * WIN]
        rms = float(max(np.sqrt(np.mean(fs ** 2)), np.sqrt(np.mean(ts ** 2))))
        if rms < 0.003:
            continue
        bfs = bpf[w * WIN:(w + 1) * WIN]
        bts = bpt[w * WIN:(w + 1) * WIN]
        freqs, cross = cross_spectrum(bfs, bts)
        rec = dict(w=w, t=round(w * 0.05, 2), rms=rms)
        g = est_gcc(freqs, cross)
        rec["gcc"] = g["tau"] if g else np.nan
        rec["gcc_prom"] = g["prom"] if g else np.nan
        for name, kw in (("slope", dict(f_lo=300, f_hi=3500)),
                         ("slope_hi", dict(f_lo=1200, f_hi=3500)),
                         ("slope_phat", dict(f_lo=300, f_hi=3500, phat=True))):
            r = est_slope(freqs, cross, **kw)
            rec[name] = r["tau"] if r else np.nan
            if name == "slope":
                rec["slope_rms"] = r["rms"] if r else np.nan
        out.append(rec)
    return out


def score(recs, key):
    own, fri = [], []
    for a, b, who in GT_0009:
        sel = [r for r in recs if a <= r["t"] < b]
        if not sel:
            continue
        vals = np.array([r[key] for r in sel], dtype=float)
        vals = vals[np.isfinite(vals)]
        if len(vals) == 0:
            continue
        (own if who == "owner" else fri).append((np.median(vals), len(vals)))
    if not own or not fri:
        return None
    o = np.array([m for m, _ in own])
    f = np.array([m for m, _ in fri])
    # best achievable single-threshold accuracy over the 7 labelled windows
    cands = np.unique(np.concatenate([o, f]))
    best = (0, None, None)
    for c in cands:
        acc = (np.sum(o >= c) + np.sum(f < c)) / (len(o) + len(f))
        if acc > best[0]:
            best = (acc, c, (o >= c).sum(), (f < c).sum())
    # frame-level accuracy at that threshold
    fo, ff = [], []
    for a, b, who in GT_0009:
        sel = [r for r in recs if a <= r["t"] < b]
        for r in sel:
            v = r[key]
            if np.isfinite(v):
                (fo if who == "owner" else ff).append(v)
    fo, ff = np.array(fo), np.array(ff)
    c = best[1]
    facc = ((fo >= c).sum() + (ff < c).sum()) / max(1, len(fo) + len(ff))
    return dict(win_acc=best[0], thr=c, sep=float(np.median(o) - np.median(f)),
                o_med=float(np.median(o)), f_med=float(np.median(f)),
                o_iqr=float(np.percentile(o, 75) - np.percentile(o, 25)),
                f_iqr=float(np.percentile(f, 75) - np.percentile(f, 25)),
                frame_acc=facc, n_o=len(fo), n_f=len(ff))


def main():
    base = Path("captures/field_20261019")
    recs = analyze(base / "REC_0009_2554.wav")
    if not recs:
        print("no data")
        return 1
    print("=" * 84)
    print("TDoA ESTIMATOR KILL-TEST — REC_0009_2554 (the only hand-labelled field file)")
    print("=" * 84)
    print(f"{'estimator':<12}{'owner_med':>11}{'friend_med':>12}{'sep':>8}{'o_IQR':>8}"
          f"{'f_IQR':>8}{'win_acc':>9}{'frame_acc':>11}{'thr':>8}")
    for key in ("gcc", "slope", "slope_hi", "slope_phat"):
        s = score(recs, key)
        if not s:
            continue
        print(f"{key:<12}{s['o_med']:>+11.1f}{s['f_med']:>+12.1f}{s['sep']:>+8.1f}"
              f"{s['o_iqr']:>8.1f}{s['f_iqr']:>8.1f}{s['win_acc']*100:>8.0f}%"
              f"{s['frame_acc']*100:>10.1f}%{s['thr']:>+8.1f}")
    print("\n  (win_acc = best single-threshold accuracy over the 7 labelled windows;")
    print("   frame_acc = per-50ms-frame accuracy at that same threshold)")
    print("\n  Per-window medians:")
    hdr = f"  {'window':<20}{'n':>4}"
    for key in ("gcc", "slope", "slope_hi", "slope_phat"):
        hdr += f"{key:>12}"
    print(hdr)
    for a, b, who in GT_0009:
        sel = [r for r in recs if a <= r["t"] < b]
        line = f"  {who+' '+str(a)+'-'+str(b):<20}{len(sel):>4}"
        for key in ("gcc", "slope", "slope_hi", "slope_phat"):
            vals = np.array([r[key] for r in sel], dtype=float)
            vals = vals[np.isfinite(vals)]
            line += f"{np.median(vals):>+12.1f}" if len(vals) else f"{'-':>12}"
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
