"""Brain2 v2 — estimator bake-off against in-file impulse ground truth.

THE TEST
--------
A broadband impulse (click, snap, plosive) is the one signal whose
correlation peak IS the direct path. So in any file, an impulse gives a
REFERENCE delay that needs no labels and no geometry assumptions.

For every impulse we then measure the SAME estimators on the speech
frames immediately around it. If an estimator is measuring arrival time,
its output on nearby speech must agree with the impulse reference.
Correlation ~ 0 means the estimator is NOT measuring arrival time, no
matter how good the threshold looks on a hand-labelled file.

Run:  python tools/tdoa_bakeoff.py
"""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
WIN = 2400
K_MAX = 16
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.039279, 0.078558, 0.039279]
LP_A = [1.0, -1.366408, 0.523525]
US = 1e6 / RATE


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


def xcorr_lag(sf, st, k_max=K_MAX):
    """Argmax cross-correlation lag with parabolic refine, in samples."""
    n = len(sf)
    lags = np.arange(-k_max, k_max + 1)
    r = np.array([np.dot(sf[k_max + k:n - k_max + k], st[k_max:n - k_max]) for k in lags])
    i = int(np.argmax(r))
    d = 0.0
    if 0 < i < len(r) - 1:
        y0, y1, y2 = r[i - 1], r[i], r[i + 1]
        div = y0 - 2 * y1 + y2
        if abs(div) > 1e-9:
            d = 0.5 * (y0 - y2) / div
            if not (-0.5 <= d <= 0.5):
                d = 0.0
    return (lags[i] + d) * US, float(r[i] / (np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12))


def gcc_lag(sf, st, f_lo=300.0, f_hi=3500.0, nfft=4096):
    F = np.fft.rfft(sf, nfft)
    T = np.fft.rfft(st, nfft)
    freqs = np.fft.rfftfreq(nfft, 1.0 / RATE)
    cross = F * np.conj(T)
    band = (freqs >= f_lo) & (freqs <= f_hi)
    g = np.zeros_like(cross)
    g[band] = cross[band] / (np.abs(cross[band]) + 1e-12)
    cc = np.fft.irfft(g, nfft)
    n = len(cc)
    idx = np.arange(n)
    lag_s = np.where(idx < n // 2, idx, idx - n)
    sel = np.abs(lag_s) <= K_MAX
    l = lag_s[sel] * US
    v = cc[sel]
    i = int(np.argmax(v))
    return float(l[i]), float(v[i])


def slope_lag(sf, st, f_lo=300.0, f_hi=3500.0, nfft=4096):
    F = np.fft.rfft(sf, nfft)
    T = np.fft.rfft(st, nfft)
    freqs = np.fft.rfftfreq(nfft, 1.0 / RATE)
    cross = F * np.conj(T)
    band = (freqs >= f_lo) & (freqs <= f_hi)
    x, c = freqs[band], cross[band]
    y = np.angle(c)
    w = np.abs(c)
    keep = w >= np.percentile(w, 15)
    x, y, w = x[keep], y[keep], w[keep]
    sw = w.sum()
    mx = (w * x).sum() / sw
    my = (w * y).sum() / sw
    vx = (w * (x - mx) ** 2).sum()
    b = (w * (x - mx) * (y - my)).sum() / vx
    return float(-b / (2 * np.pi) * 1e6)


def find_impulses(front, top, thr=0.02, min_gap_s=0.4, win=0.01):
    """Impulses loud in both channels."""
    n = int(win * RATE)
    out = []
    i = 0
    last = -10 ** 9
    while i + n <= len(front):
        ef = float(np.max(np.abs(front[i:i + n])))
        et = float(np.max(np.abs(top[i:i + n])))
        if ef > thr and et > thr:
            if i - last > int(min_gap_s * RATE):
                out.append(i)
                last = i
            i += n
            continue
        i += n
    return out


def main():
    base = Path("captures/field_20261019")
    print("=" * 104)
    print("ESTIMATOR BAKE-OFF — speech-window estimates vs in-file impulse ground truth")
    print("=" * 104)
    print(f"{'file':<18}{'n_imp':>6}{'ref_us':>9} | "
          f"{'xcorr':>9}{'gcc':>9}{'slope':>9}   {'corr(xc,r)':>11}{'corr(gcc,r)':>12}{'corr(sl,r)':>12}")
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top = d
        bpf, bpt = bandpass(front), bandpass(top)
        imps = find_impulses(front, top)
        rows = []
        for c in imps:
            a = c - int(0.001 * RATE)
            b = a + int(0.010 * RATE)
            if a < 0 or b > len(front):
                continue
            ref, rconf = xcorr_lag(bpf[a:b], bpt[a:b])
            if rconf < 0.5:
                continue
            # speech windows within +-0.4 s of the impulse
            w0 = max(0, (c - int(0.4 * RATE)) // WIN)
            w1 = min(len(front) // WIN, (c + int(0.4 * RATE)) // WIN)
            ex, eg, es = [], [], []
            for w in range(w0, w1):
                sf = bpf[w * WIN:(w + 1) * WIN]
                st = bpt[w * WIN:(w + 1) * WIN]
                if np.sqrt(np.mean(sf ** 2)) < 0.006:
                    continue
                ex.append(xcorr_lag(sf, st)[0])
                eg.append(gcc_lag(sf, st)[0])
                es.append(slope_lag(sf, st))
            if len(ex) >= 3:
                rows.append((ref, np.median(ex), np.median(eg), np.median(es), len(ex)))
        if len(rows) < 3:
            print(f"{p.name:<18}{len(rows):>6}  (too few usable impulses)")
            continue
        arr = np.array([(r[0], r[1], r[2], r[3]) for r in rows])
        refs = arr[:, 0]
        def corr(c):
            if np.std(c) < 1e-9 or np.std(refs) < 1e-9:
                return float("nan")
            return float(np.corrcoef(c, refs)[0, 1])
        print(f"{p.name:<18}{len(rows):>6}{np.median(refs):>+9.1f} | "
              f"{np.median(arr[:,1]):>+9.1f}{np.median(arr[:,2]):>+9.1f}{np.median(arr[:,3]):>+9.1f}   "
              f"{corr(arr[:,1]):>+11.3f}{corr(arr[:,2]):>+12.3f}{corr(arr[:,3]):>+12.3f}")
    print("\n  ref_us   = impulse (ground-truth) delay, median")
    print("  corr(x,r) = correlation between the speech-window estimate and that")
    print("              impulse reference IN THE SAME FILE.")
    print("  corr near 0  => the estimator does not track arrival time at all.")
    print("  corr near 1  => the estimator measures arrival time and can be trusted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
