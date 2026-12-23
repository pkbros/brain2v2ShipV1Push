#!/usr/bin/env python3
"""click_calib.py - measure the true arrival-time difference of sharp transients.

WHY
---
The wearer's voice reads ~+150 us between the two mics, but the mics are only
32.6 mm apart, so a DIRECT path can never exceed 95.2 us. A click held
straight above the top mic has a known geometry, so it separates

  (a) a real acoustic path in speech (chest/body reflection), from
  (b) a fixed delay inside the mic ports or the front face - which would
      offset EVERY source and explain why a laptop in front also read as owner.

The firmware's estimator is band-limited to 300-2000 Hz for voice, which is
the wrong tool for a click (too broadband -> ambiguous peak): on the 2026-10-21
table test it read +180 us where the true difference was ~0 us. So this tool
uses the BROADBAND (raw) and envelope cross-correlations, which resolve a
transient properly.

PROTOCOL (pendant WORN, not on a table)
  * hand directly ABOVE the pendant, 25-30 cm up (you can see the pendant
    under your hand), tap a key with the other hand: 8-10 times, ~1 s apart
  * then the same at the SIDE, arm's length, at the pendant's height
  * silence before and after
  * expected: straight above ~+85 us (the 32.6 mm baseline's vertical part),
    at the side ~0 us (a lateral source is equidistant)

USAGE
    .venv\\Scripts\\python.exe tools\\click_calib.py captures\\field_20261021\\REC_0011_xxxx.wav
    .venv\\Scripts\\python.exe tools\\click_calib.py <wav> --t0 5 --t1 25
"""
from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
US = 1e6 / RATE


def read_stereo(p):
    with wave.open(str(p), "rb") as w:
        ch, sr, n = w.getnchannels(), w.getframerate(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).reshape(-1, ch)
    return x[:, 0].astype(np.float64) / 32768.0, x[:, 1].astype(np.float64) / 32768.0, sr


def envelope(x, win_us=600.0):
    w = max(1, int(win_us * 1e-6 * RATE))
    p = np.concatenate(([0.0], np.cumsum(x ** 2)))
    out = np.sqrt((p[w:] - p[:-w]) / w)
    return np.concatenate((out, np.zeros(max(0, w - 1))))


def _peak_sub(seg, i):
    """Sub-sample peak position (parabolic) around index i."""
    if i <= 0 or i >= len(seg) - 1:
        return 0.0
    y0, y1, y2 = seg[i - 1], seg[i], seg[i + 1]
    d = y0 - 2 * y1 + y2
    if abs(d) < 1e-12:
        return 0.0
    off = 0.5 * (y0 - y2) / d
    return off if -0.5 <= off <= 0.5 else 0.0


def raw_lag(front, top, c, half_ms=2.0, max_us=3000.0):
    n = int(half_ms * 1e-3 * RATE)
    if c - n < 0 or c + n >= len(front):
        return None, None
    a = front[c - n:c + n] - front[c - n:c + n].mean()
    b = top[c - n:c + n] - top[c - n:c + n].mean()
    if np.sum(a ** 2) < 1e-12 or np.sum(b ** 2) < 1e-12:
        return None, None
    k = int(max_us * 1e-6 * RATE)
    num = np.correlate(a, b, "full")
    mid = num.size // 2
    seg = num[mid - k:mid + k + 1]
    i = int(np.argmax(seg))
    peak = seg[i] / (np.sqrt(np.sum(a ** 2) * np.sum(b ** 2)) + 1e-12)
    return (i - k + _peak_sub(seg, i)) * US, peak


def env_lag(front, top, c, half_ms=20.0, max_us=3000.0):
    n = int(half_ms * 1e-3 * RATE)
    if c - n < 0 or c + n >= len(front):
        return None, None
    a = envelope(front[c - n:c + n]); b = envelope(top[c - n:c + n])
    a = a - a.mean(); b = b - b.mean()
    if np.sum(a ** 2) < 1e-12 or np.sum(b ** 2) < 1e-12:
        return None, None
    k = int(max_us * 1e-6 * RATE)
    num = np.correlate(a, b, "full")
    mid = num.size // 2
    seg = num[mid - k:mid + k + 1]
    i = int(np.argmax(seg))
    peak = seg[i] / (np.sqrt(np.sum(a ** 2) * np.sum(b ** 2)) + 1e-12)
    return (i - k + _peak_sub(seg, i)) * US, peak


def candidates(front, thr=6.0, min_gap_s=0.25):
    """Sharp transients by crest factor in 5 ms frames.

    Ranked (not a fixed threshold) so a noisy take still yields its strongest
    transients - the broadband correlation peak then tells us whether they were
    real.
    """
    w = int(0.005 * RATE)
    n = len(front) // w
    crest = np.zeros(n)
    for k in range(n):
        seg = front[k * w:(k + 1) * w]
        if seg.size:
            crest[k] = np.max(np.abs(seg)) / (np.sqrt(np.mean(seg ** 2)) + 1e-12)
    order = np.argsort(-crest)
    gap = max(1, int(min_gap_s * RATE / w))
    out = []
    floor = max(3.0, thr)
    for j in order:
        if crest[j] < floor:
            break
        if any(abs(j - o) < gap for o in out):
            continue
        seg = front[j * w:(j + 1) * w]
        out.append(j * w + int(np.argmax(np.abs(seg))))
        if len(out) >= 24:
            break
    out.sort()
    return out


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--t0", type=float, default=0.0)
    ap.add_argument("--t1", type=float, default=0.0)
    ap.add_argument("--thr", type=float, default=6.0)
    args = ap.parse_args(argv[1:])

    p = Path(args.wav)
    front, top, sr = read_stereo(p)
    print(f"{p.name}: {len(front)/sr:.2f}s @ {sr} Hz")
    print("  model: straight above the top mic ~+85 us, at the side ~0 us, "
          "hard limit for a direct path = +95.2 us")

    lo = int(args.t0 * sr)
    hi = int(args.t1 * sr) if args.t1 else len(front)
    cands = [c + lo for c in candidates(front[lo:hi], args.thr)]
    if not cands:
        print("  no sharp transients found - is the room quiet? try --t0/--t1 "
              "or --thr 4")
        return 1

    raws, envs = [], []
    print(f"  {len(cands)} transient(s)")
    print("      t_s      raw_xcorr   env_xcorr   peak")
    for c in cands:
        best = None
        for off in range(-1920, 1921, 24):          # +-40 ms in 0.5 ms steps
            rl, rp = raw_lag(front, top, c + off)
            if rl is not None and rp is not None and rp > 0.3:
                if best is None or rp > best[1]:
                    best = (rl, rp, c + off)
        el, ep = env_lag(front, top, c)
        if best is None:
            print(f"    {c/sr:7.3f}   (weak)")
            continue
        raws.append(best[0])
        if el is not None:
            envs.append(el)
        print(f"    {c/sr:7.3f}  {best[0]:+9.1f} us  {('%+9.1f us' % el) if el is not None else '        -'}   {best[1]:.2f}")
    if raws:
        print(f"\n  median BROADBAND arrival difference = {np.median(raws):+.1f} us  "
              f"(n={len(raws)}, spread {np.ptp(raws):.1f} us)")
    if envs:
        print(f"  median envelope arrival difference = {np.median(envs):+.1f} us  (n={len(envs)})")
    print("\n  reading: ~+85 us -> the mic path is clean, the speech excess is the "
          "body reflection.\n          ~+150 us -> a FIXED delay in the mic ports/front face "
          "(hardware fault, fix in enclosure v2).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
