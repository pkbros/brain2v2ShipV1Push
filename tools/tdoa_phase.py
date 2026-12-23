"""Brain2 v2 — phase-slope TDoA estimator (the fix for the broken peak-picker).

WHY A NEW ESTIMATOR
--------------------
The firmware picks argmax of a bandpassed cross-correlation. For a
300-3500 Hz signal the correlation main lobe is ~1/3500 s = 286 us wide.
The entire physical measurement window is only +-81 us. The peak we search
for therefore sits INSIDE a broad, slowly-varying hill whose maximum is
set by the source's own spectral envelope, not by an arrival time.
Measured evidence (tools/tdoa_valid.py, 7 field files):
  * peak prominence p50 = 0.027-0.055  -> no isolated peak, just a ridge
  * extended argmax lands at +125..+180 us for owner speech, but the
    physical max for a 27.86 mm baseline is +81.2 us -> the argmax is
    tracking a late reflection / envelope lobe, NOT the direct path.

PHASE SLOPE FIX
---------------
The arrival-time difference is a constant delay between channels, so the
cross-spectrum phase difference is a straight line in frequency:
    angle(X_front * conj(X_top)) = -2*pi*f*tau
The SLOPE of that line gives tau directly, with no need to resolve a
correlation peak. Peak-width limits do not apply: over 300-3500 Hz a
tau of 80 us sweeps only 1.76 rad, so no phase unwrapping is needed.

Sign convention: front is LATE by tau when the source is above/front of
the top mic. tau = -(dphase/df) / (2*pi).

Usage:
    python tools/tdoa_phase.py WAV [--gt "0-29:owner,..."]
"""
import argparse
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
WIN = 2400          # 50 ms
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.039279, 0.078558, 0.039279]
LP_A = [1.0, -1.366408, 0.523525]
US = 1e6 / RATE


def bandpass(x):
    return lfilter(LP_B, LP_A, lfilter(LP_B, LP_A, lfilter(HP_B, HP_A, x)))


def phase_slope(f, bfs, bts, f_lo, f_hi, n_fft=4096, weight="mag"):
    """Weighted linear fit of cross-spectrum phase vs frequency -> tau (us)."""
    n = len(bfs)
    n_fft = max(n_fft, 1 << int(np.ceil(np.log2(n * 4))))
    F = np.fft.rfft(bfs, n_fft)
    T = np.fft.rfft(bts, n_fft)
    freqs = np.fft.rfftfreq(n_fft, 1.0 / RATE)
    cross = F * np.conj(T)
    ph = np.angle(cross)
    mag = np.abs(cross)
    sel = (freqs >= f_lo) & (freqs <= f_hi)
    if sel.sum() < 8:
        return None
    x = freqs[sel]
    y = ph[sel]
    w = mag[sel]
    if weight == "mag2":
        w = w ** 2
    elif weight == "flat":
        w = np.ones_like(w)
    # robust-ish: drop the worst 15% by weight (spiky/noisy bins)
    if len(w) > 20:
        keep = w >= np.percentile(w, 15)
        x, y, w = x[keep], y[keep], w[keep]
    # weighted least squares: y = a + b*x  ->  b = slope
    sw = w.sum()
    mx = (w * x).sum() / sw
    my = (w * y).sum() / sw
    vx = (w * (x - mx) ** 2).sum()
    if vx <= 0:
        return None
    b = (w * (x - mx) * (y - my)).sum() / vx
    a = my - b * mx
    # fit quality: weighted RMS residual
    resid = y - (a + b * x)
    rms_res = np.sqrt((w * resid ** 2).sum() / sw)
    tau_us = -b / (2 * np.pi) * 1e6
    return dict(tau=tau_us, rms=rms_res, n=len(x))


def analyze(wav_path, f_lo=300.0, f_hi=3500.0, weight="mag"):
    with wave.open(str(wav_path), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    front, top = pcm[0::2], pcm[1::2]
    nwin = min(len(front) // WIN, len(top) // WIN)
    bpf, bpt = bandpass(front), bandpass(top)
    rows = []
    for w in range(nwin):
        fs = front[w * WIN:(w + 1) * WIN]
        ts = top[w * WIN:(w + 1) * WIN]
        rms = float(max(np.sqrt(np.mean(fs ** 2)), np.sqrt(np.mean(ts ** 2))))
        bfs = bpf[w * WIN:(w + 1) * WIN]
        bts = bpt[w * WIN:(w + 1) * WIN]
        r = phase_slope(None, bfs, bts, f_lo, f_hi, weight=weight)
        if r is None:
            continue
        rows.append(dict(w=w, t=round(w * 0.05, 2), rms=round(rms, 5),
                         tau=round(r["tau"], 1), rms_res=round(r["rms"], 3)))
    return rows


def seg_table(rows, gt):
    out = []
    for (a, b, who) in gt:
        sel = [r for r in rows if a <= r["t"] < b and r["rms"] >= 0.003]
        if len(sel) < 3:
            continue
        tau = np.array([r["tau"] for r in sel])
        res = np.array([r["rms_res"] for r in sel])
        out.append((who, a, b, len(sel), np.median(tau), np.percentile(tau, 25),
                    np.percentile(tau, 75), np.median(res)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--gt")
    ap.add_argument("--f-lo", type=float, default=300.0)
    ap.add_argument("--f-hi", type=float, default=3500.0)
    ap.add_argument("--weight", default="mag")
    ap.add_argument("--all", action="store_true", help="scan all field wavs")
    args = ap.parse_args()

    wavs = [Path(args.wav)] if args.wav else sorted(Path("captures/field_20261019").glob("REC_*.wav"))
    if args.all:
        wavs = sorted(Path("captures/field_20261019").glob("REC_*.wav"))
    for p in wavs:
        rows = analyze(p, args.f_lo, args.f_hi, args.weight)
        if not rows:
            print(f"{p.name}: skip")
            continue
        sp = [r for r in rows if r["rms"] >= 0.003]
        tau = np.array([r["tau"] for r in sp])
        print(f"\n=== {p.name}  band {args.f_lo:.0f}-{args.f_hi:.0f} Hz, weight={args.weight} ===")
        print(f"  speech frames n={len(sp)}  tau p25={np.percentile(tau,25):+7.1f} "
              f"p50={np.percentile(tau,50):+7.1f} p75={np.percentile(tau,75):+7.1f} us")
        if args.gt:
            gt = parse_gt(args.gt)
            for who, a, b, n, med, q1, q3, res in seg_table(rows, gt):
                print(f"    {who:<18} {a:5.1f}-{b:5.1f}s  n={n:4d}  tau med={med:+7.1f} "
                      f"IQR[{q1:+.1f},{q3:+.1f}]  resid={res:.3f}")
    return 0


def parse_gt(spec):
    gt = []
    for part in spec.split(","):
        rng, who = part.split(":")
        a, b = rng.split("-")
        gt.append((float(a), float(b), who.strip()))
    return gt


if __name__ == "__main__":
    sys.exit(main())
