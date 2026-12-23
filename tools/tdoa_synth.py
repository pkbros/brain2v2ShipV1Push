"""Brain2 v2 — synthetic validation of the TDoA measurement chain.

PROBLEM
-------
Every number so far came from a measurement instrument of unknown
correctness. Before acting on any of it, the instrument must be proven
against a KNOWN answer.

This synthesizes two-channel audio with a KNOWN arrival delay, pushes it
through the same 300-3500 Hz bandpass chain the firmware uses, adds
noise at a realistic SNR, and measures what each estimator reports.

Estimators under test
----------------------
  peak4    : firmware method — argmax of cross-correlation, peak search
             restricted to k in [-4, +4], clipped to +-81.2 us
  peak16   : same, but search opened to k in [-16, +16]
  gcc      : GCC-PHAT (whitened cross-spectrum) argmax, +-16 samples
  slope    : weighted least-squares fit of cross-spectrum phase vs freq
  slope_hi : same over 1.2-3.5 kHz

Source model: speech-like = harmonic stack (F0 120 Hz) under a 1/f-ish
envelope with syllabic amplitude modulation, not white noise. Broadband
noise is the EASY case for correlation; speech-like is the hard case.

Run:  python tools/tdoa_synth.py
"""
import sys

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


def bandpass(x):
    return lfilter(LP_B, LP_A, lfilter(LP_B, LP_A, lfilter(HP_B, HP_A, x)))


def speech_like(n, f0=120.0, seed=0):
    """Harmonic stack with syllabic modulation — a speech-shaped spectrum."""
    rng = np.random.default_rng(seed)
    t = np.arange(n) / RATE
    x = np.zeros(n)
    h = 0
    while h * f0 < 4000:
        amp = 1.0 / (1.0 + (h * f0 / 500.0) ** 1.3)
        ph = rng.uniform(0, 2 * np.pi)
        x += amp * np.sin(2 * np.pi * h * f0 * t + ph)
        h += 1
    x /= np.sqrt(np.mean(x ** 2)) + 1e-12
    # syllabic amplitude modulation (~4 Hz) -> realistic time envelope
    env = 0.5 + 0.5 * np.sin(2 * np.pi * 3.7 * t + 0.7)
    x *= env
    return x


def delay_sig(x, tau_us):
    """Delay x by tau_us (fractional, band-limited) via FFT phase ramp."""
    n = len(x)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / RATE)
    Y = X * np.exp(-2j * np.pi * f * tau_us * 1e-6)
    return np.fft.irfft(Y, n)


def est_peak(sf, st, k_hi):
    lags = np.arange(-k_hi, k_hi + 1)
    r = np.array([np.dot(sf[K_MAX + k:WIN - K_MAX + k], st[K_MAX:WIN - K_MAX])
                  for k in lags])
    i = int(np.argmax(r))
    y0, y1, y2 = r[i - 1], r[i], r[i + 1]
    d = 0.0
    if i > 0 and i < len(r) - 1:
        div = y0 - 2 * y1 + y2
        if abs(div) > 1e-9:
            d = 0.5 * (y0 - y2) / div
            if not (-0.5 <= d <= 0.5):
                d = 0.0
    tau = (lags[i] + d) * US
    if k_hi == 4:
        tau = float(np.clip(tau, -81.215, 81.215))
    return tau


def est_gcc(sf, st):
    n_fft = 4096
    F = np.fft.rfft(sf, n_fft)
    T = np.fft.rfft(st, n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / RATE)
    cross = F * np.conj(T)
    band = (freqs >= 300) & (freqs <= 3500)
    g = np.zeros_like(cross)
    g[band] = cross[band] / (np.abs(cross[band]) + 1e-12)
    cc = np.fft.irfft(g, n_fft)
    # index i -> lag in samples: i for i<n/2, i-n for i>=n/2
    n = len(cc)
    idx = np.arange(n)
    lag_samples = np.where(idx < n // 2, idx, idx - n)
    sel = np.abs(lag_samples) <= K_MAX
    if sel.sum() < 5:
        return np.nan
    l = lag_samples[sel] * US
    v = cc[sel]
    i = int(np.argmax(v))
    return float(l[i])


def est_slope(sf, st, f_lo=300.0, f_hi=3500.0, phat=False):
    n_fft = 4096
    F = np.fft.rfft(sf, n_fft)
    T = np.fft.rfft(st, n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / RATE)
    cross = F * np.conj(T)
    band = (freqs >= f_lo) & (freqs <= f_hi)
    x = freqs[band]
    c = cross[band]
    if phat:
        c = c / (np.abs(c) + 1e-12)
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


def run(tau_true, snr_db, seed=0, trials=6):
    rng = np.random.default_rng(seed)
    n = 24000
    base = speech_like(n, seed=seed)
    delayed = delay_sig(base, tau_true)
    noise = rng.normal(0, 1, n)
    noise /= np.sqrt(np.mean(noise ** 2))
    sig_pow = np.mean(base ** 2)
    noise_pow = sig_pow / (10 ** (snr_db / 10))
    out = {"peak4": [], "peak16": [], "gcc": [], "slope": [], "slope_hi": []}
    for tr in range(trials):
        s = base + noise * np.sqrt(noise_pow)
        d = delayed + noise * np.sqrt(noise_pow)
        bfs, bts = bandpass(s), bandpass(d)
        for w in range(3):
            sf = bfs[w * WIN:(w + 1) * WIN]
            st = bts[w * WIN:(w + 1) * WIN]
            out["peak4"].append(est_peak(sf, st, 4))
            out["peak16"].append(est_peak(sf, st, 16))
            out["gcc"].append(est_gcc(sf, st))
            out["slope"].append(est_slope(sf, st))
            out["slope_hi"].append(est_slope(sf, st, 1200, 3500))
    return {k: (float(np.median(v)), float(np.std(v))) for k, v in out.items()}


def main():
    print("=" * 92)
    print("SYNTHETIC VALIDATION — known delay, speech-like source")
    print("=" * 92)
    for snr in (20.0, 10.0, 0.0):
        print(f"\n--- SNR {snr:+.0f} dB ---")
        print(f"{'true_us':>9}{'peak4':>18}{'peak16':>18}{'gcc':>18}{'slope':>18}{'slope_hi':>18}")
        for tau in (-60.0, -30.0, 0.0, 30.0, 60.0, 78.0):
            r = run(tau, snr)
            line = f"{tau:>9.0f}"
            for k in ("peak4", "peak16", "gcc", "slope", "slope_hi"):
                m, s = r[k]
                line += f"{m:>+11.1f}+-{s:<5.1f}"
            print(line)
    print("\n  values are median +- std of 18 estimates (us); compare to the true delay")
    print("  peak4 is what the firmware does today: clipped at +-81.2 us")
    return 0


if __name__ == "__main__":
    sys.exit(main())
