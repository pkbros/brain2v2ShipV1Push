"""Brain2 v2 — validate the v4 FIRMWARE ALGORITHM against the real audio.

This is a LINE-BY-LINE port of firmware/dual_mic_rec_v4/dual_mic_rec_v4.ino
(the TDoA part) into Python, run over the real recordings, and scored with
the hand labels. If the firmware's logic does not reproduce the offline
result HERE, it must not be flashed.

What the port mirrors exactly:
  * 300 Hz high-pass (2nd-order biquad) + 2x 2500 Hz low-pass (4th order)
  * 50 ms frames, 25 ms higher-energy half selected as the transient
  * cross-correlation over k in [-12, +12]  (v3 used [-4, +4])
  * peak over the whole range, then PROMINENCE over the rest
  * 3-point parabolic sub-sample refine
  * NO clip to the triangle-inequality bound (v3 clipped at 81.2 us)
  * per-turn accumulation (300 ms silence gap closes a turn), median lag
  * session-adaptive threshold: thr = max(abs_floor, session_max * rel)

Run:  python tools/tdoa_fwsim.py
"""
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
FRAME = 2400
SUB = 1200
K_CALC = 12
K_PEAK = 12
MIN_PROM = 0.02
MIN_CONF = 0.25
ABS_THR = 100.0
REL_THR = 0.62
MIN_TURN_FRAMES = 4
TURN_GAP_S = 0.30

HAND = {
    "REC_0009_2554.wav": [
        (0.0, 29.0, "owner"), (29.0, 39.0, "friend"), (39.0, 43.0, "owner"),
        (43.0, 44.8, "friend"), (44.8, 47.0, "owner"), (47.0, 48.0, "friend"),
        (48.0, 52.1, "owner"),
    ],
}
SCEN = {
    "REC_0004_2517.wav": "worn, unlabelled", "REC_0005_2531.wav": "worn, unlabelled",
    "REC_0006_2535.wav": "worn, unlabelled", "REC_0007_2542.wav": "BOX ON TABLE",
    "REC_0008_2548.wav": "ROOM SPEAKER", "REC_0009_2554.wav": "worn, owner+friend (HAND)",
    "REC_0010_2561.wav": "worn, unlabelled",
}


def biquad(x, b, a):
    return lfilter(b, a, x)


def fw_dsp(front, top):
    """Exact port of the v4 firmware TDoA chain."""
    hp_b, hp_a = [0.972614, -1.945228, 0.972614], [1.0, -1.944478, 0.945978]
    lp_b, lp_a = [0.014401, 0.028803, 0.014401], [1.0, -1.632991, 0.690596]

    def chain(x):
        y = biquad(x, hp_b, hp_a)
        y = biquad(y, lp_b, lp_a)
        y = biquad(y, lp_b, lp_a)
        return y

    bf = chain(front)
    bt = chain(top)
    nf = min(len(front), len(top)) // FRAME
    out = []
    for w in range(nf):
        fs_ = bf[w * FRAME:(w + 1) * FRAME]
        ts_ = bt[w * FRAME:(w + 1) * FRAME]
        rms_f = float(np.sqrt(np.mean(front[w * FRAME:(w + 1) * FRAME] ** 2)))
        rms_t = float(np.sqrt(np.mean(top[w * FRAME:(w + 1) * FRAME] ** 2)))
        e0 = np.sum(fs_[:SUB] ** 2) + np.sum(ts_[:SUB] ** 2)
        e1 = np.sum(fs_[SUB:] ** 2) + np.sum(ts_[SUB:] ** 2)
        sf = fs_[:SUB] if e0 >= e1 else fs_[SUB:]
        st = ts_[:SUB] if e0 >= e1 else ts_[SUB:]
        r = np.array([np.dot(sf[K_CALC + k:SUB - K_CALC + k], st[K_CALC:SUB - K_CALC])
                      for k in range(-K_CALC, K_CALC + 1)])
        k_peak = int(np.argmax(r))
        max_r = r[k_peak]
        second = np.max(np.delete(r, k_peak))
        prom = float(max_r - second)
        denom = np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12
        conf = float(np.clip(max_r / denom, 0, 1))
        # prominence in NORMALIZED units (same as tools/tdoa_valid.py),
        # otherwise the threshold is unit-dependent and meaningless
        prom = prom / denom
        tau = float(k_peak - K_CALC)   # index -> lag offset in samples
        i = k_peak
        # parabolic refine ONLY when the peak is not on the search edge
        # (an edge peak means the true delay may lie outside the window,
        #  so the position must not be trusted either)
        edge = (i <= 0) or (i >= len(r) - 1)
        if not edge:
            y0, y1, y2 = r[i - 1], r[i], r[i + 1]
            div = y0 - 2 * y1 + y2
            if abs(div) > 1e-9:
                d = 0.5 * (y0 - y2) / div
                if -0.5 <= d <= 0.5:
                    tau += d
        lag = tau * 1e6 / RATE          # NO CLIP (v3 clipped here)
        is_active = (rms_f >= 0.006 or rms_t >= 0.006)
        valid = is_active   # firmware v4: no per-frame gate (ridge!)
        out.append(dict(t=w * 0.05, lag=lag, prom=prom, conf=conf, valid=valid,
                        rms=max(rms_f, rms_t)))
    return out


def fw_turns(frames):
    """Turn accumulation + session-adaptive threshold, as in the firmware."""
    turns = []
    cur = []
    last_voice = None
    for f in frames:
        if f["valid"]:
            if cur and last_voice is not None and f["t"] - last_voice > TURN_GAP_S:
                turns.append(cur)
                cur = []
            cur.append(f)
            last_voice = f["t"]
        else:
            if cur and last_voice is not None and f["t"] - last_voice > TURN_GAP_S:
                turns.append(cur)
                cur = []
    if cur:
        turns.append(cur)

    session_max = 0.0
    thr = ABS_THR
    out = []
    for t in turns:
        if len(t) < MIN_TURN_FRAMES:
            continue
        med = float(np.median([x["lag"] for x in t]))
        prom = float(np.median([x["prom"] for x in t]))
        if med > session_max:
            session_max = med
            thr = max(ABS_THR, session_max * REL_THR)
        is_owner = (med >= thr)
        out.append(dict(t0=t[0]["t"], t1=t[-1]["t"], n=len(t), lag=med, prom=prom,
                        owner=is_owner, thr=thr))
    return out


def truth(name, t0, t1):
    if name not in HAND:
        return None
    c = {"owner": 0.0, "friend": 0.0}
    for a, b, w in HAND[name]:
        lo, hi = max(a, t0), min(b, t1)
        if hi > lo:
            c[w] += hi - lo
    if c["owner"] + c["friend"] == 0:
        return None
    return "owner" if c["owner"] >= c["friend"] else "friend"


def f0_of(sig, start, dur=0.045, fmin=70, fmax=320, thr=0.35):
    n = int(dur * RATE)
    a, b = start, start + n
    if a < 0 or b > len(sig):
        return 0.0
    seg = sig[a:b]
    if np.sqrt(np.mean(seg ** 2)) < 0.006:
        return 0.0
    seg = seg - seg.mean()
    ac = np.correlate(seg, seg, mode="full")[n - 1:]
    if ac[0] <= 0:
        return 0.0
    ac = ac / ac[0]
    lo, hi = int(RATE / fmax), int(RATE / fmin)
    w = ac[lo:hi]
    if len(w) < 3:
        return 0.0
    k = int(np.argmax(w))
    if w[k] < thr:
        return 0.0
    return RATE / (k + lo)


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("FIRMWARE v4 ALGORITHM SIMULATION — exact port, run on the real recordings")
    print("=" * 100)
    pooled_ok = pooled_n = 0
    for p in sorted(base.glob("REC_*.wav")):
        with wave.open(str(p), "rb") as wf:
            ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
            raw = wf.readframes(n)
        pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        front, top = pcm[0::2], pcm[1::2]
        fr = fw_dsp(front, top)
        turns = fw_turns(fr)
        nvalid = sum(1 for f in fr if f["valid"])
        print(f"\n{p.name}  ({SCEN.get(p.name,'')})")
        print(f"  frames={len(fr)} valid={nvalid} ({nvalid/max(1,len(fr))*100:.0f}%)  turns={len(turns)}")
        o = f = 0
        for t in turns:
            lab = truth(p.name, t["t0"], t["t1"])
            if lab is None:
                f0s = [f0_of(front, int(x["t"] * 20) * FRAME) for x in
                       fr if abs(x["t"] - t["t0"]) < 1.0]
                f0s = [v for v in f0s if v > 0]
                f0m = float(np.median(f0s)) if len(f0s) >= 2 else 0
                lab = "owner" if 90 <= f0m < 135 else ("friend" if f0m >= 140 else None)
                src = "pitch"
            else:
                src = "hand"
            if lab is None:
                print(f"    {t['t0']:6.2f}-{t['t1']:6.2f}s n={t['n']:3d} lag={t['lag']:+8.1f} "
                      f"prom={t['prom']:.3f} thr={t['thr']:6.1f} -> "
                      f"{'OWNER' if t['owner'] else 'other':6} (unlabelled)")
                continue
            ok = (t["owner"] == (lab == "owner"))
            o += lab == "owner"
            f += lab == "friend"
            pooled_ok += ok
            pooled_n += 1
            print(f"    {'OK ' if ok else 'MISS'} {t['t0']:6.2f}-{t['t1']:6.2f}s n={t['n']:3d} "
                  f"lag={t['lag']:+8.1f} prom={t['prom']:.3f} thr={t['thr']:6.1f} "
                  f"truth={lab:<7}({src}) -> {'OWNER' if t['owner'] else 'other'}")
    print("\n" + "=" * 100)
    if pooled_n:
        print(f"  FIRMWARE v4 ALGORITHM ACCURACY = {pooled_ok/pooled_n*100:.1f}%  (n={pooled_n} turns)")
        print("  incumbent per-label majority   = 78.0%")
        print(f"  VERDICT: {'PASS' if pooled_ok/pooled_n*100 > 78.0 else 'FAIL'} "
              f"(+/- 1 turn = {100/pooled_n:.1f}%)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
