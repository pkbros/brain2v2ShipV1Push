"""Brain2 v2 — is the TDoA measuring instrument trustworthy, and what does the
MEASURED mic geometry actually predict?

WHY THIS EXISTS
---------------
The v4 firmware/design work assumed a baseline of ~50 mm derived from a
geometry FIT against measured delays. The user then measured the real ports
(`mic_position.md`):

    front mic (-15, 0) mm, top mic (0, +29) mm, on the front-face frame,
    mouth 330 +-30 mm above the pendant.

That is a baseline of sqrt(15^2 + 29^2) = 32.7 mm, so the LARGEST delay any
point source can produce is 32.7 mm / c = 95 us. But the field recordings
measure owner delays of +124..+190 us.

Something is inconsistent. This tool settles which of the two is wrong:

  PART A  Instrument bias. Feed the EXACT v4 estimator a signal with a KNOWN
          delay (fractional FFT shift) and see what it reports. If it reports
          +150 us for a true +85 us, the field numbers are inflated and the
          triangle-inequality argument in DESIGN.md must be retracted.
          Tested on (a) a synthetic speech-like harmonic source and (b) real
          pendant speech from REC_0009, so the spectrum is not a toy.

  PART B  Geometry table. With the measured ports, what delay does the owner
          produce, and what do other people produce? Include the tilt
          (front mic 15 mm to the wearer's LEFT of the top mic), which is
          what makes left/right asymmetric.

  PART C  Resolution. Given the measured separation and the measured
          instrument noise, is an owner/other threshold even possible with
          this box? State it as a number, not an opinion.

Run:  python tools/tdoa_instrument.py
"""
import math
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
US = 1e6 / RATE
FRAME = 2400
SUB = 1200
K_CALC = 12

# exact v4 firmware chain
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.014401, 0.028803, 0.014401]
LP_A = [1.0, -1.632991, 0.690596]
C = 343.0


def chain(x):
    y = lfilter(HP_B, HP_A, x)
    y = lfilter(LP_B, LP_A, y)
    y = lfilter(LP_B, LP_A, y)
    return y


def delay_sig(x, tau_us):
    """Fractional, band-limited delay via FFT phase ramp."""
    n = len(x)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1.0 / RATE)
    return np.fft.irfft(X * np.exp(-2j * np.pi * f * tau_us * 1e-6), n)


def frame_lag(top, front):
    """Exact v4 estimator on one 50 ms frame. Returns lag in us (None if quiet)."""
    rms = float(max(np.sqrt(np.mean(top ** 2)), np.sqrt(np.mean(front ** 2))))
    if rms < 0.006:
        return None
    bt, bf = chain(top), chain(front)
    e0 = np.sum(bf[:SUB] ** 2) + np.sum(bt[:SUB] ** 2)
    e1 = np.sum(bf[SUB:] ** 2) + np.sum(bt[SUB:] ** 2)
    sf = bf[:SUB] if e0 >= e1 else bf[SUB:]
    st = bt[:SUB] if e0 >= e1 else bt[SUB:]
    r = np.array([np.dot(sf[K_CALC + k:SUB - K_CALC + k], st[K_CALC:SUB - K_CALC])
                  for k in range(-K_CALC, K_CALC + 1)])
    i = int(np.argmax(r))
    tau = float(i - K_CALC)
    if 0 < i < len(r) - 1:
        y0, y1, y2 = r[i - 1], r[i], r[i + 1]
        div = y0 - 2 * y1 + y2
        if abs(div) > 1e-9:
            d = 0.5 * (y0 - y2) / div
            if -0.5 <= d <= 0.5:
                tau += d
    return tau * US


def speech_like(n, f0=120.0, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(n) / RATE
    x = np.zeros(n)
    h = 0
    while h * f0 < 4000:
        amp = 1.0 / (1.0 + (h * f0 / 500.0) ** 1.3)
        x += amp * np.sin(2 * np.pi * h * f0 * t + rng.uniform(0, 2 * np.pi))
        h += 1
    x /= np.sqrt(np.mean(x ** 2)) + 1e-12
    x *= 0.5 + 0.5 * np.sin(2 * np.pi * 3.7 * t + 0.7)
    return x * 0.02


def real_speech(seconds=12.0):
    """Owner speech from REC_0009 (5-17 s), front channel, mono."""
    p = Path("captures/field_20261019/REC_0009_2554.wav")
    with wave.open(str(p), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    front = pcm[0::2]
    a = int(5.0 * RATE)
    b = a + int(seconds * RATE)
    return front[a:b]


def measure(src, tau_true, snr_db=25.0, seed=1, reps=1):
    """Delay `src` by tau_true into the FRONT channel; return per-frame lags."""
    rng = np.random.default_rng(seed)
    front = delay_sig(src, tau_true)
    top = src.copy()
    if snr_db is not None:
        for sig in (front, top):
            sig += rng.normal(0, np.sqrt(np.mean(sig ** 2) / 10 ** (snr_db / 10)), len(sig))
    out = []
    for w in range(len(src) // FRAME):
        lag = frame_lag(top[w * FRAME:(w + 1) * FRAME],
                        front[w * FRAME:(w + 1) * FRAME])
        if lag is not None:
            out.append(lag)
    return np.array(out)


def delay_us(src_xyz, top_xyz, front_xyz):
    """Exact spherical arrival-time difference (front - top), in us."""
    dt = math.dist(src_xyz, top_xyz)
    df = math.dist(src_xyz, front_xyz)
    return (df - dt) / C * 1e6


def main():
    print("=" * 100)
    print("PART A — INSTRUMENT BIAS: does the v4 estimator report the TRUE delay?")
    print("=" * 100)
    synth = speech_like(int(12 * RATE))
    real = real_speech()
    print(f"{'true_us':>9}{'synthetic_med':>15}{'bias':>9}{'real_speech_med':>18}{'bias':>9}"
          f"{'frame_sd':>10}")
    rows = []
    for tau in (0, 20, 40, 60, 80, 95, 110, 130, 150):
        s = measure(synth, tau, snr_db=25.0)
        r = measure(real, tau, snr_db=25.0)
        sm = float(np.median(s)) if len(s) else float("nan")
        rm = float(np.median(r)) if len(r) else float("nan")
        sd = float(np.std(r)) if len(r) else float("nan")
        rows.append((tau, sm, rm, sd))
        print(f"{tau:>9}{sm:>15.1f}{sm-tau:>+9.1f}{rm:>18.1f}{rm-tau:>+9.1f}{sd:>10.1f}")

    print("\n  Reading: if bias is small the estimator is honest and the field")
    print("  numbers (owner +124..+190 us) contradict a 32.7 mm baseline.")
    print("  If bias grows with the true delay, the ridge is inflating it.")

    print("\n" + "=" * 100)
    print("PART B — MEASURED GEOMETRY (mic_position.md): front mic 15 mm to the")
    print("         wearer's LEFT of the top mic, 29 mm below it -> B = 32.7 mm")
    print("=" * 100)
    # x = wearer's right, y = up, z = forward. Top mic at origin.
    top = (0.0, 0.0, 0.0)
    front = (-0.015, -0.029, 0.0)
    base = math.dist(top, front)
    print(f"  baseline = {base*1000:.1f} mm   tilt from vertical = "
          f"{math.degrees(math.atan2(15, 29)):.1f} deg toward the wearer's LEFT")
    print(f"  MAX possible |delay| = {base/C*1e6:.1f} us  (triangle inequality)\n")

    # mouth 330 +-30 mm above the pendant centre; pendant centre is 29 mm
    # below the top mic, so the mouth is ~301..361 mm above the top mic.
    for h in (301, 330, 361):
        owner = delay_us((0.0, h / 1000, 0.030), top, front)
        print(f"  owner, mouth {h} mm above top mic, 30 mm forward: {owner:+7.1f} us")

    print("\n  other sources (same-height person => mouth also ~330 mm above "
          "the pendant centre):")
    others = [
        ("friend beside 0.3 m, wearer's RIGHT", (0.30, 0.330, 0.0)),
        ("friend beside 0.3 m, wearer's LEFT", (-0.30, 0.330, 0.0)),
        ("friend beside 0.6 m, RIGHT", (0.60, 0.330, 0.0)),
        ("friend beside 0.6 m, LEFT", (-0.60, 0.330, 0.0)),
        ("friend beside 1.0 m, RIGHT", (1.00, 0.330, 0.0)),
        ("friend beside 1.0 m, LEFT", (-1.00, 0.330, 0.0)),
        ("friend in front 1.2 m", (0.0, 0.330, 1.20)),
        ("phone on a table 0.4 m", (0.0, 0.050, 0.40)),
        ("room speaker 2.0 m", (0.0, 0.150, 2.00)),
        ("below the pendant", (0.0, -0.300, 0.0)),
        ("owner looking down (flex 45)", (0.0, 0.200, 0.080)),
        ("owner head turned 60 deg RIGHT", (0.090, 0.310, 0.020)),
        ("owner head turned 60 deg LEFT", (-0.090, 0.310, 0.020)),
    ]
    vals = {}
    for lbl, src in others:
        v = delay_us(src, top, front)
        vals[lbl] = v
        print(f"    {lbl:<40}{v:+8.1f} us")

    print("\n" + "=" * 100)
    print("PART C — RESOLUTION: can a threshold separate owner from a same-height")
    print("         friend with THIS box?")
    print("=" * 100)
    owner_lo = min(delay_us((0.0, h / 1000, 0.030), top, front) for h in (301, 330, 361))
    owner_hi = max(delay_us((0.0, h / 1000, 0.030), top, front) for h in (301, 330, 361))
    worst_r = vals["friend beside 0.3 m, wearer's RIGHT"]
    worst_l = vals["friend beside 0.3 m, wearer's LEFT"]
    print(f"  owner cone (straight-on mouth, 301-361 mm): {owner_lo:+.1f} .. {owner_hi:+.1f} us")
    print(f"  friend 0.3 m RIGHT: {worst_r:+.1f} us   -> gap {owner_lo-worst_r:+.1f} us")
    print(f"  friend 0.3 m LEFT : {worst_l:+.1f} us   -> gap {owner_lo-worst_l:+.1f} us")
    print("\n  A same-height person 0.3 m to the wearer's RIGHT is the hard case:")
    print("  they are nearly ON the tilted baseline, so their delay approaches")
    print("  the owner's. This is geometry, not tuning - the 15 mm lateral")
    print("  offset converts baseline length into azimuth error.")

    # --- what the instrument can resolve
    med_sd = float(np.std(measure(real, 0.0, snr_db=25.0)))
    print(f"\n  measured single-frame noise (sd) at 25 dB SNR: {med_sd:.1f} us")
    print(f"  per-turn median of 20 frames shrinks that to ~{med_sd/math.sqrt(20):.1f} us")
    sep_r = owner_lo - worst_r
    sep_l = owner_lo - worst_l
    print(f"  owner-vs-beside-RIGHT separation {sep_r:+.1f} us  -> "
          f"{'RESOLVABLE' if sep_r > 2*med_sd/math.sqrt(20) else 'NOT resolvable per turn'}")
    print(f"  owner-vs-beside-LEFT  separation {sep_l:+.1f} us  -> "
          f"{'RESOLVABLE' if sep_l > 2*med_sd/math.sqrt(20) else 'NOT resolvable per turn'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
