"""Brain2 v2 — sample-rate truth test.

THE ANOMALY
-----------
Telemetry rows are spaced ~80 ms apart in wall clock, but every row
carries 50 ms (2400 samples) of audio. Either:
  (i)  the I2S is really running at ~30 kHz while the code believes
       48 kHz  ->  every microsecond figure in the project is inflated
       by 48/30 = 1.6x,  the WAV plays 1.6x too fast, and the "+81.2 us
       horizon" is really +-50 us;  or
  (ii) the DMA overruns under SD-write load and 30 ms of real audio is
       DROPPED at every window boundary -> the life logger is silently
       losing 37% of the world (fatal for the product premise).

These have opposite fixes (one-line config change vs. pipeline rework)
and are distinguished by three independent tests:

  TEST 1  dt distribution      : deterministic ~80 ms => rate mismatch;
                                  bursty/jittery => dropped samples.
  TEST 2  boundary continuity  : statistically abnormal steps at window
                                  boundaries => samples were dropped.
  TEST 3  voice F0             : a male voice is 100-150 Hz. If the file
                                  was captured at 30 kHz but written as
                                  48 kHz, the measured F0 reads 1.6x too
                                  high. This test needs NO reference
                                  signal and NO assumptions about the
                                  room.

Run:  python tools/tdoa_rate.py
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE_FILE = 48000


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2], rate


def test_dt(csvp):
    rows = []
    with open(csvp) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            p = line.split(",")
            if len(p) >= 8 and p[0].lstrip("-").isdigit():
                rows.append(float(p[0]))
    t = np.array(rows)
    dt = np.diff(t)
    return dt


def test_boundary_continuity(sig, win=2400, k=200):
    """Is the step at each window boundary typical for its neighbourhood?"""
    nwin = len(sig) // win
    d = np.abs(np.diff(sig))
    z = []
    for w in range(1, nwin):
        b = w * win - 1
        if b < k or b + k >= len(d):
            continue
        local = d[b - k:b + k]
        sd = local.std() + 1e-9
        z.append((d[b] - local.mean()) / sd)
    return np.array(z)


def estimate_f0(sig, fs, fmin=60, fmax=400, win_ms=45):
    """Autocorrelation F0 per voiced frame, median over the file."""
    n = int(win_ms * fs / 1000)
    hop = n // 2
    lo, hi = int(fs / fmax), int(fs / fmin)
    vals = []
    for start in range(0, len(sig) - n, hop):
        seg = sig[start:start + n]
        if np.sqrt(np.mean(seg ** 2)) < 0.01:
            continue
        seg = seg - seg.mean()
        ac = np.correlate(seg, seg, mode="full")[n - 1:]
        if ac[0] <= 0:
            continue
        ac = ac / ac[0]
        seg_ac = ac[lo:hi]
        if len(seg_ac) < 3:
            continue
        k = int(np.argmax(seg_ac))
        if seg_ac[k] < 0.3:
            continue
        vals.append(fs / (k + lo))
    return np.array(vals)


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("SAMPLE-RATE TRUTH TEST")
    print("=" * 100)
    print("\nTEST 1 — telemetry dt distribution (50 ms expected if rate is right)")
    for p in sorted(base.glob("REC_*.csv")):
        if p.name.endswith("_ext.csv"):
            continue
        dt = test_dt(p)
        if len(dt) == 0:
            continue
        uniq, cnt = np.unique(np.round(dt, 1), return_counts=True)
        top = sorted(zip(cnt, uniq), reverse=True)[:4]
        mode = top[0][1]
        print(f"  {p.name:<20} n={len(dt):4d} median={np.median(dt):6.1f} ms | "
              f"most common dt: " + ", ".join(f"{u:.1f}ms x{c}" for c, u in top) +
              f" | implied rate {2400/(mode/1000):7.0f} Hz")

    print("\nTEST 2 — window-boundary continuity (z-score of the step vs local)")
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top, rate = d
        zf = test_boundary_continuity(front)
        zt = test_boundary_continuity(top)
        def tail(z):
            return float((z > 4).mean() * 100)
        print(f"  {p.name:<20} front: mean z={zf.mean():+5.2f} p99={np.percentile(zf,99):+5.2f} "
              f">4sigma={tail(zf):5.2f}%   |   top: mean z={zt.mean():+5.2f} "
              f"p99={np.percentile(zt,99):+5.2f} >4sigma={tail(zt):5.2f}%")

    print("\nTEST 3 — voice F0 (a male speaker is 100-150 Hz; 1.6x => rate bug)")
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top, rate = d
        f0 = estimate_f0(front, rate)
        if len(f0) < 10:
            print(f"  {p.name:<20} not enough voiced frames ({len(f0)})")
            continue
        med = float(np.median(f0))
        print(f"  {p.name:<20} n_frames={len(f0):4d}  F0 median={med:6.1f} Hz  "
              f"p25={np.percentile(f0,25):6.1f} p75={np.percentile(f0,75):6.1f}  "
              f"| if true F0 ~120 Hz, rate would be {rate * med / 120.0:6.0f} Hz")
    return 0


if __name__ == "__main__":
    sys.exit(main())
