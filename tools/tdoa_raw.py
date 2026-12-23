"""Brain2 v2 — sample-level arrival-time inspection (the decisive test).

HARD CONSTRAINT
---------------
For a single point source, the difference in distance to two microphones
can NEVER exceed the distance between those microphones (triangle
inequality). With a 27.86 mm baseline that caps the true arrival delay at
81.2 us, no matter how close the source is.

But impulse-based measurement (tools/tdoa_calib.py) reports a TIGHT
cluster of +169 us in REC_0009 (IQR +145..+197). That is IMPOSSIBLE
for a 27.86 mm baseline. Exactly three explanations:

  (1) the two channels are misaligned in the recording by a fixed number
      of samples (I2S slot skew / DMA / interleave bug),
  (2) the real acoustic separation is far larger than documented,
  (3) the "impulses" being matched are not the same physical event.

This tool separates them by looking at the RAW SAMPLES: for the strongest
events it prints the per-sample envelope of both channels side by side
around the arrival, plus the sample-domain cross-correlation peak.

Run:  python tools/tdoa_raw.py [file.wav]
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
K_MAX = 16


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def strongest(front, top, k=6, win=0.02, min_gap=0.05):
    """Find events strong in BOTH channels, return (t, amplitude)."""
    n = int(win * RATE)
    nf = len(front) // n
    cand = []
    for i in range(nf):
        a, b = i * n, (i + 1) * n
        ef = float(np.max(np.abs(front[a:b])))
        et = float(np.max(np.abs(top[a:b])))
        if ef > 0.02 and et > 0.02:
            cand.append((min(ef, et), a, b))
    cand.sort(reverse=True)
    picked = []
    for amp, a, b in cand:
        if any(not (b <= pa or a >= pb) for _, pa, pb in picked):
            picked.append((amp, a, b))
        if len(picked) >= k:
            break
    picked.sort()
    return picked


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("captures/field_20261019/REC_0009_2554.wav")
    d = load(path)
    if d is None:
        print("need 48kHz stereo")
        return 1
    front, top = d
    print("=" * 100)
    print(f"RAW SAMPLE INSPECTION — {path.name}   (Ch0=Front, Ch1=Top)")
    print("=" * 100)
    for amp, a, b in strongest(front, top):
        seg_f = front[a:b]
        seg_t = top[a:b]
        # sample-domain correlation over +-16 samples
        m = min(len(seg_f), len(seg_t))
        sf, st = seg_f[:m], seg_t[:m]
        lags = np.arange(-K_MAX, K_MAX + 1)
        r = np.array([np.dot(sf[K_MAX + kk:m - K_MAX + kk], st[K_MAX:m - K_MAX]) for kk in lags])
        i = int(np.argmax(r))
        # energy peak location in each channel
        pf = int(np.argmax(np.abs(seg_f)))
        pt = int(np.argmax(np.abs(seg_t)))
        print(f"\n  event t={a / RATE:7.3f}s  amp={amp:.4f}  "
              f"|x| peak FRONT at +{pf:4d} samples, TOP at +{pt:4d} samples "
              f"(difference {pf - pt:+4d} samples = {(pf - pt) * 1e6 / RATE:+6.1f} us)")
        print(f"    cross-correlation peak at lag {lags[i]:+3d} samples "
              f"({lags[i] * 1e6 / RATE:+6.1f} us), r[0]={r[K_MAX]:+.5f} "
              f"r[peak]={r[i]:+.5f} ratio={r[i] / (r[K_MAX] + 1e-12):.2f}")
        # envelope printout: 64 buckets of 25 samples
        nb = 64
        step = m // nb
        bar = "▁▂▃▄▅▆▇█"
        env_f = [float(np.max(np.abs(seg_f[j * step:(j + 1) * step]))) for j in range(nb)]
        env_t = [float(np.max(np.abs(seg_t[j * step:(j + 1) * step]))) for j in range(nb)]
        mx = max(max(env_f), max(env_t), 1e-6)
        print("    FRONT |" + "".join(bar[min(7, int(v / mx * 8))] for v in env_f) + "|")
        print("    TOP   |" + "".join(bar[min(7, int(v / mx * 8))] for v in env_t) + "|")
    return 0


if __name__ == "__main__":
    sys.exit(main())
