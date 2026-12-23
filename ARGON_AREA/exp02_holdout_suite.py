"""ARGON_AREA — Experiment 02: Physics & Architecture Suite on 8 N0 Holdouts + Boundaries.

Tests 7 novel physical/temporal architectures against the exact `presence01` baselines
(`broad_causal`, `template_mean_causal`) under the identical Leave-One-Recording-Out
outer holdout + inner Leave-One-Recording-Out threshold calibration (<=5% empirical FPR).

Novel Architectures Tested:
  1. `argon_rtf_null`: Frequency-dependent Relative Transfer Function (RTF) null-steering
     residual ratio across 10 bands (80-14,000 Hz). Measures how deeply the learned
     owner inter-channel transfer function cancels Top -> Front energy vs reverse.
  2. `argon_10band_template`: Extended 10-band (80-14,000 Hz) nonlinear spatial likelihood
     template incorporating the high-frequency (6-14 kHz) chin/baffle diffraction shadow
     and harmonic-comb ILD/phase features.
  3. `argon_joint_cov`: Full cross-band covariance Gaussian template (captures the
     chest-bounce comb-filter correlation between 500-800 Hz peak and 800-1200 Hz notch!).
  4. `argon_edge_reset_causal`: Replaces naive 500 ms moving average with a Change-Point-Gated
     Causal Filter: tracks causal evidence over syllable scale (600 ms) but resets/decays
     instantly when the spatial Mahalanobis distance or instantaneous LLR drops sharply,
     solving the speaker-boundary smearing bug!
  5. `argon_buffered_lookahead`: Tests a tiny 150 ms (3-frame) buffered lookahead +
     change-point bilateral filter (feasible on ESP32 5.3s ring buffer and phone/server)
     to see if symmetric syllable context eliminates boundary false-owners completely.
  6. `argon_hybrid_voiceprint`: Server/Phone fusion combining the spatial physics matcher
     with local Resemblyzer voiceprint cosine similarity (`corpus/gallery.npz`) on a
     sliding 1.5 s window — testing whether voice identity rescues the close-friend
     right-side blind spot (`REC_0006`) and quiet-owner (`REC_0002`).

Reads only from ../captures/field_20261021 and ../corpus/gallery.npz.
Writes only inside ARGON_AREA/.
"""
from __future__ import annotations

import csv
import json
import wave
from pathlib import Path

import numpy as np
from scipy.signal import resample_poly
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent
CAPTURES = (HERE.parent / "captures" / "field_20261021").resolve()
GALLERY_PATH = (HERE.parent / "corpus" / "gallery.npz").resolve()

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
TARGET_FPR = 0.05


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
                    y[i] = int(r["pred"] == "owner") ^ int(r["wrong"] not in ("', '0") and r["wrong"] not in ("", "0"))
    return y


def extract_features(x: np.ndarray, t: np.ndarray):
    """Compute baseline features + Argon physics features per 50 ms frame."""
    n = len(x) // FRAME
    blocks = x[: n * FRAME].reshape(n, FRAME, 2)
    sub, hop, nfft = 960, 480, 2048
    win = np.hanning(sub)[None, None, :, None]
    windows = np.stack([blocks[:, j : j + sub] for j in range(0, FRAME - sub + 1, hop)], axis=1)
    z = np.fft.rfft(windows * win, n=nfft, axis=2)
    power = (np.abs(z) ** 2).mean(axis=1)  # (n, 1025, 2)
    cross = (z[:, :, :, 1] * z[:, :, :, 0].conj()).mean(axis=1)  # (n, 1025)
    freq = np.fft.rfftfreq(nfft, 1.0 / SR)
    eps = 1e-20

    def band(lo, hi):
        m = (freq >= lo) & (freq < hi)
        p = power[:, m].sum(axis=1)
        c = cross[:, m].sum(axis=1)
        ratio = 10.0 * np.log10((p[:, 1] + eps) / (p[:, 0] + eps))
        coh = c / np.sqrt((p[:, 0] + eps) * (p[:, 1] + eps))
        return np.clip(ratio, -40, 40), coh, p[:, 0] + eps, p[:, 1] + eps, c

    # 1. Exact presence01 baselines (8 bands up to 6 kHz)
    broad = np.column_stack(
        [band(lo, hi)[0] for lo, hi in [(100, 6000), (100, 300), (300, 2000), (2000, 6000)]]
    )
    edges8 = [100, 250, 500, 800, 1200, 2000, 3000, 4500, 6000]
    fine8 = [band(lo, hi) for lo, hi in zip(edges8[:-1], edges8[1:])]
    ild8 = np.column_stack([r for r, _, _, _, _ in fine8])
    phase8 = np.column_stack([v for _, c, _, _, _ in fine8 for v in (c.real, c.imag)])
    complex8 = np.column_stack([ild8, phase8])

    # 2. Extended 10 bands (80 Hz to 14 kHz) including high-frequency chin/baffle diffraction shadow
    edges10 = [80, 250, 500, 800, 1200, 2000, 3000, 4500, 6000, 9000, 14000]
    fine10 = [band(lo, hi) for lo, hi in zip(edges10[:-1], edges10[1:])]
    ild10 = np.column_stack([r for r, _, _, _, _ in fine10])
    phase10 = np.column_stack([v for _, c, _, _, _ in fine10 for v in (c.real, c.imag)])
    p0_10 = np.column_stack([p0 for _, _, p0, _, _ in fine10])
    p1_10 = np.column_stack([p1 for _, _, _, p1, _ in fine10])
    c_10 = np.column_stack([c for _, _, _, _, c in fine10])

    # 3. Chest-bounce comb-filter contrast & High-Frequency Chin Shadow features
    # Notice from Exp01: b2 (500-800 Hz) has huge owner boost (AUC 0.892) while b3 (800-1200 Hz) is a chest-reflection Destructive Comb Notch,
    # and b4 (1200-2000 Hz) is the second Constructive Comb Peak!
    comb_peak_notch = 0.5 * (ild10[:, 2] + ild10[:, 4]) - ild10[:, 3]
    chin_shadow_tilt = 0.5 * (ild10[:, 0] + ild10[:, 2]) - ild10[:, 9]  # (80-250 + 500-800)/2 minus (9-14 kHz)

    # 4. Harmonic-comb peak vs valley spatial features in voice band (250-2500 Hz)
    m_v = (freq >= 250) & (freq <= 2500)
    p_tot_v = power[:, m_v, 0] + power[:, m_v, 1]
    k_h = max(4, int(0.20 * p_tot_v.shape[1]))
    idx_h = np.argpartition(p_tot_v, -k_h, axis=1)[:, -k_h:]
    r_idx = np.arange(n)[:, None]
    p0_h = power[:, m_v, 0][r_idx, idx_h].sum(axis=1) + eps
    p1_h = power[:, m_v, 1][r_idx, idx_h].sum(axis=1) + eps
    c_h = cross[:, m_v][r_idx, idx_h].sum(axis=1)
    harm_ild = 10.0 * np.log10(p1_h / p0_h)
    harm_coh = c_h / np.sqrt(p0_h * p1_h)

    return {
        "broad": broad,
        "complex8": complex8,
        "ild10": ild10,
        "phase10": phase10,
        "p0_10": p0_10,
        "p1_10": p1_10,
        "c_10": c_10,
        "comb_peak_notch": comb_peak_notch,
        "chin_shadow_tilt": chin_shadow_tilt,
        "harm_ild": harm_ild,
        "harm_coh_re": np.real(harm_coh),
        "harm_coh_im": np.imag(harm_coh),
        "tele": t[:n, :4],  # diff, lag, conf, prom
        "active": t[:n, 4] == 1,
    }


def compute_voiceprint_stream(x: np.ndarray, enc, centroid: np.ndarray, active: np.ndarray):
    """Compute causal sliding-window Resemblyzer cosine similarity on active turns."""
    n = len(x) // FRAME
    top_16k = resample_poly(x[: n * FRAME, 1].astype(np.float32), 1, 3)
    frame_16k = 800  # 50 ms at 16 kHz
    win_frames = 30  # 1.5 s causal window
    stride = 10      # compute every 500 ms (10 frames) on active speech

    computed_idx = [0]
    computed_val = [0.55]
    for i in range(0, n, stride):
        if not active[max(0, i - 4) : i + 1].any():
            computed_idx.append(i)
            computed_val.append(0.55)
            continue
        start_f = max(0, i - win_frames + 1)
        seg = top_16k[start_f * frame_16k : (i + 1) * frame_16k]
        if len(seg) < 16 * frame_16k:
            pad = 16 * frame_16k - len(seg)
            seg = np.pad(seg, (pad, 0))
        rms = float(np.sqrt(np.mean(seg ** 2)))
        if rms < 0.002:
            sim = 0.55
        else:
            emb = enc.embed(seg)
            sim = float(emb @ centroid)
        computed_idx.append(i)
        computed_val.append(sim)
    if computed_idx[-1] != n - 1:
        computed_idx.append(n - 1)
        computed_val.append(computed_val[-1])
    return np.interp(np.arange(n), computed_idx, computed_val)


class SpatialTemplates8:
    """Exact baseline from presence01."""
    def __init__(self, shrink=0.2, clip=10.0):
        self.shrink = shrink
        self.clip = clip

    def _bands(self, x):
        return np.stack([x[:, :8], x[:, 8::2], x[:, 9::2]], axis=2)

    def fit(self, x, y, weight):
        bands = self._bands(x)
        self.scale = bands.std(axis=0)
        self.scale[self.scale < 1e-8] = 1.0
        self.center = bands.mean(axis=0)
        z = (bands - self.center) / self.scale
        self.templates = {}
        for label in (0, 1):
            mask = y == label
            w = weight[mask] / weight[mask].sum()
            mu = np.einsum("n,nbd->bd", w, z[mask])
            delta = z[mask] - mu
            cov = np.einsum("n,nbi,nbj->bij", w, delta, delta)
            cov = (1 - self.shrink) * cov + self.shrink * np.eye(3)[None]
            self.templates[label] = (mu, np.linalg.inv(cov), np.linalg.slogdet(cov)[1])
        return self

    def band_scores(self, x):
        z = (self._bands(x) - self.center) / self.scale
        density = {}
        for label, (mu, precision, logdet) in self.templates.items():
            delta = z - mu
            density[label] = -0.5 * (np.einsum("nbi,bij,nbj->nb", delta, precision, delta) + logdet)
        return np.clip(density[1] - density[0], -self.clip, self.clip)


class ArgonJointSpatialModel:
    """Physics-informed multi-cue spatial model:
    Combines:
      1. 10-band (80-14,000 Hz) per-band 3D Gaussian LLR (with reliability weighting per band!)
      2. Full cross-band ILD + Imaginary-Coherence Joint Covariance Gaussian LLR
         (captures the chest-reflection comb-filter ripple across adjacent bands
          and the high-frequency chin/torso diffraction shadow simultaneously!)
      3. RTF Adaptive Null-Steering Cancellation Depth per band: fits complex
         transfer function W_owner(b) = E[C_b] / E[P1_b] and W_other(b), measuring
         the dB null depth when cancelling Top->Front.
    """
    def __init__(self, shrink_band=0.20, shrink_joint=0.25, clip=10.0):
        self.shrink_band = shrink_band
        self.shrink_joint = shrink_joint
        self.clip = clip

    def _bands10(self, d):
        # 10 bands x (ILD, Re_coh, Im_coh) + 1 harmonic-comb band
        b10 = np.stack([d["ild10"], d["phase10"][:, 0::2], d["phase10"][:, 1::2]], axis=2)
        bh = np.stack([d["harm_ild"], d["harm_coh_re"], d["harm_coh_im"]], axis=1)[:, None, :]
        return np.concatenate([b10, bh], axis=1)  # (n, 11, 3)

    def _joint_vec(self, d):
        # Joint cross-frequency vector capturing chest-bounce comb ripple + chin shadow + telemetry coherence
        return np.column_stack([
            d["ild10"],                        # 10 bands ILD (80 - 14000 Hz)
            d["phase10"][:, 0::2],             # 10 bands Re(coh)
            d["phase10"][:, 1::2],             # 10 bands Im(coh)
            d["comb_peak_notch"],              # Chest reflection comb contrast
            d["chin_shadow_tilt"],             # Chin diffraction HF tilt
            d["harm_ild"],                     # Voiced harmonic comb ILD
            d["harm_coh_im"],                  # Voiced harmonic comb Im(coh)
        ])

    def fit(self, train_dicts, ys, weights):
        # 1. Per-band 11-band template + band discriminability weights
        bands = np.concatenate([self._bands10(d) for d in train_dicts], axis=0)
        y = np.concatenate(ys)
        weight = np.concatenate(weights)
        weight *= len(weight) / weight.sum()

        self.b_scale = bands.std(axis=0)
        self.b_scale[self.b_scale < 1e-8] = 1.0
        self.b_center = bands.mean(axis=0)
        zb = (bands - self.b_center) / self.b_scale
        self.b_templates = {}
        for label in (0, 1):
            mask = y == label
            w = weight[mask] / weight[mask].sum()
            mu = np.einsum("n,nbd->bd", w, zb[mask])
            delta = zb[mask] - mu
            cov = np.einsum("n,nbi,nbj->bij", w, delta, delta)
            cov = (1 - self.shrink_band) * cov + self.shrink_band * np.eye(3)[None]
            self.b_templates[label] = (mu, np.linalg.inv(cov), np.linalg.slogdet(cov)[1])

        # Compute training Fisher discriminability per band so noisy/uninformative bands get downweighted
        b_llr = self._raw_band_llr(zb)  # (N, 11)
        w0 = weight[y == 0] / weight[y == 0].sum()
        w1 = weight[y == 1] / weight[y == 1].sum()
        m0 = (b_llr[y == 0] * w0[:, None]).sum(axis=0)
        m1 = (b_llr[y == 1] * w1[:, None]).sum(axis=0)
        v0 = ((b_llr[y == 0] - m0) ** 2 * w0[:, None]).sum(axis=0)
        v1 = ((b_llr[y == 1] - m1) ** 2 * w1[:, None]).sum(axis=0)
        fisher = np.maximum(0.0, (m1 - m0)) / np.sqrt(0.5 * (v0 + v1) + 1e-6)
        self.band_weights = fisher / (fisher.sum() + 1e-8)

        # 2. Joint cross-band covariance template (captures inter-band comb notches & spectral tilt)
        jvec = np.concatenate([self._joint_vec(d) for d in train_dicts], axis=0)
        self.j_scale = jvec.std(axis=0)
        self.j_scale[self.j_scale < 1e-8] = 1.0
        self.j_center = jvec.mean(axis=0)
        zj = (jvec - self.j_center) / self.j_scale
        dim = zj.shape[1]
        self.j_templates = {}
        for label in (0, 1):
            mask = y == label
            w = weight[mask] / weight[mask].sum()
            mu = np.einsum("n,nd->d", w, zj[mask])
            delta = zj[mask] - mu
            cov = np.einsum("n,ni,nj->ij", w, delta, delta)
            cov = (1 - self.shrink_joint) * cov + self.shrink_joint * np.eye(dim)
            self.j_templates[label] = (mu, np.linalg.inv(cov), float(np.linalg.slogdet(cov)[1]))

        # 3. RTF Null-Steering filter per band (0..9):
        # Owner complex transfer function W_1(b) = E[C_b / P_tot] vs Other W_0(b)
        p0 = np.concatenate([d["p0_10"] for d in train_dicts], axis=0)
        p1 = np.concatenate([d["p1_10"] for d in train_dicts], axis=0)
        c10 = np.concatenate([d["c_10"] for d in train_dicts], axis=0)
        # Normalized complex gain from Top(1) to Front(0): H_{1->0} = conj(C) / P1
        h_top_to_front = np.conj(c10) / (p1 + 1e-20)
        # Filter outliers by clipping magnitude
        mag = np.abs(h_top_to_front)
        h_top_to_front = np.where(mag > 5.0, h_top_to_front * (5.0 / (mag + 1e-12)), h_top_to_front)
        self.rtf = {}
        for label in (0, 1):
            mask = y == label
            w = weight[mask] / weight[mask].sum()
            self.rtf[label] = np.sum(h_top_to_front[mask] * w[:, None], axis=0)
        return self

    def _raw_band_llr(self, zb):
        density = {}
        for label, (mu, precision, logdet) in self.b_templates.items():
            delta = zb - mu
            density[label] = -0.5 * (np.einsum("nbi,bij,nbj->nb", delta, precision, delta) + logdet)
        return np.clip(density[1] - density[0], -self.clip, self.clip)

    def score_all(self, d):
        zb = (self._bands10(d) - self.b_center) / self.b_scale
        b_llr = self._raw_band_llr(zb)
        s_band_weighted = b_llr @ self.band_weights
        s_band_mean = b_llr[:, :10].mean(axis=1)

        # Joint cross-band covariance LLR
        zj = (self._joint_vec(d) - self.j_center) / self.j_scale
        jdens = {}
        for label, (mu, precision, logdet) in self.j_templates.items():
            delta = zj - mu
            jdens[label] = -0.5 * (np.einsum("ni,ij,nj->n", delta, precision, delta) + logdet)
        s_joint = np.clip((jdens[1] - jdens[0]) / 6.0, -self.clip, self.clip)

        # RTF Null-Steering residual ratio:
        # If we cancel Front using Top * W_owner vs Top * W_other,
        # E_res(label) = P0 + |W|^2 P1 - 2 Re(W * C)
        p0, p1, c10 = d["p0_10"][:, :6], d["p1_10"][:, :6], d["c_10"][:, :6]
        res = {}
        for label in (0, 1):
            w = self.rtf[label][:6][None, :]
            e_res = p0 + (np.abs(w) ** 2) * p1 - 2.0 * np.real(w * c10)
            e_res = np.maximum(e_res, 0.02 * (p0 + p1))
            res[label] = e_res
        # Positive when owner filter cancels more energy than other filter
        s_rtf_null = np.mean(10.0 * np.log10((res[0] + 1e-20) / (res[1] + 1e-20)), axis=1)

        # Instantaneous spatial change-point detector (step-change in spatial feature vector)
        # Used to gate causal smoothing so speaker boundaries never smear!
        spatial_pos = np.column_stack([d["ild10"][:, :6], d["phase10"][:, 1:12:2]])
        diff1 = np.zeros(len(spatial_pos))
        diff1[1:] = np.sqrt(np.mean(((spatial_pos[1:] - spatial_pos[:-1]) / (spatial_pos.std(axis=0) + 1e-6)) ** 2, axis=1))

        return {
            "s_band10_mean": s_band_mean,
            "s_band11_weighted": s_band_weighted,
            "s_joint": s_joint,
            "s_rtf_null": s_rtf_null,
            "s_combined": 0.55 * s_band_weighted + 0.45 * s_joint,
            "change_step": diff1,
        }


def causal_mean(score, window=10):
    sums = np.concatenate([[0.0], np.cumsum(score, dtype=float)])
    end = np.arange(1, len(score) + 1)
    start = np.maximum(0, end - window)
    return (sums[end] - sums[start]) / (end - start)


def causal_edge_reset(score, active, change_step, window=10, step_thr=1.35):
    """Change-Point-Gated Causal Accumulator (Zero Future Lookahead):
    - Accumulates up to `window` past frames ONLY within a continuous active turn
      that hasn't experienced a spatial jump (`change_step > step_thr`) or a
      strong sign reversal (`score[t]` strongly negative while state is positive).
    - Prevents owner scores from bleeding across speaker transitions!
    """
    out = np.zeros_like(score, dtype=float)
    buf = []
    for i in range(len(score)):
        s = float(score[i])
        act = bool(active[i])
        jmp = float(change_step[i])
        if not act:
            # Inactive frame: reset turn buffer or keep only 1 frame memory
            buf = [s]
        elif jmp > step_thr or (len(buf) >= 2 and np.mean(buf) > 0.5 and s < -0.8):
            # Sharp spatial jump or strong negative flip -> speaker change! Reset buffer!
            buf = [s]
        elif len(buf) >= 2 and np.mean(buf) < -0.5 and s > 0.8:
            # Sharp onset of owner after other speaker -> reset negative history!
            buf = [s]
        else:
            buf.append(s)
            if len(buf) > window:
                buf.pop(0)
        out[i] = float(np.mean(buf))
    return out


def buffered_bilateral(score, active, change_step, past=8, future=3, sigma_s=1.8):
    """Buffered Lookahead (150 ms = 3 frames future, 400 ms = 8 frames past) Bilateral Filter:
    Weights neighbor frames tau in [-past, +future] by their similarity to frame t's score
    and activity, stopping at any spatial change-point boundary.
    Completely causal within a 150 ms ring-buffer delay!
    """
    n = len(score)
    out = np.zeros(n, dtype=float)
    for i in range(n):
        s0 = score[i]
        w_sum = 1.0
        val_sum = s0
        # Walk backward up to `past` frames, stopping if a boundary occurs
        for k in range(1, min(past + 1, i + 1)):
            if not active[i - k + 1] or change_step[i - k + 1] > 1.45:
                break
            ds = abs(score[i - k] - s0)
            w = np.exp(-0.5 * (ds / sigma_s) ** 2)
            val_sum += w * score[i - k]
            w_sum += w
        # Walk forward up to `future` frames (150 ms lookahead), stopping if a boundary occurs
        for k in range(1, min(future + 1, n - i)):
            if not active[i + k] or change_step[i + k] > 1.45:
                break
            ds = abs(score[i + k] - s0)
            w = np.exp(-0.5 * (ds / sigma_s) ** 2)
            val_sum += w * score[i + k]
            w_sum += w
        out[i] = val_sum / w_sum
    return out


def threshold_at_fpr(y, score, target=TARGET_FPR):
    neg = np.sort(score[y == 0])[::-1]
    allowed = int(np.floor(target * len(neg)))
    return float(np.nextafter(neg[allowed], np.inf))


def metrics(y, score, threshold):
    pred = score >= threshold
    pos, neg = y == 1, y == 0
    tp, fp = int((pred & pos).sum()), int((pred & neg).sum())
    return {
        "n": len(y),
        "owner_n": int(pos.sum()),
        "other_n": int(neg.sum()),
        "tp": tp,
        "fp": fp,
        "fn": int(pos.sum()) - tp,
        "recall": tp / int(pos.sum()) if pos.any() else None,
        "false_owner": fp / int(neg.sum()) if neg.any() else None,
        "owner_precision": tp / (tp + fp) if tp + fp else None,
        "auc": float(roc_auc_score(y, score)) if pos.any() and neg.any() else None,
    }


def main():
    print("Loading 8 N0 recordings + computing full-bandwidth spatial & voiceprint streams...")
    import sys
    sys.path.insert(0, str(HERE.parent / "tools"))
    from voiceprint import Embedder

    enc = Embedder()
    gal = np.load(GALLERY_PATH, allow_pickle=True)
    centroid = gal["centroid"]

    data = {}
    boundaries = {}
    for cap, mode in CASES.items():
        x = load_wav(CAPTURES / f"{cap}.wav")
        t = load_telemetry(CAPTURES / f"{cap}.csv")
        f = extract_features(x, t)
        n = len(f["broad"])
        y = load_truth(CAPTURES / f"{cap}.frames.marked.csv", mode, n)
        keep = (y >= 0) & f["active"]
        vp_sim = compute_voiceprint_stream(x, enc, centroid, f["active"])
        f["vp_sim"] = vp_sim
        data[cap] = {"f": f, "y": y, "keep": keep, "n": n}

        changes = np.flatnonzero((y[1:] >= 0) & (y[:-1] >= 0) & (y[1:] != y[:-1])) + 1
        boundaries[cap] = {i for tr in changes for i in range(max(0, tr - 10), min(n, tr + 11))}
        print(f"  {cap}: {int(keep.sum())} scored frames, vp_sim mean={vp_sim[keep].mean():.3f}")

    def score_arms(train_caps, test_cap):
        # 1. Baseline broad & broad_causal
        x_br = np.concatenate([data[c]["f"]["broad"][data[c]["keep"]] for c in train_caps])
        y_tr = np.concatenate([data[c]["y"][data[c]["keep"]] for c in train_caps])
        w_tr = np.concatenate([np.full(int(data[c]["keep"].sum()), 1.0 / int(data[c]["keep"].sum())) for c in train_caps])
        w_tr *= len(w_tr) / w_tr.sum()

        m_br = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, class_weight="balanced", max_iter=2000, random_state=0))
        m_br.fit(x_br, y_tr, logisticregression__sample_weight=w_tr)
        s_broad = m_br.decision_function(data[test_cap]["f"]["broad"])

        # 2. Baseline template_mean & template_mean_causal (8 bands)
        x_c8 = np.concatenate([data[c]["f"]["complex8"][data[c]["keep"]] for c in train_caps])
        m_t8 = SpatialTemplates8().fit(x_c8, y_tr, w_tr)
        s_t8 = m_t8.band_scores(data[test_cap]["f"]["complex8"]).mean(axis=1)

        # 3. Argon Physics Model
        tr_dicts = [{k: v[data[c]["keep"]] for k, v in data[c]["f"].items() if isinstance(v, np.ndarray) and len(v) == data[c]["n"]} for c in train_caps]
        ys = [data[c]["y"][data[c]["keep"]] for c in train_caps]
        ws = [np.full(int(data[c]["keep"].sum()), 1.0 / int(data[c]["keep"].sum())) for c in train_caps]
        m_argon = ArgonJointSpatialModel().fit(tr_dicts, ys, ws)
        argon_out = m_argon.score_all(data[test_cap]["f"])

        act = data[test_cap]["f"]["active"]
        chg = argon_out["change_step"]
        s_comb = argon_out["s_combined"]

        # Voiceprint standardized relative to training set distribution
        vp_tr = np.concatenate([data[c]["f"]["vp_sim"][data[c]["keep"]] for c in train_caps])
        vp_mu = float((vp_tr * w_tr).sum() / w_tr.sum())
        vp_sd = float(np.sqrt(((vp_tr - vp_mu) ** 2 * w_tr).sum() / w_tr.sum()) + 1e-6)
        vp_z = (data[test_cap]["f"]["vp_sim"] - vp_mu) / vp_sd

        return {
            "baseline_broad_causal": causal_mean(s_broad, 10),
            "baseline_template8_inst": s_t8,
            "baseline_template8_causal": causal_mean(s_t8, 10),
            "argon_rtf_null_causal": causal_mean(argon_out["s_rtf_null"], 10),
            "argon_band11_weighted_causal": causal_mean(argon_out["s_band11_weighted"], 10),
            "argon_joint_cov_inst": argon_out["s_joint"],
            "argon_joint_cov_causal": causal_mean(argon_out["s_joint"], 10),
            "argon_combined_inst": s_comb,
            "argon_combined_causal": causal_mean(s_comb, 10),
            "argon_combined_edge_reset": causal_edge_reset(s_comb, act, chg, window=10, step_thr=1.35),
            "argon_combined_lookahead150ms": buffered_bilateral(s_comb, act, chg, past=8, future=3, sigma_s=1.8),
            "argon_hybrid_vp_causal": causal_mean(s_comb, 10) + 0.45 * vp_z,
            "argon_hybrid_vp_edge_reset": causal_edge_reset(s_comb, act, chg, window=10, step_thr=1.35) + 0.45 * vp_z,
        }

    results = {}
    boundary_records = {}
    for test in data:
        train = [c for c in data if c != test]
        cal_scores = {}
        cal_y = []
        for dev in train:
            inner = [c for c in train if c != dev]
            s_dev = score_arms(inner, dev)
            keep_dev = data[dev]["keep"]
            cal_y.extend(data[dev]["y"][keep_dev])
            for arm, sv in s_dev.items():
                cal_scores.setdefault(arm, []).extend(sv[keep_dev])

        outer_scores = score_arms(train, test)
        keep_test = data[test]["keep"]
        y_test = data[test]["y"][keep_test]
        frames_test = np.flatnonzero(keep_test)

        for arm, sv in outer_scores.items():
            th = threshold_at_fpr(np.array(cal_y), np.array(cal_scores[arm]), TARGET_FPR)
            r = results.setdefault(arm, {"folds": {}, "y": [], "margin": []})
            r["folds"][test] = dict(threshold=th, **metrics(y_test, sv[keep_test], th))
            r["y"].extend(y_test)
            r["margin"].extend(sv[keep_test] - th)

            # Track boundary transition frames (+/- 500 ms around known label changes)
            b_set = boundaries[test]
            b_rec = boundary_records.setdefault(arm, {"pos_tp": 0, "pos_n": 0, "neg_fp": 0, "neg_n": 0})
            for f_idx, lbl, sc in zip(frames_test, y_test, sv[keep_test]):
                if int(f_idx) in b_set:
                    pred_own = int(sc >= th)
                    if lbl == 1:
                        b_rec["pos_n"] += 1
                        b_rec["pos_tp"] += pred_own
                    else:
                        b_rec["neg_n"] += 1
                        b_rec["neg_fp"] += pred_own
        print(f"Completed outer holdout: {test}", flush=True)

    print("\n" + "=" * 115)
    print(f"{'Arm':32s} | {'Recall':>7s} | {'FPR':>6s} | {'Prec':>6s} | {'WorstNegFPR':>11s} | {'Rec02(Own)':>10s} | {'BndRecall':>9s} | {'BndFPR':>7s} | {'Screen':>6s}")
    print("-" * 115)

    ctrl_rec = None
    summary_out = {}
    for arm, r in results.items():
        pooled = metrics(np.array(r.pop("y")), np.array(r.pop("margin")), 0.0)
        r["pooled"] = pooled
        if arm == "baseline_broad_causal":
            ctrl_rec = pooled["recall"]

    for arm, r in results.items():
        p = r["pooled"]
        worst_fpr = max(f["false_owner"] for f in r["folds"].values() if f["false_owner"] is not None)
        rec02 = r["folds"]["REC_0002_229250"]["recall"]
        b = boundary_records[arm]
        b_rec_pct = b["pos_tp"] / max(1, b["pos_n"])
        b_fpr_pct = b["neg_fp"] / max(1, b["neg_n"])
        gain = p["recall"] - ctrl_rec
        screen_pass = (gain >= 0.05) and (p["false_owner"] <= 0.05) and (worst_fpr <= 0.10)
        r["boundary"] = {"recall": b_rec_pct, "false_owner": b_fpr_pct, **b}
        r["worst_capture_fpr"] = worst_fpr
        r["gain_vs_broad_causal"] = gain
        r["screen_pass"] = bool(screen_pass)
        summary_out[arm] = r
        print(
            f"{arm:32s} | {100*p['recall']:6.1f}% | {100*p['false_owner']:5.1f}% | "
            f"{100*p['owner_precision']:5.1f}% | {100*worst_fpr:10.1f}% | {100*rec02:9.1f}% | "
            f"{100*b_rec_pct:8.1f}% | {100*b_fpr_pct:6.1f}% | {'PASS' if screen_pass else 'FAIL':>6s}"
        )

    out_file = HERE / "exp02_holdout_results.json"
    out_file.write_text(json.dumps(summary_out, indent=2), encoding="utf-8")
    print(f"\nSaved full holdout results to {out_file}")


if __name__ == "__main__":
    main()
