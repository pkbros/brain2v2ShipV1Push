"""Brain2 v2 — deep TDoA forensics for the dual-mic pendant.

WHY THIS EXISTS
---------------
The firmware searches the cross-correlation peak only inside the physical
horizon k in [-4, +4] (48 kHz -> 20.833 us/sample -> +-83.3 us) and then
CLIPS the result to +-MAX_LAG_US (81.22 us). A logged value of exactly
81.2 us therefore carries NO information about how far past the horizon
the true peak sits: it is a clamp, not a measurement.

This tool re-analyses the SAME recorded WAVs with the horizon opened up
(search k in [-16, +16] = +-333 us) so the true arrival-delay
distribution can finally be seen. Nothing here is used for tagging; it
is the measurement instrument that decides whether the current geometry
can ever separate "owner" from "same-height friend beside me".

Usage
-----
    python tools/tdoa_deep.py WAV [--gt "0-29:owner,29-39:friend,..."]
    python tools/tdoa_deep.py WAV --out frames.csv
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

RATE = 48000
WIN = 2400          # 50 ms @ 48 kHz
SUB = 1200          # 25 ms sub-window
K_CALC = 16         # extended search horizon (+-333 us) — analysis only
K_PEAK = 4          # firmware horizon (+-81.2 us)
HP_B = [0.972614, -1.945228, 0.972614]
HP_A = [1.0, -1.944478, 0.945978]
LP_B = [0.039279, 0.078558, 0.039279]
LP_A = [1.0, -1.366408, 0.523525]
SAMPLE_T_US = 1e6 / RATE


def bandpass(x):
    """Same 300-3500 Hz chain as the firmware, continuous filter state."""
    return lfilter(LP_B, LP_A, lfilter(LP_B, LP_A, lfilter(HP_B, HP_A, x)))


def parabolic(r, idx):
    """3-point sub-sample refine (identical form to the firmware)."""
    if idx <= 0 or idx >= len(r) - 1:
        return float(idx)
    y0, y1, y2 = r[idx - 1], r[idx], r[idx + 1]
    div = y0 - 2.0 * y1 + y2
    d = 0.0
    if abs(div) > 1e-9:
        d = 0.5 * (y0 - y2) / div
        if not (-0.5 <= d <= 0.5):
            d = 0.0
    return idx + d - 0  # absolute index into r


def analyze(wav_path, out_csv=None, verbose=True):
    with wave.open(str(wav_path), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        print(f"[SKIP] need 48kHz stereo, got {rate}Hz/{ch}ch")
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    front = pcm[0::2]
    top = pcm[1::2]
    nwin = min(len(front) // WIN, len(top) // WIN)
    bp_f = bandpass(front)
    bp_t = bandpass(top)

    rows = []
    for w in range(nwin):
        fs = front[w * WIN:(w + 1) * WIN]
        ts = top[w * WIN:(w + 1) * WIN]
        bfs = bp_f[w * WIN:(w + 1) * WIN]
        bts = bp_t[w * WIN:(w + 1) * WIN]
        rms_f = float(np.sqrt(np.mean(fs ** 2)))
        rms_t = float(np.sqrt(np.mean(ts ** 2)))
        diff_db = 20.0 * np.log10((rms_t + 1e-6) / (rms_f + 1e-6))
        if max(rms_f, rms_t) < 0.003:
            continue  # below speech gate — same gate the scorer uses

        # ---- firmware parity: 25 ms sub-window with more energy ----
        e0 = np.sum(bfs[:SUB] ** 2) + np.sum(bts[:SUB] ** 2)
        e1 = np.sum(bfs[SUB:] ** 2) + np.sum(bts[SUB:] ** 2)
        sf = bfs[:SUB] if e0 >= e1 else bfs[SUB:]
        st = bts[:SUB] if e0 >= e1 else bts[SUB:]

        # ---- EXTENDED correlation: k in [-16, +16] ----
        lags = np.arange(-K_CALC, K_CALC + 1)
        r_ext = np.empty(len(lags), dtype=np.float64)
        for i, k in enumerate(lags):
            # firmware form: sum_{n=K}^{SUB-K-1} front[n+k] * top[n]
            r_ext[i] = np.dot(sf[K_CALC + k:SUB - K_CALC + k], st[K_CALC:SUB - K_CALC])
        denom = np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12

        i_ext = int(np.argmax(r_ext))
        conf_ext = float(r_ext[i_ext] / denom)
        tau_ext = parabolic(r_ext, i_ext) - K_CALC      # in samples
        k_ext = tau_ext
        lag_ext = float(np.clip(tau_ext * SAMPLE_T_US, -400, 400))

        # ---- firmware-horizon peak (what the device actually saw) ----
        sel = r_ext[K_CALC - K_PEAK:K_CALC + K_PEAK + 1]
        i4 = int(np.argmax(sel))
        k4 = float(i4 - K_PEAK)
        conf4 = float(r_ext[K_CALC - K_PEAK + i4] / denom)
        tau4 = parabolic(r_ext, K_CALC - K_PEAK + i4) - K_CALC
        lag4_fw = float(np.clip(tau4 * SAMPLE_T_US, -81.215, 81.215))

        rows.append(dict(
            w=w, t=round(w * 0.05, 2), rms_f=rms_f, rms_t=rms_t, db=diff_db,
            k_ext=round(k_ext, 3), lag_ext=round(lag_ext, 1), conf_ext=round(conf_ext, 3),
            k4=round(k4, 3), lag4=round(lag4_fw, 1), conf4=round(conf4, 3),
            clamped=int(abs(k_ext) > K_PEAK),
        ))

    if out_csv:
        import csv as _csv
        with open(out_csv, "w", newline="") as f:
            wr = _csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            wr.writeheader()
            wr.writerows(rows)
        if verbose:
            print(f"[saved] {out_csv} ({len(rows)} active frames)")
    return rows


def summarize(rows, gt=None, label="", verbose=True):
    if not rows:
        return
    lag = np.array([r["lag_ext"] for r in rows])
    lag4 = np.array([r["lag4"] for r in rows])
    kex = np.array([r["k_ext"] for r in rows])
    clamped = np.array([r["clamped"] for r in rows])
    if verbose:
        print(f"\n=== {label} — {len(rows)} active frames ===")
        print(f"  EXTENDED peak k_ext: p10={np.percentile(kex,10):+.2f} p50={np.percentile(kex,50):+.2f} "
              f"p90={np.percentile(kex,90):+.2f}  | max|k|={np.abs(kex).max():.2f}")
        print(f"  EXTENDED lag us   : p10={np.percentile(lag,10):+.1f} p50={np.percentile(lag,50):+.1f} "
              f"p90={np.percentile(lag,90):+.1f}")
        print(f"  firmware lag us   : p50={np.percentile(lag4,50):+.1f}   clamped frames: "
              f"{clamped.sum()}/{len(clamped)} ({clamped.mean()*100:.1f}%)")
    if not gt:
        return
    out = []
    for (a, b, who) in gt:
        sel = [r for r in rows if a <= r["t"] < b]
        if len(sel) < 2:
            continue
        le = np.array([r["lag_ext"] for r in sel])
        l4 = np.array([r["lag4"] for r in sel])
        cl = np.array([r["clamped"] for r in sel])
        ce = np.array([r["conf_ext"] for r in sel])
        out.append((who, a, b, len(sel), np.median(le), np.median(l4),
                    cl.mean() * 100, np.median(ce), np.percentile(le, 25), np.percentile(le, 75)))
    if verbose:
        print(f"  {'who':<8}{'window':<16}{'n':>4}{'med_lag_ext':>13}{'med_fw':>9}"
              f"{'clamped%':>10}{'med_conf':>10}{'IQR25':>8}{'IQR75':>8}")
        for w, a, b, n, me, m4, cl, cf, q1, q3 in out:
            print(f"  {w:<8}{f'{a}-{b}s':<16}{n:>4}{me:>+13.1f}{m4:>+9.1f}{cl:>10.1f}{cf:>10.3f}{q1:>+8.1f}{q3:>+8.1f}")
    return out


def parse_gt(spec):
    gt = []
    if not spec:
        return gt
    for part in spec.split(","):
        rng, who = part.split(":")
        a, b = rng.split("-")
        gt.append((float(a), float(b), who.strip().lower()))
    return gt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--gt", help='ground truth: "0-29:owner,29-39:friend,..."')
    ap.add_argument("--out", help="write per-frame CSV")
    args = ap.parse_args()
    rows = analyze(args.wav, args.out)
    if rows:
        summarize(rows, parse_gt(args.gt), label=Path(args.wav).name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
