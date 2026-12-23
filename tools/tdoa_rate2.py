"""Brain2 v2 — cross-device sample-rate control test.

THE PIVOT
---------
The dual-mic CSV telemetry advances 75-80 ms per 50 ms window, yet the
audio is continuous and the voice F0 looks normal. Those facts cannot all
be true unless one of them is measuring the wrong thing.

We have a perfect control: the OLD single-mic recorder wrote 16 kHz WAVs
with correct headers (corpus/*.wav, SD_Recordings/**), the SAME person
speaking. If the dual-mic device is time-compressed (real rate < 48 kHz
but header says 48 kHz), the owner's F0 measured on the dual-mic file
will read HIGH by exactly the compression factor, while the 16 kHz files
give the true F0.

F0 (voice pitch) is rate-invariant content: it scales with whatever rate
you interpret the samples at. So:

    compression_factor = F0_dualmic / F0_16k

If that factor is ~1.0  -> the dual-mic file is at true 48 kHz and the
                           80 ms telemetry is a FIRMWARE-side timing bug
                           (millis() drift), not a data problem.
If that factor is ~1.5  -> the dual-mic file is time-compressed and every
                           microsecond figure in the project is inflated.

Run:  python tools/tdoa_rate2.py
"""
import glob
import sys
import wave
from pathlib import Path

import numpy as np


def load_mono(path, want_rate=None):
    with wave.open(str(path), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 2:
        pcm = pcm[0::2]
    return pcm, rate


def f0_hist(sig, fs, fmin=60, fmax=400, win_ms=45, thr=0.3):
    n = int(win_ms * fs / 1000)
    hop = max(1, n // 2)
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
        w = ac[lo:hi]
        if len(w) < 3:
            continue
        k = int(np.argmax(w))
        if w[k] < thr:
            continue
        vals.append(fs / (k + lo))
    return np.array(vals)


def report(label, path):
    try:
        sig, rate = load_mono(path)
    except Exception as e:
        print(f"  {label:<34} SKIP ({e})")
        return None
    if len(sig) < rate // 2:
        return None
    f0 = f0_hist(sig, rate)
    if len(f0) < 8:
        print(f"  {label:<34} too few voiced frames ({len(f0)})")
        return None
    med = float(np.median(f0))
    print(f"  {label:<34} rate={rate:6d} Hz  n={len(f0):4d}  F0 med={med:6.1f} Hz  "
          f"p25={np.percentile(f0,25):6.1f} p75={np.percentile(f0,75):6.1f}")
    return med


def main():
    print("=" * 96)
    print("CROSS-DEVICE RATE CONTROL — same voice, two recorders")
    print("=" * 96)
    print("\nA) OLD 16 kHz single-mic device (control, headers known good):")
    ctl = []
    for p in sorted(glob.glob("corpus/*.wav")) + sorted(glob.glob("SD_Recordings/*/*.wav"))[:6]:
        m = report(Path(p).name, p)
        if m:
            ctl.append(m)
    ctl_med = float(np.median(ctl)) if ctl else None

    print("\nB) NEW 48 kHz dual-mic device (suspect):")
    new = []
    for p in sorted(glob.glob("captures/field_20261019/REC_*.wav")):
        m = report(Path(p).name, p)
        if m:
            new.append(m)
    new_med = float(np.median(new)) if new else None

    print("\n" + "=" * 96)
    if ctl_med and new_med:
        f = new_med / ctl_med
        print(f"  control F0 (16 kHz device)  = {ctl_med:.1f} Hz")
        print(f"  dual-mic F0 (48 kHz device) = {new_med:.1f} Hz")
        print(f"  compression factor           = {f:.3f}")
        if f > 1.25:
            print("\n  VERDICT: the dual-mic file IS time-compressed.")
            print(f"    Real sample rate ~= 48000 / {f:.3f} = {48000 / f:.0f} Hz")
            print("    => every microsecond value in the project is inflated by "
                  f"{f:.2f}x, and the '81.2 us horizon' is really "
                  f"{81.2 / f:.1f} us.")
        else:
            print("\n  VERDICT: the dual-mic file is at TRUE 48 kHz.")
            print("    => the 75-80 ms telemetry spacing is a firmware timing bug")
            print("       (millis() vs audio clock), NOT lost audio.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
