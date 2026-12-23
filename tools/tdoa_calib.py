"""Brain2 v2 — free ground truth: find impulsive events in the EXISTING audio
and measure the true inter-channel delay on them.

WHY THIS IS THE KEY MEASUREMENT
--------------------------------
A broadband impulse (click, slam, footstep, button press) is the one
signal where the correlation peak DOES land on the direct path: the
impulse is short, so the direct arrival dominates the correlation and the
broad-lobe/envelope problem disappears. The measured peak on an impulse
is therefore a TRUSTWORTHY delay measurement.

That makes the existing field recordings a free calibration set:
  * fixed bias (port recess, I2S L/R slot skew, box diffraction) is
    measurable without a dedicated click test;
  * the estimator's in-situ noise floor is measurable;
  * the "81.2 us is a clamp" claim can be checked against real ground
    truth instead of theory.

Run:  python tools/tdoa_calib.py
"""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.039279, 0.078558, 0.039279]
LP_A = [1.0, -1.366408, 0.523525]
US = 1e6 / RATE
K_MAX = 16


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


def detect_transients(sig, thresh_mult=8.0, min_gap_s=0.15):
    """Crest-factor transient detection on the raw signal."""
    env = np.abs(sig)
    # local median envelope (200 ms window)
    k = RATE // 5
    pad = np.pad(env, (k, k), mode="edge")
    med = np.array([np.median(pad[i:i + 2 * k + 1]) for i in range(0, len(env), 200)])
    med = np.interp(np.arange(len(env)), np.arange(0, len(env), 200), med)
    peaks = []
    min_gap = int(min_gap_s * RATE)
    i = 0
    idx = np.where(env > thresh_mult * (med + 1e-4))[0]
    last = -10 ** 9
    for p in idx:
        if p - last < min_gap:
            continue
        # require a genuine local crest
        a, b = max(0, p - 240), min(len(env), p + 240)
        if p < np.argmax(env[a:b]) + a:
            continue
        peaks.append(p)
        last = p
    return peaks


def delay_on_impulse(front, top, center, pre=0.002, win=0.020):
    """Cross-correlate a short window around an impulse; return tau in us."""
    n = int(win * RATE)
    a = int(center - pre * RATE)   # center is already a SAMPLE index
    b = a + n
    if a < 0 or b > len(front):
        return None
    sf = front[a:b]
    st = top[a:b]
    if np.sqrt(np.mean(sf ** 2)) < 1e-4 or np.sqrt(np.mean(st ** 2)) < 1e-4:
        return None
    lags = np.arange(-K_MAX, K_MAX + 1)
    r = np.array([np.dot(sf[K_MAX + k:n - K_MAX + k], st[K_MAX:n - K_MAX])
                  for k in lags])
    i = int(np.argmax(r))
    y0, y1, y2 = r[i - 1], r[i], r[i + 1]
    d = 0.0
    if 0 < i < len(r) - 1:
        div = y0 - 2 * y1 + y2
        if abs(div) > 1e-9:
            d = 0.5 * (y0 - y2) / div
            if not (-0.5 <= d <= 0.5):
                d = 0.0
    tau = (lags[i] + d) * US
    peak = r[i]
    others = np.delete(r, i)
    prom = peak - others.max()
    return dict(tau=float(tau), prom=float(prom),
                conf=float(peak / (np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12)),
                rms=float(np.sqrt(np.mean(sf ** 2))))


def main():
    base = Path("captures/field_20261019")
    print("=" * 92)
    print("IMPULSE-BASED DELAY MEASUREMENT (free ground truth from existing audio)")
    print("=" *92)
    all_tau = []
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top = d
        # transients must show up in BOTH channels
        pf = detect_transients(front)
        pt = detect_transients(top)
        common = []
        for a in pf:
            if any(abs(a - b) < int(0.005 * RATE) for b in pt):
                common.append(a)
        print(f"\n{p.name}: {len(pf)} front / {len(pt)} top transients, {len(common)} common")
        rows = []
        for c in common:
            r = delay_on_impulse(front, top, c)
            if r:
                rows.append((c / RATE, r))
        rows.sort(key=lambda x: -x[1]["prom"])
        for t, r in rows[:12]:
            print(f"   t={t:7.3f}s  tau={r['tau']:+8.1f} us  prominence={r['prom']:+.4f} "
                  f"conf={r['conf']:.3f} rms={r['rms']:.4f}")
        if rows:
            taus = np.array([r["tau"] for _, r in rows])
            all_tau.extend(taus.tolist())
            print(f"   -> n={len(taus)} tau median={np.median(taus):+.1f} us "
                  f"IQR=[{np.percentile(taus,25):+.1f},{np.percentile(taus,75):+.1f}]")
    if all_tau:
        a = np.array(all_tau)
        print("\n" + "=" * 92)
        print(f"ALL FILES: n={len(a)} impulse delays  median={np.median(a):+.1f} us  "
              f"mean={a.mean():+.1f}  std={a.std():.1f}  "
              f"min={a.min():+.1f} max={a.max():+.1f}")
        print("  A tight cluster = fixed system bias (measurable, correctable).")
        print("  A wide spread    = the impulse locations vary (geometry working).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
