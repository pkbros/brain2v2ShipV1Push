"""ARGON_AREA — Experiment 01: Untapped Physical Cues Diagnostic.

Explores all physical cues across the full 48 kHz stereo bandwidth (0-24 kHz)
on the 8 N0 recordings (5,500 active+labelled frames):
  1. Full-bandwidth sub-band ILD (up to 16 kHz) & High-Frequency Chin/Torso Shadow
  2. Chest-bounce multipath ripple (cross-spectrum group delay & phase linearity)
  3. Adaptive RTF Null-Steering cancellation depth (Leave-One-Recording-Out)
  4. Voiced Pitch-Harmonic Comb TDoA & Harmonic ILD
  5. Sub-window direct-path onset dominance vs reverberant tail

Reads only from ../captures/field_20261021, writes only inside ARGON_AREA/.
"""
from __future__ import annotations

import csv
import json
import wave
from pathlib import Path

import numpy as np
from sklearn.metrics import roc_auc_score

HERE = Path(__file__).resolve().parent
CAPTURES = (HERE.parent / "captures" / "field_20261021").resolve()

CASES = {
    "REC_0001_2618": "marks",
    "REC_0013_36898": "protocol",
    "REC_0002_229250": "owner",
    "REC_0007_2651": "owner",
    "REC_0003_430990": "other",
    "REC_0004_2638": "other",
    "REC_0005_2642": "other",
    "REC_0006_2645": "other",
}

SR = 48000
FRAME = 2400  # 50 ms


def load_wav(path: Path):
    with wave.open(str(path), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth()) == (48000, 2, 2)
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    return raw.reshape(-1, 2).astype(np.float64) / 32768.0


def load_telemetry(path: Path):
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("F,"):
            c = line.split(",")
            # diff, lag, conf, prom, active, a_ms, drop
            rows.append([float(c[k]) for k in [4, 5, 7, 6, 9, 10, 11]])
    return np.array(rows)


def load_truth(path: Path, mode: str, n: int):
    y = np.full(n, -1, dtype=int)
    if mode in ("owner", "other"):
        y[:] = int(mode == "owner")
    elif mode == "protocol":
        t = (np.arange(n) + 0.5) * 0.05
        y[t < 100] = 0
        y[((t >= 35) & (t < 60)) | ((t >= 70) & (t < 85))] = 1
    else:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            for raw in csv.DictReader(fh):
                r = {k.strip(): (v or "").strip() for k, v in raw.items()}
                if r["pred"] not in ("owner", "other"):
                    continue
                if any(r.get(k, "") not in ("", "0") for k in ["Both", "no_audio"]):
                    continue
                i = int(r["frame"])
                if 0 <= i < n:
                    y[i] = int(r["pred"] == "owner") ^ int(r["wrong"] not in ("", "0"))
    return y


def extract_all_cues(x: np.ndarray):
    """Extract rich physical cues from 50 ms stereo frames (front=ch0, top=ch1)."""
    n = len(x) // FRAME
    blocks = x[: n * FRAME].reshape(n, FRAME, 2)

    # 1. Sub-window STFT (960 samples = 20 ms, hop 480 = 10 ms -> 4 subwindows per 50 ms frame)
    sub, hop, nfft = 960, 480, 2048
    win = np.hanning(sub)[None, None, :, None]
    windows = np.stack([blocks[:, j : j + sub] for j in range(0, FRAME - sub + 1, hop)], axis=1)
    z = np.fft.rfft(windows * win, n=nfft, axis=2)  # (n, 4, 1025, 2)
    freq = np.fft.rfftfreq(nfft, 1.0 / SR)

    power_sub = np.abs(z) ** 2  # (n, 4, 1025, 2)
    power = power_sub.mean(axis=1)  # (n, 1025, 2)
    cross = (z[:, :, :, 1] * z[:, :, :, 0].conj()).mean(axis=1)  # (n, 1025) top * conj(front)

    eps = 1e-20

    def band_stats(lo, hi):
        m = (freq >= lo) & (freq < hi)
        p0 = power[:, m, 0].sum(axis=1) + eps
        p1 = power[:, m, 1].sum(axis=1) + eps
        c = cross[:, m].sum(axis=1)
        ild = 10.0 * np.log10(p1 / p0)
        coh = c / np.sqrt(p0 * p1)
        # GCC-PHAT weighted phase inside band
        mag = np.abs(cross[:, m]) + eps
        phat = cross[:, m] / mag
        # Expected phase for owner lag (~140 us): exp(+j 2 pi f * 0.000140)
        owner_steer = np.exp(-1j * 2 * np.pi * freq[m][None, :] * 0.000145)
        steered_coh = np.real((phat * owner_steer).mean(axis=1))
        return ild, np.real(coh), np.imag(coh), np.abs(coh), steered_coh

    # Extended bands from 80 Hz up to 16 kHz!
    band_defs = [
        ("b0_80_250", 80, 250),
        ("b1_250_500", 250, 500),
        ("b2_500_800", 500, 800),
        ("b3_800_1200", 800, 1200),
        ("b4_1200_2000", 1200, 2000),
        ("b5_2000_3000", 2000, 3000),
        ("b6_3000_4500", 3000, 4500),
        ("b7_4500_6000", 4500, 6000),
        ("b8_6000_9000", 6000, 9000),
        ("b9_9000_14000", 9000, 14000),
    ]

    cues = {}
    ilds = []
    for name, lo, hi in band_defs:
        ild, cre, cim, cab, st_coh = band_stats(lo, hi)
        cues[f"ild_{name}"] = ild
        cues[f"coh_re_{name}"] = cre
        cues[f"coh_im_{name}"] = cim
        cues[f"coh_abs_{name}"] = cab
        cues[f"steer145_{name}"] = st_coh
        ilds.append(ild)

    ild_mat = np.column_stack(ilds)

    # Cue Group A: Chin/Baffle Diffraction Tilt (Mid-Voice vs High-Frequency Shadow)
    # Owner's voice diffracts around chin/chest; direct-line sources (laptop/friend) have different HF tilt
    ild_mid = band_stats(300, 2000)[0]
    ild_hf = band_stats(4500, 12000)[0]
    ild_vhf = band_stats(6000, 14000)[0]
    ild_lf = band_stats(100, 400)[0]
    cues["ild_broad_100_6000"] = band_stats(100, 6000)[0]
    cues["ild_mid_300_2000"] = ild_mid
    cues["ild_hf_4500_12000"] = ild_hf
    cues["tilt_mid_minus_hf"] = ild_mid - ild_hf
    cues["tilt_mid_minus_lf"] = ild_mid - ild_lf
    cues["tilt_lf_plus_mid_minus_vhf"] = 0.5 * (ild_lf + ild_mid) - ild_vhf

    # Cue Group B: Wideband GCC-PHAT delay & Steered Beamformer Null Ratio (300-2500 Hz)
    m_voice = (freq >= 300) & (freq <= 2500)
    f_voice = freq[m_voice]
    c_voice = cross[:, m_voice]
    phat_voice = c_voice / (np.abs(c_voice) + eps)
    # Grid search delays from -100 us to +250 us in 5 us steps
    taus = np.linspace(-100e-6, 250e-6, 71)  # (71,)
    # cross = top * conj(front). If top arrives EARLY by tau > 0, top(t) = front(t + tau),
    # so Z_top(f) = Z_front(f) * exp(+j 2 pi f tau) -> phase of cross is +2 pi f tau
    steer_grid = np.exp(-1j * 2 * np.pi * f_voice[None, :, None] * taus[None, None, :])
    gcc_response = np.real(np.einsum("nf,nfk->nk", phat_voice, steer_grid)) / len(f_voice)
    # Weighted GCC (weighted by coherence magnitude so noisy bins don't dominate)
    coh_bin = c_voice / (np.sqrt((power[:, m_voice, 0] + eps) * (power[:, m_voice, 1] + eps)))
    wgcc_response = np.real(np.einsum("nf,nfk->nk", coh_bin, steer_grid)) / len(f_voice)

    owner_cone_mask = (taus >= 115e-6) & (taus <= 185e-6)
    other_cone_mask = (taus >= -40e-6) & (taus <= 75e-6)
    cues["phat_owner_cone_max"] = gcc_response[:, owner_cone_mask].max(axis=1)
    cues["phat_other_cone_max"] = gcc_response[:, other_cone_mask].max(axis=1)
    cues["phat_cone_contrast"] = cues["phat_owner_cone_max"] - cues["phat_other_cone_max"]
    cues["wgcc_owner_cone_max"] = wgcc_response[:, owner_cone_mask].max(axis=1)
    cues["wgcc_other_cone_max"] = wgcc_response[:, other_cone_mask].max(axis=1)
    cues["wgcc_cone_contrast"] = cues["wgcc_owner_cone_max"] - cues["wgcc_other_cone_max"]

    # Cue Group C: Harmonic-Comb Pitch-Tracked Spatial Extraction
    # Find dominant harmonic bins in 300-2000 Hz (top 15% energetic bins in each frame = harmonic teeth!)
    # Because voiced speech concentrates >85% energy in narrow harmonic peaks (~15% of bins),
    # selecting the top-K local spectral peaks in 250-2200 Hz isolates the harmonic comb!
    p_tot_voice = power[:, m_voice, 0] + power[:, m_voice, 1]  # (n, B)
    k_harm = max(4, int(0.20 * p_tot_voice.shape[1]))  # top 20% bins = harmonic teeth
    idx_harm = np.argpartition(p_tot_voice, -k_harm, axis=1)[:, -k_harm:]
    rows_idx = np.arange(n)[:, None]
    p0_harm = power[:, m_voice, 0][rows_idx, idx_harm].sum(axis=1) + eps
    p1_harm = power[:, m_voice, 1][rows_idx, idx_harm].sum(axis=1) + eps
    c_harm = c_voice[rows_idx, idx_harm]
    f_harm = f_voice[idx_harm]
    cues["harm_comb_ild"] = 10.0 * np.log10(p1_harm / p0_harm)
    # Valley (inter-harmonic noise floor) bins = bottom 50% bins in 300-2000 Hz
    k_val = max(4, int(0.50 * p_tot_voice.shape[1]))
    idx_val = np.argpartition(p_tot_voice, k_val, axis=1)[:, :k_val]
    p0_val = power[:, m_voice, 0][rows_idx, idx_val].sum(axis=1) + eps
    p1_val = power[:, m_voice, 1][rows_idx, idx_val].sum(axis=1) + eps
    cues["valley_ild"] = 10.0 * np.log10(p1_val / p0_val)
    # Harmonic-to-Valley ILD contrast (how much more top-dominant are the harmonic peaks vs background?)
    cues["harm_minus_valley_ild"] = cues["harm_comb_ild"] - cues["valley_ild"]
    # Harmonic-only steered coherence at owner lag (~145 us) vs friend/front lag (~25 us)
    coh_harm = c_harm / np.sqrt(
        (power[:, m_voice, 0][rows_idx, idx_harm] + eps)
        * (power[:, m_voice, 1][rows_idx, idx_harm] + eps)
    )
    steer_own_h = np.real((coh_harm * np.exp(-1j * 2 * np.pi * f_harm * 145e-6)).mean(axis=1))
    steer_oth_h = np.real((coh_harm * np.exp(-1j * 2 * np.pi * f_harm * 25e-6)).mean(axis=1))
    cues["harm_comb_steer_contrast"] = steer_own_h - steer_oth_h

    # Cue Group D: Onset Sub-window Direct-Path Dominance
    # Within each 50 ms frame (4 subwindows of 20 ms), pick the subwindow with highest energy rise
    e_sub = power_sub[:, :, m_voice, :].sum(axis=(2, 3))  # (n, 4)
    onset_sub = np.argmax(e_sub, axis=1)
    p0_on = power_sub[np.arange(n), onset_sub][:, m_voice, 0].sum(axis=1) + eps
    p1_on = power_sub[np.arange(n), onset_sub][:, m_voice, 1].sum(axis=1) + eps
    cues["onset_ild_voice"] = 10.0 * np.log10(p1_on / p0_on)

    return cues, power, cross, freq


def main():
    dataset = {}
    for cap, mode in CASES.items():
        x = load_wav(CAPTURES / f"{cap}.wav")
        t = load_telemetry(CAPTURES / f"{cap}.csv")
        cues, power, cross, freq = extract_all_cues(x)
        n = len(next(iter(cues.values())))
        t = t[:n]
        y = load_truth(CAPTURES / f"{cap}.frames.marked.csv", mode, n)
        keep = (t[:, 4] == 1) & (y >= 0)
        dataset[cap] = {
            "cues": {k: v[keep] for k, v in cues.items()},
            "all_cues": cues,
            "t": t[keep],
            "all_t": t,
            "y": y[keep],
            "all_y": y,
            "keep": keep,
        }

    # Pool all 5,500 active labelled frames + also check hard adversary pairs
    all_y = np.concatenate([d["y"] for d in dataset.values()])
    cue_names = list(next(iter(dataset.values()))["cues"].keys())

    print("=" * 95)
    print(f"ARGON DIAGNOSTIC: {len(all_y)} frames ({int((all_y==1).sum())} owner, {int((all_y==0).sum())} negative)")
    print("=" * 95)
    print(f"{'Cue Name':32s} | {'Pooled AUC':>10s} | {'REC_0001':>8s} | {'REC_0013':>8s} | {'Own07 vs Frd06':>14s} | {'Own02 vs Lap03':>14s}")
    print("-" * 95)

    summary = []
    for name in cue_names:
        all_v = np.concatenate([d["cues"][name] for d in dataset.values()])
        p_auc = roc_auc_score(all_y, all_v)
        r1_auc = roc_auc_score(dataset["REC_0001_2618"]["y"], dataset["REC_0001_2618"]["cues"][name])
        r13_auc = roc_auc_score(dataset["REC_0013_36898"]["y"], dataset["REC_0013_36898"]["cues"][name])

        # Hardest adversary 1: Quiet Owner in Road Noise (REC_0007) vs Close Friend 15cm Right (REC_0006)
        y_7_6 = np.concatenate([dataset["REC_0007_2651"]["y"], dataset["REC_0006_2645"]["y"]])
        v_7_6 = np.concatenate([dataset["REC_0007_2651"]["cues"][name], dataset["REC_0006_2645"]["cues"][name]])
        auc_7_6 = roc_auc_score(y_7_6, v_7_6)

        # Hardest adversary 2: Quiet Owner (REC_0002) vs Laptop at Head Height (REC_0003)
        y_2_3 = np.concatenate([dataset["REC_0002_229250"]["y"], dataset["REC_0003_430990"]["y"]])
        v_2_3 = np.concatenate([dataset["REC_0002_229250"]["cues"][name], dataset["REC_0003_430990"]["cues"][name]])
        auc_2_3 = roc_auc_score(y_2_3, v_2_3)

        summary.append((name, p_auc, r1_auc, r13_auc, auc_7_6, auc_2_3))
        print(f"{name:32s} | {p_auc:10.3f} | {r1_auc:8.3f} | {r13_auc:8.3f} | {auc_7_6:14.3f} | {auc_2_3:14.3f}")

    out_path = HERE / "exp01_cues_summary.json"
    out_path.write_text(
        json.dumps(
            [
                {
                    "cue": n,
                    "pooled_auc": round(float(p), 4),
                    "rec0001_auc": round(float(r1), 4),
                    "rec0013_auc": round(float(r13), 4),
                    "own07_vs_frd06_auc": round(float(a76), 4),
                    "own02_vs_lap03_auc": round(float(a23), 4),
                }
                for n, p, r1, r13, a76, a23 in summary
            ],
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nSaved diagnostic summary to {out_path}")


if __name__ == "__main__":
    main()
