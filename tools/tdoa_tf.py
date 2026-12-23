"""Brain2 v2 — spectral rolloff + channel transfer function.

TEST A — IS THE 48 kHz HEADER HONEST?
The INMP441 is spec'd 60 Hz-15 kHz with a steep rolloff above ~12-14 kHz.
If the hardware really ran at 48 kHz, the recorded band ends at ~13 kHz.
If the hardware ran at ~32 kHz while the header says 48 kHz, the real
15 kHz content sits at 15*48/32 = 22.5 kHz in the file. The rolloff point
settles it with no speaker and no reference.

TEST B — WHAT IS THE DIFFERENTIAL TRANSFER FUNCTION?
The front port is RECESSED 5 mm inside the front wall; the top port sits
at the edge. A recessed port is a filter with its own phase response, so
H_front/H_top has a phase slope that is NOT a propagation delay. This
is the suspected source of the impossible-to-explain offsets (impulse
delays of +186 us when the geometric maximum is +81 us).

A propagation delay is frequency-INDEPENDENT: the phase slope must be
the same in every band. A filter artifact is frequency-DEPENDENT.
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
    if ch == 2:
        return pcm[0::2], pcm[1::2], rate
    return pcm, pcm, rate


def rolloff(sig, rate):
    """Frequency where the spectrum has dropped 20 dB from its 1 kHz value."""
    x = sig - sig.mean()
    n = 1 << 17
    X = np.abs(np.fft.rfft(x, n)) ** 2
    f = np.fft.rfftfreq(n, 1.0 / rate)
    def band(lo, hi):
        m = (f >= lo) & (f < hi)
        return 10 * np.log10(np.mean(X[m]) + 1e-20)
    ref = band(1000, 2000)
    out = {}
    for tgt in (8000, 10000, 12000, 14000, 16000, 18000, 20000, 22000):
        m = (f >= tgt - 200) & (f < tgt + 200)
        if m.sum() == 0:
            continue
        out[tgt] = band(tgt - 200, tgt + 200) - ref
    return out, ref


def phase_slope_band(front, top, rate, f_lo, f_hi, nfft=1 << 15, label=""):
    """Weighted LS slope of cross-spectrum phase vs frequency -> tau (us)."""
    n = min(len(front), len(top))
    F = np.fft.rfft(front[:n], nfft)
    T = np.fft.rfft(top[:n], nfft)
    freqs = np.fft.rfftfreq(nfft, 1.0 / rate)
    cross = F * np.conj(T)
    band = (freqs >= f_lo) & (freqs <= f_hi)
    x = freqs[band]
    y = np.angle(cross[band])
    w = np.abs(cross[band])
    if len(x) < 10:
        return None
    sw = w.sum()
    mx = (w * x).sum() / sw
    my = (w * y).sum() / sw
    vx = (w * (x - mx) ** 2).sum()
    if vx <= 0:
        return None
    b = (w * (x - mx) * (y - my)).sum() / vx
    a = my - b * mx
    resid = y - (a + b * x)
    rms = float(np.sqrt((w * resid ** 2).sum() / sw))
    return dict(tau=float(-b / (2 * np.pi) * 1e6), rms=rms, n=len(x))


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("TEST A — spectral rolloff (INMP441 band ends ~13-15 kHz)")
    print("=" * 100)
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top, rate = d
        ro, ref = rolloff(front, rate)
        txt = "  ".join(f"{k/1000:.0f}k:{v:+5.1f}dB" for k, v in ro.items())
        print(f"  {p.name:<20} {txt}")
    print("\n  If the band ends at ~13 kHz -> file is true 48 kHz.")
    print("  If the band extends to ~20 kHz -> file is compressed (real rate ~32 kHz).")

    print("\n" + "=" * 100)
    print("TEST B — differential phase slope per band (a real delay is flat across bands)")
    print("=" * 100)
    bands = [(300, 800), (800, 1500), (1500, 2500), (2500, 3500), (3500, 5000),
             (5000, 8000), (8000, 12000)]
    print(f"  {'file':<20}" + "".join(f"{f'{a//1000}-{b//1000}k':>11}" for a, b in bands))
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top, rate = d
        line = f"  {p.name:<20}"
        for a, b in bands:
            r = phase_slope_band(front, top, rate, a, b)
            line += f"{r['tau']:>+11.1f}" if r else f"{'-':>11}"
        print(line)
    print("\n  A propagation delay gives the SAME number in every band.")
    print("  Wildly different numbers per band => phase/filter artifact,")
    print("  not arrival time. (Note: 'slope_hi' in the earlier bench was")
    print("  corrupted by phase wrapping in the sparse high band.)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
