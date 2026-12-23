"""Brain2 v2 — Dual-mic 48 kHz TDoA Spatial Audio Scorer.

Analyzes captures from:
  1. Untethered SD card runs (`REC_XXXX.csv` from `firmware/dual_mic_rec/`)
  2. Tethered live serial captures (`tools/log_serial.py --guide dual_mic`)

Supports:
  - 8-column TDoA binary format (dual_mic_rec: t_ms,rf,rt,diff_db,lag_us,conf,elev,owner)
  - 9-column TDoA spatial format (dual_mic: t_ms,rf,rt,diff_db,lag_us,conf,elev,azim,s_class)
  - 4-column legacy amplitude format

Usage:
    .venv\\Scripts\\python.exe tools\\score_dual_mic.py REC_0001_12345.csv
    .venv\\Scripts\\python.exe tools\\score_dual_mic.py captures\\dual_mic_YYYYMMDD_HHMMSS.csv
    .venv\\Scripts\\python.exe tools\\score_dual_mic.py --latest
"""

import argparse
import glob
import math
import os
import sys
import wave
from collections import defaultdict
from pathlib import Path

import numpy as np


def parse_csv(path):
    segments = []  # list of (label, list of sample dicts)
    cur_label = "unmarked"
    cur_samples = []

    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("# mark "):
                parts = line.split()
                if len(parts) >= 3:
                    if cur_samples:
                        segments.append((cur_label, cur_samples))
                        cur_samples = []
                    cur_label = parts[2].lower()
                continue
            if line.startswith("#"):
                continue

            parts = [p.strip() for p in line.split(",")]
            if parts[0].lstrip("-").isdigit():
                try:
                    if len(parts) >= 9:
                        # 9-col tethered dual_mic schema
                        sample = {
                            "t_ms": int(parts[0]),
                            "rf": float(parts[1]),
                            "rt": float(parts[2]),
                            "diff_db": float(parts[3]),
                            "lag_us": float(parts[4]),
                            "conf": float(parts[5]),
                            "elev": float(parts[6]),
                            "azim": float(parts[7]),
                            "owner": 1 if int(parts[8]) == 1 else 0,
                            "s_class": int(parts[8]),
                            "format": "9col"
                        }
                        cur_samples.append(sample)
                    elif len(parts) == 8:
                        # 8-col SD card dual_mic_rec schema (owner is col 7)
                        sample = {
                            "t_ms": int(parts[0]),
                            "rf": float(parts[1]),
                            "rt": float(parts[2]),
                            "diff_db": float(parts[3]),
                            "lag_us": float(parts[4]),
                            "conf": float(parts[5]),
                            "elev": float(parts[6]),
                            "azim": 0.0,
                            "owner": int(parts[7]),
                            "s_class": int(parts[7]),
                            "format": "8col"
                        }
                        cur_samples.append(sample)
                    elif len(parts) == 4:
                        # 4-col legacy amplitude schema
                        sample = {
                            "t_ms": int(parts[0]),
                            "rf": float(parts[1]),
                            "rt": float(parts[2]),
                            "diff_db": float(parts[3]),
                            "lag_us": 0.0,
                            "conf": 0.0,
                            "elev": 0.0,
                            "azim": 0.0,
                            "owner": 1 if float(parts[3]) >= 3.0 else 0,
                            "s_class": 1 if float(parts[3]) >= 3.0 else 0,
                            "format": "4col"
                        }
                        cur_samples.append(sample)
                except ValueError:
                    continue

    if cur_samples:
        segments.append((cur_label, cur_samples))
    return segments

def analyze_wav_offline(wav_path, owner_lag_thresh_us=42.0):
    """Run offline Pre-Emphasized Time-Domain TDoA vs FFT GCC-PHAT on a recorded 48kHz stereo WAV."""
    print("\n" + "=" * 76)
    print(f"OFFLINE RAW WAV DSP BENCHMARK (Time-Domain Whitened vs FFT GCC-PHAT): {Path(wav_path).name}")
    print("=" * 76)

    with wave.open(str(wav_path), "rb") as wf:
        ch = wf.getnchannels()
        rate = wf.getframerate()
        n_frames = wf.getnframes()
        raw_bytes = wf.readframes(n_frames)

    if ch != 2 or rate != 48000:
        print(f"  [SKIP] Expected 48kHz stereo WAV, got {rate} Hz, {ch} ch.")
        return

    # Unpack 16-bit stereo PCM: Ch0 = Front, Ch1 = Top
    pcm = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    front = pcm[0::2]
    top   = pcm[1::2]

    win_size = 2400  # 50 ms @ 48 kHz
    sub_size = 1200  # 25 ms @ 48 kHz
    max_calc = 5     # compute [-5, +5] lags
    max_peak = 4     # restrict peak picking to physical horizon [-4, +4] (+-81.2 us)
    sample_t_us = 1e6 / rate
    max_lag_us = 81.3

    td_lags, gcc_lags = [], []
    td_owner, gcc_owner = 0, 0
    active_count = 0

    from scipy.signal import lfilter

    # 4th-order (2-stage) Butterworth Bandpass (300 Hz - 3500 Hz @ 48 kHz)
    # Continuous filtering across the entire stream preserves filter state (matches ESP32 firmware)
    hp_b = [0.972614, -1.945228, 0.972614]
    hp_a = [1.0, -1.944478, 0.945978]
    lp_b = [0.039279, 0.078558, 0.039279]
    lp_a = [1.0, -1.366408, 0.523525]

    bp_front = lfilter(lp_b, lp_a, lfilter(lp_b, lp_a, lfilter(hp_b, hp_a, front)))
    bp_top   = lfilter(lp_b, lp_a, lfilter(lp_b, lp_a, lfilter(hp_b, hp_a, top)))

    num_wins = len(front) // win_size
    for w in range(num_wins):
        f_win = front[w * win_size : (w + 1) * win_size]
        t_win = top[w * win_size   : (w + 1) * win_size]

        rms_f = np.sqrt(np.mean(f_win ** 2))
        rms_t = np.sqrt(np.mean(t_win ** 2))
        if max(rms_f, rms_t) < 0.003:
            continue

        active_count += 1

        bp_f = bp_front[w * win_size : (w + 1) * win_size]
        bp_t = bp_top[w * win_size   : (w + 1) * win_size]

        # Select higher-energy 25ms sub-window
        e0 = np.sum(bp_f[:sub_size]**2) + np.sum(bp_t[:sub_size]**2)
        e1 = np.sum(bp_f[sub_size:]**2) + np.sum(bp_t[sub_size:]**2)
        sf = bp_f[:sub_size] if e0 >= e1 else bp_f[sub_size:]
        st = bp_t[:sub_size] if e0 >= e1 else bp_t[sub_size:]

        # --- Method A: Time-Domain Bandpassed Cross-Correlation ---
        r_lag = np.zeros(2 * max_calc + 1, dtype=np.float64)
        for idx, k in enumerate(range(-max_calc, max_calc + 1)):
            f_slice = sf[max_calc + k : sub_size - max_calc + k]
            t_slice = st[max_calc     : sub_size - max_calc]
            r_lag[idx] = np.dot(f_slice, t_slice)

        # Restrict peak search strictly to physical horizon [-max_peak, +max_peak]
        search_slice = r_lag[max_calc - max_peak : max_calc + max_peak + 1]
        k_peak = int(np.argmax(search_slice)) - max_peak
        k_idx = k_peak + max_calc
        denom = np.sqrt(np.sum(sf**2) * np.sum(st**2)) + 1e-12
        conf_td = r_lag[k_idx] / denom

        tau_td = float(k_peak)
        y0, y1, y2 = r_lag[k_idx - 1], r_lag[k_idx], r_lag[k_idx + 1]
        div = y0 - 2.0 * y1 + y2
        if abs(div) > 1e-9:
            delta = 0.5 * (y0 - y2) / div
            if -0.5 <= delta <= 0.5:
                tau_td += delta
        lag_td_us = np.clip(tau_td * sample_t_us, -max_lag_us, max_lag_us)
        td_lags.append(lag_td_us)
        if conf_td >= 0.28 and lag_td_us >= owner_lag_thresh_us:
            td_owner += 1

        # --- Method B: Band-Limited FFT GCC-PHAT on the same 25ms sub-window ---
        # Stopband frequencies (<300 Hz and >3500 Hz) are zeroed out to prevent PHAT
        # division from amplifying low-energy stopband noise into spatial aliasing!
        n_fft = 2048
        F_fft = np.fft.rfft(sf, n=n_fft)
        T_fft = np.fft.rfft(st, n=n_fft)
        # Cross-power spectrum: Front * conj(Top) so positive lag = Top hit first
        G = F_fft * np.conj(T_fft)
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / rate)
        band_mask = (freqs >= 300.0) & (freqs <= 3500.0)
        G_phat = np.where(band_mask, G / (np.abs(G) + 1e-12), 0.0)
        cc_phat = np.fft.irfft(G_phat, n=n_fft)
        # Rearrange lags [-max_calc .. +max_calc]
        cc_shifted = np.concatenate((cc_phat[-max_calc:], cc_phat[:max_calc + 1]))
        g_search = cc_shifted[max_calc - max_peak : max_calc + max_peak + 1]
        g_peak = int(np.argmax(g_search)) - max_peak
        g_idx = g_peak + max_calc
        tau_gcc = float(g_peak)
        y0, y1, y2 = cc_shifted[g_idx - 1], cc_shifted[g_idx], cc_shifted[g_idx + 1]
        div = y0 - 2.0 * y1 + y2
        if abs(div) > 1e-9:
            delta = 0.5 * (y0 - y2) / div
            if -0.5 <= delta <= 0.5:
                tau_gcc += delta
        lag_gcc_us = np.clip(tau_gcc * sample_t_us, -max_lag_us, max_lag_us)
        gcc_lags.append(lag_gcc_us)
        if lag_gcc_us >= owner_lag_thresh_us:
            gcc_owner += 1

    if active_count > 0:
        td_arr = np.array(td_lags)
        gcc_arr = np.array(gcc_lags)
        td_p10, td_p25, td_p50, td_p75, td_p90 = np.percentile(td_arr, [10, 25, 50, 75, 90])
        gcc_p10, gcc_p25, gcc_p50, gcc_p75, gcc_p90 = np.percentile(gcc_arr, [10, 25, 50, 75, 90])

        print(f"  Active 50ms Speech Frames Analyzed : {active_count}")
        print(f"  [Method A] Firmware Bandpass TDoA  : Owner Tagged = {td_owner}/{active_count} ({td_owner/active_count*100:.1f}%) | Mean = {np.mean(td_lags):+6.1f} us")
        print(f"             Percentiles [P10..P90]  : P10={td_p10:+5.1f} | P25={td_p25:+5.1f} | P50={td_p50:+5.1f} | P75={td_p75:+5.1f} | P90={td_p90:+5.1f} us")
        print(f"  [Method B] Full 2048-pt GCC-PHAT   : Owner Tagged = {gcc_owner}/{active_count} ({gcc_owner/active_count*100:.1f}%) | Mean = {np.mean(gcc_lags):+6.1f} us")
        print(f"             Percentiles [P10..P90]  : P10={gcc_p10:+5.1f} | P25={gcc_p25:+5.1f} | P50={gcc_p50:+5.1f} | P75={gcc_p75:+5.1f} | P90={gcc_p90:+5.1f} us")
        diff_methods = np.mean(np.abs(td_arr - gcc_arr))
        print(f"  Mean Absolute Lag Discrepancy      : {diff_methods:.2f} us")
    print("=" * 76 + "\n")


def score_unmarked_session(path, all_samples):
    """Analyze untethered field recording from SD card without benchmark marks."""
    p = Path(path)
    total_frames = len(all_samples)
    dur_s = (total_frames * 0.05) if total_frames > 0 else 0.0

    wav_path = p.with_suffix(".wav")
    has_wav = wav_path.exists()
    wav_size_mb = (wav_path.stat().st_size / (1024 * 1024)) if has_wav else 0.0

    json_path = p.with_suffix(".json")
    has_json = json_path.exists()

    # Determine noise floor from bottom 10% lowest energy frames
    all_rms = [max(s["rf"], s["rt"]) for s in all_samples]
    all_rms_sorted = sorted(all_rms)
    floor_n = max(1, len(all_rms_sorted) // 10)
    noise_floor = sum(all_rms_sorted[:floor_n]) / floor_n
    speech_gate = max(0.0030, 2.2 * noise_floor)

    active_samples = [s for s in all_samples if (s["rf"] >= speech_gate or s["rt"] >= speech_gate)]
    silence_samples = [s for s in all_samples if (s["rf"] < speech_gate and s["rt"] < speech_gate)]

    owner_active = [s for s in active_samples if s["owner"] == 1]
    other_active = [s for s in active_samples if s["owner"] == 0]

    print("\n" + "=" * 76)
    print("UNTETHERED SD SESSION SUMMARY:")
    print("=" * 76)
    print(f"  Duration                 : {dur_s:.1f} s ({dur_s/60:.2f} min)")
    print(f"  Total Telemetry Frames   : {total_frames} (at 20 Hz / 50ms)")
    print(f"  Estimated Noise Floor    : {noise_floor:.5f} (speech gate: {speech_gate:.5f})")
    print(f"  Active Speech Frames     : {len(active_samples)} ({len(active_samples)/max(1,total_frames)*100:.1f}%)")
    print(f"  Quiet / Silence Frames   : {len(silence_samples)} ({len(silence_samples)/max(1,total_frames)*100:.1f}%)")

    print("\n" + "-" * 76)
    print("CLASSIFICATION BREAKDOWN (Active Speech Only):")
    print("-" * 76)
    n_act = max(1, len(active_samples))
    print(f"  Owner Tagged (Green LED) : {len(owner_active):<5} ({len(owner_active)/n_act*100:5.1f}% of active speech)")
    print(f"  Other / World (Blue LED) : {len(other_active):<5} ({len(other_active)/n_act*100:5.1f}% of active speech)")

    if owner_active:
        mean_lag_o = sum(s["lag_us"] for s in owner_active) / len(owner_active)
        mean_elev_o = sum(s["elev"] for s in owner_active) / len(owner_active)
        mean_conf_o = sum(s["conf"] for s in owner_active) / len(owner_active)
        mean_db_o = sum(s["diff_db"] for s in owner_active) / len(owner_active)
        print(f"\n  Owner Speech Metrics     : Avg Lag = {mean_lag_o:+6.1f} us | Avg Elev = {mean_elev_o:+5.1f} deg | Avg Conf = {mean_conf_o:.2f} | Avg Delta-dB = {mean_db_o:+5.1f} dB")
    if other_active:
        mean_lag_x = sum(s["lag_us"] for s in other_active) / len(other_active)
        mean_elev_x = sum(s["elev"] for s in other_active) / len(other_active)
        mean_conf_x = sum(s["conf"] for s in other_active) / len(other_active)
        mean_db_x = sum(s["diff_db"] for s in other_active) / len(other_active)
        print(f"  Other Speech Metrics     : Avg Lag = {mean_lag_x:+6.1f} us | Avg Elev = {mean_elev_x:+5.1f} deg | Avg Conf = {mean_conf_x:.2f} | Avg Delta-dB = {mean_db_x:+5.1f} dB")

    if owner_active and other_active:
        timing_gap = (sum(s["lag_us"] for s in owner_active) / len(owner_active)) - (sum(s["lag_us"] for s in other_active) / len(other_active))
        print(f"\n  --> Measured TDoA Timing Separation Gap: {timing_gap:+6.1f} us")

    # Lag Percentiles (10th, 25th, 50th, 75th, 90th)
    print("\n" + "-" * 76)
    print("LAG PERCENTILES (Active Speech Only):")
    print("-" * 76)
    all_lags = np.array([s["lag_us"] for s in active_samples])
    if len(all_lags) > 0:
        ap10, ap25, ap50, ap75, ap90 = np.percentile(all_lags, [10, 25, 50, 75, 90])
        print(f"  All Active Speech ({len(all_lags):<4} frames) : Mean={np.mean(all_lags):+5.1f} us | P10={ap10:+5.1f} | P25={ap25:+5.1f} | P50={ap50:+5.1f} | P75={ap75:+5.1f} | P90={ap90:+5.1f} us")
    if owner_active:
        o_lags = np.array([s["lag_us"] for s in owner_active])
        op10, op25, op50, op75, op90 = np.percentile(o_lags, [10, 25, 50, 75, 90])
        print(f"  Owner Tagged     ({len(o_lags):<4} frames) : Mean={np.mean(o_lags):+5.1f} us | P10={op10:+5.1f} | P25={op25:+5.1f} | P50={op50:+5.1f} | P75={op75:+5.1f} | P90={op90:+5.1f} us")
    if other_active:
        x_lags = np.array([s["lag_us"] for s in other_active])
        xp10, xp25, xp50, xp75, xp90 = np.percentile(x_lags, [10, 25, 50, 75, 90])
        print(f"  Other / World    ({len(x_lags):<4} frames) : Mean={np.mean(x_lags):+5.1f} us | P10={xp10:+5.1f} | P25={xp25:+5.1f} | P50={xp50:+5.1f} | P75={xp75:+5.1f} | P90={xp90:+5.1f} us")

    # Chronological Timeline Breakdown (5.0s Blocks)
    print("\n" + "-" * 76)
    print("CHRONOLOGICAL TIMELINE BREAKDOWN (5.0s Blocks):")
    print("-" * 76)
    print(f"{'Interval':<12} {'Active':<8} {'Front RMS':<11} {'Top RMS':<11} {'Delta-dB':<10} {'Mean Lag':<10} {'P50 Lag':<10} {'Owner %':<9} {'Verdict'}")
    block_s = 5.0
    for t0 in np.arange(0.0, dur_s, block_s):
        t1 = min(dur_s, t0 + block_s)
        blk = [s for s in active_samples if t0 <= (s['t_ms'] / 1000.0) < t1]
        if not blk:
            print(f"{t0:4.1f}-{t1:4.1f}s   0 fr     (Silence / Noise Floor)")
            continue
        rf = np.mean([s['rf'] for s in blk])
        rt = np.mean([s['rt'] for s in blk])
        db = np.mean([s['diff_db'] for s in blk])
        b_lags = np.array([s['lag_us'] for s in blk])
        o_cnt = sum(1 for s in blk if s['owner'] == 1)
        pct = o_cnt / len(blk) * 100.0
        v = "GREEN (OWNER)" if pct >= 50.0 else "BLUE (OTHER)"
        print(f"{t0:4.1f}-{t1:4.1f}s   {len(blk):<4} fr   {rf:0.5f}     {rt:0.5f}     {db:+5.1f} dB   {np.mean(b_lags):+5.1f} us   {np.median(b_lags):+5.1f} us   {pct:5.1f}%    {v}")

    print("\n" + "-" * 76)
    print("AUDIO VERIFICATION PAIRING:")
    print("-" * 76)
    if has_wav:
        print(f"  [FOUND] Synchronized Stereo Audio: {wav_path.name} ({wav_size_mb:.2f} MB)")
        print("  Playback scheme for listening verification:")
        print("    - LEFT Channel  : Front Mic (picks up world / partner sound)")
        print("    - RIGHT Channel : Top Mic (picks up owner mouth proximity)")
        print("  Listen with stereo headphones: owner speech will feel centered or bias right,")
        print("  partner speech will bias left, confirming physical tagging accuracy by ear!")
    else:
        print(f"  [NOTICE] No matching WAV found alongside CSV (expected {wav_path.name}).")

    if has_json:
        print(f"  [FOUND] Sidecar Metadata: {json_path.name}")

    print("=" * 76 + "\n")

    if has_wav:
        analyze_wav_offline(wav_path, owner_lag_thresh_us=42.0)

    return True


def score_run(path):
    print("=" * 76)
    print(f"DUAL-MIC 48 kHz TDoA SPATIAL ANALYSIS: {Path(path).name}")
    print("=" * 76)

    segments = parse_csv(path)
    if not segments:
        print("ERROR: No valid data found in CSV file.")
        return False

    all_samples = [s for _, samples in segments for s in samples]
    if not all_samples:
        print("ERROR: File contains no data rows.")
        return False

    has_tdoa = any(s.get("format") in ("8col", "9col") for s in all_samples)
    fmt_desc = "8-column SD TDoA (Owner binary)" if any(s.get("format") == "8col" for s in all_samples) else \
               ("9-column Live TDoA (Spatial Azimuth)" if has_tdoa else "4-column Amplitude Only")
    print(f"Detected Format: {fmt_desc}")

    # Check if there are benchmark markers
    marked_labels = {lbl for lbl, _ in segments if lbl != "unmarked"}
    if not marked_labels or marked_labels == {"unmarked"}:
        # Untethered SD recording without live prompt markers
        return score_unmarked_session(path, all_samples)

    # Aggregate by canonical label
    grouped = defaultdict(list)
    for label, samples in segments:
        canonical = label
        if label.startswith("silence"):
            canonical = "silence"
        grouped[canonical].extend(samples)

    # 1. Determine noise floor from silence
    silence_samples = grouped.get("silence", [])
    if silence_samples:
        floor_front = math.sqrt(sum(s["rf"] ** 2 for s in silence_samples) / len(silence_samples))
        floor_top = math.sqrt(sum(s["rt"] ** 2 for s in silence_samples) / len(silence_samples))
    else:
        floor_front = 0.001
        floor_top = 0.001

    speech_gate = max(0.0035, 2.2 * max(floor_front, floor_top))
    print(f"Noise floor: Front={floor_front:0.5f}, Top={floor_top:0.5f} | Speech gate: {speech_gate:0.5f}\n")

    stats = {}
    if has_tdoa:
        print(f"{'Segment':<10} {'Total':<6} {'Active':<8} {'Front RMS':<11} {'Top RMS':<11} {'Diff (dB)':<10} {'Lag (\u03bcs)':<10} {'Elev (\u00b0)':<10} {'Owner %'}")
        print("-" * 88)
    else:
        print(f"{'Segment':<12} {'Total':<6} {'Active':<8} {'Front RMS':<12} {'Top RMS':<12} {'Diff (dB)':<10} {'Owner Tag %'}")
        print("-" * 72)

    for label in ["silence", "owner", "partner", "walk"]:
        samples = grouped.get(label, [])
        if not samples:
            continue
        total_n = len(samples)
        # Active speech: either mic above speech gate
        active = [s for s in samples if (s["rf"] >= speech_gate or s["rt"] >= speech_gate)]
        eval_set = active if (label in ["owner", "partner"] and len(active) >= 5) else samples

        mean_f = sum(s["rf"] for s in eval_set) / len(eval_set)
        mean_t = sum(s["rt"] for s in eval_set) / len(eval_set)
        mean_diff = sum(s["diff_db"] for s in eval_set) / len(eval_set)
        mean_lag = sum(s["lag_us"] for s in eval_set) / len(eval_set)
        mean_elev = sum(s["elev"] for s in eval_set) / len(eval_set)

        # Classification as Owner:
        # PURE TDoA / firmware tag:
        if has_tdoa:
            owner_tagged = sum(1 for s in eval_set if s.get("owner", 0) == 1)
        else:
            owner_tagged = sum(1 for s in eval_set if s["diff_db"] >= 3.0 and s["rt"] >= speech_gate)
        tag_pct = (owner_tagged / len(eval_set)) * 100.0 if eval_set else 0.0

        stats[label] = {
            "total": total_n,
            "active": len(eval_set),
            "mean_f": mean_f,
            "mean_t": mean_t,
            "diff_db": mean_diff,
            "lag_us": mean_lag,
            "elev": mean_elev,
            "tag_pct": tag_pct,
        }

        act_str = f"{len(eval_set)} ({len(eval_set)/total_n*100:.0f}%)" if label in ["owner", "partner"] else f"{total_n}"
        if has_tdoa:
            print(f"{label:<10} {total_n:<6} {act_str:<8} {mean_f:0.5f}     {mean_t:0.5f}     {mean_diff:+6.2f} dB  {mean_lag:+6.1f} us  {mean_elev:+5.1f}\u00b0     {tag_pct:5.1f}%")
        else:
            print(f"{label:<12} {total_n:<6} {act_str:<8} {mean_f:0.5f}      {mean_t:0.5f}      {mean_diff:+6.2f} dB   {tag_pct:5.1f}%")

    print("-" * (88 if has_tdoa else 72))

    # 2. Separation Gap calculation
    if "owner" in stats and "partner" in stats:
        owner_diff = stats["owner"]["diff_db"]
        partner_diff = stats["partner"]["diff_db"]
        gap_db = owner_diff - partner_diff

        owner_lag = stats["owner"]["lag_us"]
        partner_lag = stats["partner"]["lag_us"]
        gap_lag = owner_lag - partner_lag

        owner_recall = stats["owner"]["tag_pct"]
        partner_fp = stats["partner"]["tag_pct"]
        walk_fp = stats.get("walk", {}).get("tag_pct", 0.0)

        print("\n" + "=" * 68)
        print("KEY PERFORMANCE INDICATORS (TDoA Time-Delay Primary):")
        if has_tdoa:
            print(f"  Owner TDoA Arrival Lag           : {owner_lag:+6.1f} \u03bcs  (Top mic leads by +42 to +81 \u03bcs)")
            print(f"  Partner TDoA Arrival Lag         : {partner_lag:+6.1f} \u03bcs  (Near 0 or negative)")
            print(f"  --> TDoA TIMING SEPARATION GAP   : {gap_lag:+6.1f} \u03bcs  (Target: >= 30.0 \u03bcs)")
        print(f"  Owner Loudness Differential (\u0394dB) : {owner_diff:+6.2f} dB  (Telemetry only, not used for tagging)")
        print(f"  Partner Loudness Differential    : {partner_diff:+6.2f} dB  (Telemetry only, not used for tagging)")
        print(f"  Owner Classification Recall      : {owner_recall:5.1f}%  (Target: >= 75%)")
        print(f"  Partner False Positive Rate      : {partner_fp:5.1f}%  (Target: <= 15%)")
        if "walk" in stats:
            print(f"  Walk / Handling False Positives  : {walk_fp:5.1f}%  (Target: <= 15%)")

        print("=" * 68)
        print("VERDICT:")
        if has_tdoa:
            pass_cond = (gap_lag >= 30.0 and owner_recall >= 75.0 and partner_fp <= 15.0)
            marginal_cond = (gap_lag >= 15.0 and owner_recall >= 60.0)
        else:
            pass_cond = (gap_db >= 6.0 and owner_recall >= 75.0 and partner_fp <= 15.0)
            marginal_cond = (gap_db >= 3.0)

        if pass_cond:
            print(">> [PASS] 48 kHz TDoA SPATIAL ATTRIBUTION SUCCEEDS! <<")
            print("  Physical acoustic arrival timing cleanly separates Owner from Other.")
            print("  Firmware deterministically tags Owner without relying on loudness.")
        elif marginal_cond:
            print(">> [MARGINAL PASS] DIRECTIONAL SIGNAL PRESENT <<")
            print("  TDoA delay separates but needs tighter physical alignment or threshold tuning.")
        else:
            print(">> [FAIL] INSUFFICIENT SEPARATION <<")
            print("  Verify baseline distance (d=27.9mm), acoustic port openings, and L/R pin wiring.")
        print("=" * 68 + "\n")
        return pass_cond
    else:
        print("\nNote: Need both 'owner' and 'partner' segments to compute benchmark separation gap.")
        return False


def main():
    parser = argparse.ArgumentParser(description="Score dual-mic differential capture files.")
    parser.add_argument("file", nargs="?", help="Path to capture CSV file (or SD card REC_XXXX.csv / REC_XXXX.wav)")
    parser.add_argument("--latest", action="store_true", help="Score the newest capture CSV")
    parser.add_argument("--from-wav", help="Path to 48kHz stereo WAV to run offline TDoA vs GCC-PHAT")
    args = parser.parse_args()

    if args.from_wav:
        analyze_wav_offline(args.from_wav)
        return 0

    target = args.file
    if target and target.lower().endswith(".wav"):
        analyze_wav_offline(target)
        return 0

    if args.latest or not target:
        candidates = []
        candidates.extend(glob.glob("captures/*dual_mic*.csv"))
        candidates.extend(glob.glob("captures/REC_*.csv"))
        candidates.extend(glob.glob("tools/captures/*dual_mic*.csv"))
        candidates.extend(glob.glob("tools/captures/REC_*.csv"))
        candidates.extend(glob.glob("REC_*.csv"))
        if not candidates:
            print("No dual_mic capture files found. Specify path directly.")
            return 1
        candidates.sort(key=os.path.getmtime)
        target = candidates[-1]

    score_run(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
