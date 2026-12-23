"""Brain2 v2 — label/audio alignment test via speaker pitch tracking.

WHY THIS IS THE PIVOT
----------------------
Telemetry rows advance 75-80 ms of WALL clock per 50 ms of AUDIO, and
the mains-hum harmonics (49.8 / 99.6 / 148.7 Hz) prove the WAV header's
48 kHz is honest. Together these mean the device fell behind real time:
~28 s of a ~80 s session is NOT in the 52.1 s file.

The user's timeline ("friend spoke 29-39 s", "he came beside me 43-45 s")
was given in the AUDIO timeline the doc assumed. If that assumption is
wrong, the "friend beside me" false-green window is a DIFFERENT piece of
audio than everyone thinks, and the entire root-cause analysis of the
dual-mic failure is chasing a ghost.

TEST: track F0 (voice pitch) through the file. The owner is a male
speaker around 130 Hz; the friend is a different voice. Speaker changes
are then visible as F0 steps. If the steps land at the doc's claimed
times (29 / 39 / 43 / 47 / 48 s) the labels are audio-time and the
false-green analysis stands. If they land elsewhere (e.g. scaled by
1.54x), the labels are wall-clock and the analysis must be redone.

Run:  python tools/tdoa_align.py
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2], rate


def f0_track(sig, fs, hop_s=0.05, win_s=0.05, fmin=70, fmax=320):
    n = int(win_s * fs)
    hop = int(hop_s * fs)
    lo, hi = int(fs / fmax), int(fs / fmin)
    out = []
    for start in range(0, len(sig) - n, hop):
        seg = sig[start:start + n]
        rms = float(np.sqrt(np.mean(seg ** 2)))
        if rms < 0.006:
            out.append((start / fs, 0.0, rms))
            continue
        seg = seg - seg.mean()
        ac = np.correlate(seg, seg, mode="full")[n - 1:]
        if ac[0] <= 0:
            out.append((start / fs, 0.0, rms))
            continue
        ac /= ac[0]
        w = ac[lo:hi]
        k = int(np.argmax(w))
        if w[k] < 0.35:
            out.append((start / fs, 0.0, rms))
            continue
        # parabolic refine
        if 0 < k < len(w) - 1:
            y0, y1, y2 = w[k - 1], w[k], w[k + 1]
            d = y0 - 2 * y1 + y2
            if abs(d) > 1e-12:
                dd = 0.5 * (y0 - y2) / d
                if -0.5 <= dd <= 0.5:
                    k = k + dd
        out.append((start / fs, fs / (k + lo), rms))
    return out


def main():
    p = Path("captures/field_20261019/REC_0009_2554.wav")
    front, top, rate = load(p)
    track = f0_track(front, rate)
    print("=" * 100)
    print("F0 TRACK — REC_0009_2554 front channel (50 ms steps)")
    print("=" * 100)
    print("  t(s)   f0    rms   |  t(s)   f0    rms   |  t(s)   f0    rms")
    rows = [t for t in track if t[2] >= 0.006]
    for i in range(0, len(rows), 3):
        line = ""
        for j in range(3):
            k = i + j
            if k < len(rows):
                t, f, r = rows[k]
                line += f" {t:5.1f} {f:6.1f} {r:5.3f} |"
            else:
                line += "            |"
        print(line)
    # F0 histogram in 1s buckets to spot speaker bands
    print("\n" + "-" * 100)
    print("Per-second F0 summary (voiced frames only): median / p25 / p75 / count")
    for sec in range(int(52.1)):
        sel = [t for t in rows if sec <= t[0] < sec + 1]
        if len(sel) < 4:
            print(f"  {sec:3d}s  (quiet)")
            continue
        f = np.array([t[1] for t in sel])
        print(f"  {sec:3d}s  med={np.median(f):6.1f}  p25={np.percentile(f,25):6.1f}  "
              f"p75={np.percentile(f,75):6.1f}  n={len(f):3d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
