"""Brain2 v2 — validation pass for the extended-horizon TDoA measurement.

THREE QUESTIONS, ONE SCRIPT:

Q1  Is the extended peak (+150 us for owner) a REAL direct-path arrival, or a
    fixed channel offset / correlation artifact? -> Compare extended lag of
    SPEECH frames against near-SILENCE frames. A fixed offset or a
    level-driven artifact shows up in silence too. A real arrival does not.

Q2  Is the peak sharp (a genuine direct-path peak) or a broad ridge / a late
    reflection? -> Print the full correlation profile around the peak.

Q3  Does the separation generalize across all field recordings? -> Run every
    REC_*.wav in the field capture folder.

Run:  python tools/tdoa_valid.py
"""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
WIN = 2400
SUB = 1200
K_CALC = 16
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.039279, 0.078558, 0.039279]
LP_A = [1.0, -1.366408, 0.523525]
SAMPLE_T_US = 1e6 / RATE


def bandpass(x):
    return lfilter(LP_B, LP_A, lfilter(LP_B, LP_A, lfilter(HP_B, HP_A, x)))


def load(wav_path):
    with wave.open(str(wav_path), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def corr_profile(sf, st, k_lo=-16, k_hi=16):
    lags = np.arange(k_lo, k_hi + 1)
    r = np.empty(len(lags))
    for i, k in enumerate(lags):
        r[i] = np.dot(sf[K_CALC + k:SUB - K_CALC + k], st[K_CALC:SUB - K_CALC])
    denom = np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12
    return lags, r / denom


def refine(r, idx):
    if idx <= 0 or idx >= len(r) - 1:
        return float(idx)
    y0, y1, y2 = r[idx - 1], r[idx], r[idx + 1]
    div = y0 - 2 * y1 + y2
    d = 0.0
    if abs(div) > 1e-9:
        d = 0.5 * (y0 - y2) / div
        if not (-0.5 <= d <= 0.5):
            d = 0.0
    return idx + d


def analyze_file(path, verbose=False):
    data = load(path)
    if data is None:
        return None
    front, top = data
    nwin = min(len(front) // WIN, len(top) // WIN)
    bpf, bpt = bandpass(front), bandpass(top)
    recs = []
    for w in range(nwin):
        fs = front[w * WIN:(w + 1) * WIN]
        ts = top[w * WIN:(w + 1) * WIN]
        bfs = bpf[w * WIN:(w + 1) * WIN]
        bts = bpt[w * WIN:(w + 1) * WIN]
        rms = float(max(np.sqrt(np.mean(fs ** 2)), np.sqrt(np.mean(ts ** 2))))
        e0 = np.sum(bfs[:SUB] ** 2) + np.sum(bts[:SUB] ** 2)
        e1 = np.sum(bfs[SUB:] ** 2) + np.sum(bts[SUB:] ** 2)
        sf = bfs[:SUB] if e0 >= e1 else bfs[SUB:]
        st = bts[:SUB] if e0 >= e1 else bts[SUB:]
        lags, r = corr_profile(sf, st)
        i = int(np.argmax(r))
        tau = refine(r, i) - K_CALC
        # prominence: peak height vs the best value OUTSIDE +-2 samples of peak
        mask = np.abs(lags - lags[i]) > 2
        prom = float(r[i] - r[mask].max()) if mask.any() else 0.0
        recs.append(dict(w=w, t=round(w * 0.05, 2), rms=rms,
                         lag=round(float(tau * SAMPLE_T_US), 1),
                         conf=round(float(r[i]), 3), prom=round(prom, 3),
                         k=round(float(tau), 2)))
        if verbose and w in (60, 200, 620, 660, 700, 760, 860, 940):
            prof = " ".join(f"{l*20.83:+6.0f}:{v:+.2f}" for l, v in zip(lags, r))
            print(f"   w={w:4d} t={w*0.05:6.2f}s rms={rms:.4f} peak={tau*SAMPLE_T_US:+7.1f}us "
                  f"conf={r[i]:+.3f} prom={prom:.3f}")
            print(f"        {prof}")
    return recs


def main():
    base = Path("captures/field_20261019")
    wavs = sorted(base.glob("REC_*.wav"))
    print("=" * 78)
    print("Q3 — extended-horizon separation across all field recordings")
    print("=" * 78)
    for p in wavs:
        recs = analyze_file(p)
        if not recs:
            print(f"{p.name}: not 48k stereo")
            continue
        rms = np.array([r["rms"] for r in recs])
        lag = np.array([r["lag"] for r in recs])
        conf = np.array([r["conf"] for r in recs])
        prom = np.array([r["prom"] for r in recs])
        speech = rms >= 0.003
        quiet = rms < 0.0015
        s_lag = lag[speech]
        q_lag = lag[quiet]
        print(f"\n{p.name}  ({len(recs)} frames, {len(recs)*0.05:.1f}s)")
        print(f"  SPEECH frames (rms>=0.003) n={speech.sum():4d} | lag p25={np.percentile(s_lag,25):+7.1f} "
              f"p50={np.percentile(s_lag,50):+7.1f} p75={np.percentile(s_lag,75):+7.1f} us")
        if quiet.sum() > 5:
            print(f"  QUIET  frames (rms<0.0015) n={quiet.sum():4d} | lag p25={np.percentile(q_lag,25):+7.1f} "
                  f"p50={np.percentile(q_lag,50):+7.1f} p75={np.percentile(q_lag,75):+7.1f} us"
                  f"   <-- if this matches speech, the peak is an ARTIFACT")
        print(f"  peak prominence: p50={np.percentile(prom[speech],50):.3f} "
              f"(0 = no isolated peak, just a flat/broad ridge)")

    print("\n" + "=" * 78)
    print("Q2 — correlation profile shape (REC_0009_2554, selected windows)")
    print("=" * 78)
    analyze_file(base / "REC_0009_2554.wav", verbose=True)


if __name__ == "__main__":
    sys.exit(main())
