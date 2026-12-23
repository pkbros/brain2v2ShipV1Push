"""Brain2 v2 — measure the exact time gap at every window boundary.

THE FORK
--------
Telemetry rows are 75-80 ms apart in wall clock but each carries exactly
50 ms (2400 samples) of audio. Two explanations, opposite fixes:

  (A) SAMPLES DROPPED: the I2S DMA overruns under SD-write load, ~30 ms
      of real audio is discarded at every window boundary, and the file
      plays back with holes. The audio stays at correct pitch. FATAL for
      a life logger ("speech must never be dropped").

  (B) RATE MISMATCH: the I2S really delivers ~30 kHz while the header
      says 48 kHz. The file is complete and continuous but plays 1.6x
      too fast, and every microsecond figure in the project is inflated
      by 1.6x.

TEST: cross-correlate the TAIL of window k against the HEAD of window
k+1 over a wide search range. The alignment offset that maximises the
correlation IS the gap:
  * offset 0            => continuous => (B) rate mismatch
  * offset ~ -30 ms     => 30 ms of real audio missing => (A) drops
  * offset ~ +30 ms     => overlapping/duplicated audio
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
WIN = 2400
MAX_GAP_MS = 60


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2], rate


def gap_at_boundary(sig, w, max_gap_ms=MAX_GAP_MS):
    """Align tail of window w-1 with head of window w; return offset ms."""
    g = int(max_gap_ms * RATE / 1000)
    tail_start = w * WIN - g
    tail_end = w * WIN
    head_start = w * WIN
    head_end = w * WIN + g
    if tail_start < 0 or head_end > len(sig):
        return None
    tail = sig[tail_start:tail_end]
    head = sig[head_start:head_end]
    if np.sqrt(np.mean(tail ** 2)) < 1e-4 or np.sqrt(np.mean(head ** 2)) < 1e-4:
        return None
    # cross-correlate: find shift s (in samples) that best matches
    # head[0:] against tail[-s:]  (i.e. head started s samples after tail end)
    n = len(tail)
    best = (None, -1e30)
    for s in range(0, g, 8):
        a = tail[n - s:] if s > 0 else tail
        b = head[:len(a)]
        if len(b) < 64:
            break
        c = float(np.dot(a, b) / (np.sqrt(np.sum(a ** 2) * np.sum(b ** 2)) + 1e-12))
        if c > best[1]:
            best = (s, c)
    return best


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("WINDOW-BOUNDARY GAP MEASUREMENT")
    print("=" * 100)
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top, rate = d
        nwin = len(front) // WIN
        offs, cors = [], []
        for w in range(1, nwin):
            r = gap_at_boundary(front, w)
            if r and r[1] > 0.15:      # only trust a confident alignment
                offs.append(r[0] / RATE * 1000)
                cors.append(r[1])
        if not offs:
            print(f"  {p.name:<20} no confident boundary alignments")
            continue
        offs = np.array(offs)
        cors = np.array(cors)
        med = float(np.median(offs))
        hist = {}
        for o in offs:
            k = int(round(o / 5) * 5)
            hist[k] = hist.get(k, 0) + 1
        top5 = sorted(hist.items(), key=lambda x: -x[1])[:5]
        print(f"  {p.name:<20} n={len(offs):4d} median offset {med:+6.1f} ms "
              f"(corr median {np.median(cors):.2f}) | common offsets: "
              + ", ".join(f"{k:+d}ms x{v}" for k, v in top5))
    print("\n  offset 0 ms      => file is CONTINUOUS (rate mismatch: WAV header lies)")
    print("  offset ~ -30 ms  => 30 ms of real audio DROPPED at every boundary")
    return 0


if __name__ == "__main__":
    sys.exit(main())
