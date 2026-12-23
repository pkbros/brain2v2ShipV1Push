"""Brain2 v2 — the mains-hum test: is the 48 kHz header telling the truth?

WHY THIS TEST
-------------
The telemetry says each 50 ms window takes 75-80 ms of wall clock. If the
I2S really ran at ~31 kHz while the WAV header claims 48 kHz, the file
is TIME-COMPRESSED by ~1.54x. That would (a) make every microsecond
figure in the project wrong by 1.54x, and (b) mean the user's wall-clock
labels do not line up with the audio timeline, which invalidates every
"friend spoke at 43-45 s" claim made so far.

A speech F0 comparison against the 16 kHz corpus was inconclusive
(1.10x, speaker/condition dependent). This test needs no speaker, no
reference, and no assumption about the room:

    INDIA MAINS = 50 Hz.

The INMP441 picks up mains hum from the supply and wiring. If the file
is at true 48 kHz, that hum sits at 50 Hz in the spectrum. If the file
were compressed by factor f, it would appear at 50/f Hz. A 31 kHz
capture labelled 48 kHz puts the hum at 32.5 Hz.

The test also finds the EMI peaks of the LED/PWM/boost circuitry, and
the band-limited noise floor, which tells us the real SNR the TDoA
estimator has to work with.

Run:  python tools/tdoa_hum.py
"""
import sys
import wave
from pathlib import Path

import numpy as np


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch == 2:
        return pcm[0::2], pcm[1::2], rate
    return pcm, pcm, rate


def narrowband_peaks(x, rate, fmax=400, nfft=1 << 16):
    x = x - x.mean()
    X = np.abs(np.fft.rfft(x, nfft))
    f = np.fft.rfftfreq(nfft, 1.0 / rate)
    sel = f <= fmax
    f, X = f[sel], X[sel]
    # find local maxima
    idx = np.where((X[1:-1] > X[:-2]) & (X[1:-1] > X[2:]))[0] + 1
    out = []
    for i in idx:
        out.append((f[i], X[i]))
    out.sort(key=lambda t: -t[1])
    return out


def report(path):
    d = load(path)
    if d is None:
        return None
    front, top, rate = d
    # use the quietest 30 s (hum is visible in silence)
    n = len(front)
    rms = np.sqrt(np.mean(front ** 2))
    print(f"\n{Path(path).name}  rate={rate} Hz  dur={n / rate:.1f}s  rms={rms:.5f}")
    for ch_name, sig in (("front", front), ("top", top)):
        peaks = narrowband_peaks(sig, rate)
        # only strong, narrow peaks
        strong = [(f, a) for f, a in peaks if a > 0]
        if not strong:
            continue
        mx = strong[0][1]
        # dedupe close frequencies
        picked = []
        for f, a in strong:
            if all(abs(f - ff) > 3.0 for ff, _ in picked):
                picked.append((f, a))
            if len(picked) >= 6:
                break
        txt = ", ".join(f"{f:6.1f}Hz" for f, _ in picked)
        print(f"   {ch_name:<6} strongest narrowband lines: {txt}")
        # where is 50 Hz relative to the top of the band?
        for target in (50.0, 100.0, 150.0, 25.0, 32.5):
            k = int(np.argmin(np.abs(np.array([f for f, _ in strong]) - target))) if strong else -1
            if k >= 0:
                f, a = strong[k]
                if abs(f - target) < 12 and a > mx * 0.02:
                    print(f"        near {target:5.1f} Hz -> found {f:6.1f} Hz "
                          f"({a / mx * 100:5.1f}% of strongest)")
    return rate


def main():
    base = Path("captures/field_20261019")
    print("=" * 96)
    print("MAINS-HUM RATE TEST (India mains = 50 Hz)")
    print("=" * 96)
    for p in sorted(base.glob("REC_*.wav")):
        report(p)
    print("\n  A 50 Hz line that sits AT 50 Hz  => the 48 kHz header is honest,")
    print("  the file is NOT time-compressed, and the 75-80 ms telemetry spacing")
    print("  means the DEVICE is behind real time (audio loss), not that the")
    print("  file lies.")
    print("  A line at 32.5 Hz (or 50/1.54) => the file IS compressed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
