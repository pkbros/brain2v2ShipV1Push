"""Brain2 v2 — is the recorded WAV actually continuous?

TRIGGER
-------
tools/audit_captures.py found telemetry rows spaced ~80 ms apart in wall
clock while each row carries 50 ms (2400 samples) of audio. If the I2S
DMA is being fed slower than 48 kHz, the DMA buffer OVERRUNS and samples
are dropped. The WAV file then contains 50 ms of real audio spliced to
another 50 ms of real audio, with a real-time hole in between. A life
logger with 35% of the session missing is a broken life logger.

TEST
----
A dropped-sample splice shows up as an abrupt waveform step exactly at
the window boundary (sample 2400*k). If the file were truly continuous,
the step at boundaries would be statistically identical to the step
inside windows.

Run:  python tools/splice_test.py
"""
import wave
from pathlib import Path

import numpy as np


def test(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    front = pcm[0::2]
    top = pcm[1::2]
    WIN = 2400
    nwin = min(len(front) // WIN, len(top) // WIN)

    res = {}
    for name, sig in (("front", front), ("top", top)):
        d = np.abs(np.diff(sig))
        # steps at window boundaries vs steps inside windows
        bnd = []
        inner = []
        for k in range(1, nwin):
            bnd.append(d[k * WIN - 1])
            seg = d[(k - 1) * WIN:k * WIN - 1]
            if len(seg):
                inner.append(seg.max())
        bnd = np.array(bnd)
        inner = np.array(inner)
        res[name] = dict(
            bnd_med=float(np.median(bnd)),
            inner_med=float(np.median(inner)),
            bnd_p99=float(np.percentile(bnd, 99)),
            inner_p99=float(np.percentile(inner, 99)),
            bnd_max=float(bnd.max()),
        )
    return res, nwin, rate


def main():
    base = Path("captures/field_20261019")
    print("=" * 92)
    print("CONTINUITY TEST — step discontinuity at window boundaries vs inside windows")
    print("=" * 92)
    for p in sorted(base.glob("REC_*.wav")):
        res, nwin, rate = test(p)
        print(f"\n{p.name}  ({nwin} windows @ 48 kHz)")
        for name in ("front", "top"):
            r = res[name]
            ratio = r["bnd_med"] / max(r["inner_med"], 1e-9)
            print(f"  {name:<6} boundary-step median {r['bnd_med']:.5f} | interior max-step median "
                  f"{r['inner_med']:.5f} | ratio {ratio:5.2f}x  "
                  f"| p99 {r['bnd_p99']:.4f} vs {r['inner_p99']:.4f} | boundary MAX {r['bnd_max']:.3f}")
    print("\n  A ratio near 1.0  => file is continuous (no splices).")
    print("  A ratio far above 1 => samples are dropped at window boundaries (spliced audio).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
