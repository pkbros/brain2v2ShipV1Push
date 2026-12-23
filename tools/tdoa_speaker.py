"""Brain2 v2 — THE question: does the TDoA delay track the SPEAKER?

Everything upstream of this is instrumentation. This is the question the
whole dual-mic project exists to answer, tested with the least
ambiguous signal available:

  * a broadband impulse (plosive / click) is the one signal whose
    correlation peak IS the direct arrival path — no envelope ambiguity;
  * voice pitch (F0) identifies WHO spoke, with no reliance on anyone's
    memory of clock times.

So for every impulse in REC_0009 we get two independent labels:
    delay    <- from the cross-correlation peak (physics)
    speaker  <- from F0 (owner ~105-125 Hz, friend ~145-200 Hz)
and we check whether the delay separates them.

OUTCOME MATTERS
---------------
delay separates the two speakers  -> the HARDWARE WORKS. The firmware
    threshold and the documented baseline are what need fixing.
delay does NOT separate them      -> the delay is a fixed artefact
    (channel skew / port diffraction / reflection) and the dual-mic
    direction must be killed, not tuned.

Run:  python tools/tdoa_speaker.py
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
WIN = 2400


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def f0_at(sig, center, fs=RATE, dur=0.12, fmin=70, fmax=320):
    n = int(dur * fs)
    a = center - n // 2
    b = a + n
    if a < 0 or b > len(sig):
        return 0.0
    seg = sig[a:b]
    if np.sqrt(np.mean(seg ** 2)) < 0.006:
        return 0.0
    seg = seg - seg.mean()
    ac = np.correlate(seg, seg, mode="full")[n - 1:]
    if ac[0] <= 0:
        return 0.0
    ac /= ac[0]
    lo, hi = int(fs / fmax), int(fs / fmin)
    w = ac[lo:hi]
    if len(w) < 3:
        return 0.0
    k = int(np.argmax(w))
    if w[k] < 0.4:
        return 0.0
    return float(fs / (k + lo))


def impulses(front, top, thr=0.02, min_gap_s=0.4, win=0.01, k_max=32):
    n = int(win * RATE)
    out = []
    i, last = 0, -10 ** 9
    while i + n <= len(front):
        ef = float(np.max(np.abs(front[i:i + n])))
        et = float(np.max(np.abs(top[i:i + n])))
        if ef > thr and et > thr and i - last > int(min_gap_s * RATE):
            a, b = i, i + n
            sf, st = front[a:b], top[a:b]
            lags = np.arange(-k_max, k_max + 1)
            r = np.array([np.dot(sf[k_max + k:n - k_max + k], st[k_max:n - k_max])
                          for k in lags])
            j = int(np.argmax(r))
            conf = r[j] / (np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12)
            if conf > 0.55:
                d = 0.0
                if 0 < j < len(r) - 1:
                    y0, y1, y2 = r[j - 1], r[j], r[j + 1]
                    div = y0 - 2 * y1 + y2
                    if abs(div) > 1e-9:
                        dd = 0.5 * (y0 - y2) / div
                        if -0.5 <= dd <= 0.5:
                            d = dd
                out.append((i, (lags[j] + d) * 1e6 / RATE, conf))
                last = i
            i += n
            continue
        i += n
    return out


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("DOES THE TDoA DELAY TRACK THE SPEAKER? (impulse delay vs voice pitch)")
    print("=" * 100)
    print(f"{'file':<20}{'speaker':<10}{'n':>5}{'med_us':>10}{'p25':>9}{'p75':>9}{'min':>9}{'max':>9}")
    allres = {}
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top = d
        imps = impulses(front, top)
        rows = []
        for idx, tau, conf in imps:
            f0 = f0_at(front, idx)
            if f0 == 0.0:
                continue
            spk = "owner" if f0 < 135 else "friend"
            rows.append((spk, tau, f0, idx / RATE))
        if len(rows) < 4:
            print(f"{p.name:<20}  (only {len(rows)} usable impulses)")
            continue
        for spk in ("owner", "friend"):
            sel = [r for r in rows if r[0] == spk]
            if len(sel) < 3:
                continue
            t = np.array([r[1] for r in sel])
            print(f"{p.name:<20}{spk:<10}{len(sel):>5}{np.median(t):>+10.1f}"
                  f"{np.percentile(t,25):>+9.1f}{np.percentile(t,75):>+9.1f}"
                  f"{t.min():>+9.1f}{t.max():>+9.1f}")
            allres.setdefault((p.name, spk), []).extend(t.tolist())
        print()

    print("=" * 100)
    print("SUMMARY — pooled across files")
    print("=" * 100)
    o = np.array(sum((v for (f, s), v in allres.items() if s == "owner"), []))
    f_ = np.array(sum((v for (f, s), v in allres.items() if s == "friend"), []))
    if len(o) and len(f_):
        print(f"  owner  n={len(o):4d}  median {np.median(o):+7.1f} us  "
              f"IQR [{np.percentile(o,25):+.1f}, {np.percentile(o,75):+.1f}]")
        print(f"  friend n={len(f_):4d}  median {np.median(f_):+7.1f} us  "
              f"IQR [{np.percentile(f_,25):+.1f}, {np.percentile(f_,75):+.1f}]")
        print(f"  separation = {np.median(o) - np.median(f_):+.1f} us")
        # 2-class separability of the pooled distributions
        best = 0
        for c in np.unique(np.concatenate([o, f_])):
            acc = (np.sum(o >= c) + np.sum(f_ < c)) / (len(o) + len(f_))
            best = max(best, acc)
        print(f"  best single-threshold accuracy (pooled) = {best * 100:.1f}%")
    print("\n  NOTE: pooled across files mixes geometries, so per-file rows matter")
    print("  more. The 'friend' bucket in worn files is the near-height")
    print("  friend, the hardest case.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
