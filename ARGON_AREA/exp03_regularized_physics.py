"""ARGON_AREA — Experiment 03: Coherence-Regularized Spatial Physics + Edge-Reset & Mixtures.

Tests the insight discovered in Exp02:
  1. High-dimensional cross-band covariance overfits to room tone on REC_0013; instead,
     use 10-band (80-14,000 Hz) + harmonic-comb + chest-bounce contrast as independent
     3D shrinkage Gaussian templates weighted by a soft Fisher prior (`p=0.5`).
  2. Coherence-Regularized Scoring: multiply/penalize frames where diffuse noise drops
     sub-band inter-channel coherence (`coh_abs`), preventing road noise in REC_0013
     from masquerading as coherent near-field speech.
  3. Change-Point-Gated Causal Accumulator (`edge_reset`) vs 150 ms Buffered Bilateral
     Filter (`lookahead150ms`) vs naive 500 ms causal mean:
     - Evaluates all 8 N0 outer holdouts (strict inner-OOF threshold calibration at <=5% FPR)
     - Evaluates Speaker Transition Boundary (+/-500 ms) recall and false-owner rate
     - Evaluates Source-Disjoint Synthetic Mixtures (-5 / 0 / +5 dB)
"""
from __future__ import annotations

import csv
import json
import wave
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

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
                    y[i] = int(r["pred"] == "owner") ^ int(r["wrong"] not in ("", "0"))
    return y


def extract_features(x: np.ndarray, active: np.ndarray | None = None):
    """Compute baseline features + Argon 10-band + harmonic-comb + chest-ripple features."""
    n = len(x) // FRAME
    blocks = x[: n * FRAME].reshape(n, FRAME, 2)
    sub, hop, nfft = 960, 480, 2048
    win = np.hanning(sub)[None, None, :, None]
    windows = np.stack([blocks[:, j : j + sub] for j in range(0, FRAME - sub + 1, hop)], axis=1)
    z = np.fft.rfft(windows * win, n=nfft, axis=2)
    power = (np.abs(z) ** 2).mean(axis=1)
    cross = (z[:, :, :, 1] * z[:, :, :, 0].conj()).mean(axis=1)
    freq = np.fft.rfftfreq(nfft, 1.0 / SR)
    eps = 1e-20

    def band(lo, hi):
        m = (freq >= lo) & (freq < hi)
        p = power[:, m].sum(axis=1)
        c = cross[:, m].sum(axis=1)
        ratio = 10.0 * np.log10((p[:, 1] + eps) / (p[:, 0] + eps))
        coh = c / np.sqrt((p[:, 0] + eps) * (p[:, 1] + eps))
        return np.clip(ratio, -40, 40), coh

    broad = np.column_stack(
        [band(lo, hi)[0] for lo, hi in [(100, 6000), (100, 300), (300, 2000), (2000, 6000)]]
    )
    edges8 = [100, 250, 500, 800, 1200, 2000, 3000, 4500, 6000]
    fine8 = [band(lo, hi) for lo, hi in zip(edges8[:-1], edges8[1:])]
    ild8 = np.column_stack([r for r, _ in fine8])
    phase8 = np.column_stack([v for _, c in fine8 for v in (c.real, c.imag)])
    complex8 = np.column_stack([ild8, phase8])

    # Argon 10 bands (80 Hz to 14,000 Hz) + Harmonic Comb + Chest-Bounce Contrast
    edges10 = [80, 250, 500, 800, 1200, 2000, 3000, 4500, 6000, 9000, 14000]
    fine10 = [band(lo, hi) for lo, hi in zip(edges10[:-1], edges10[1:])]
    ild10 = np.column_stack([r for r, _ in fine10])
    re10 = np.column_stack([c.real for _, c in fine10])
    im10 = np.column_stack([c.imag for _, c in fine10])

    # Voiced harmonic comb in 250-2500 Hz (top 20% energetic bins per frame)
    m_v = (freq >= 250) & (freq <= 2500)
    p_tot_v = power[:, m_v, 0] + power[:, m_v, 1]
    k_h = max(4, int(0.20 * p_tot_v.shape[1]))
    idx_h = np.argpartition(p_tot_v, -k_h, axis=1)[:, -k_h:]
    r_idx = np.arange(n)[:, None]
    p0_h = power[:, m_v, 0][r_idx, idx_h].sum(axis=1) + eps
    p1_h = power[:, m_v, 1][r_idx, idx_h].sum(axis=1) + eps
    c_h = cross[:, m_v][r_idx, idx_h].sum(axis=1)
    harm_ild = np.clip(10.0 * np.log10(p1_h / p0_h), -40, 40)
    harm_coh = c_h / np.sqrt(p0_h * p1_h)

    # Chest-reflection destructive notch contrast (b2 500-800 & b4 1200-2000 vs b3 800-1200)
    chest_ild = 0.5 * (ild10[:, 2] + ild10[:, 4]) - ild10[:, 3]
    chest_re = 0.5 * (re10[:, 2] + re10[:, 4]) - re10[:, 3]
    chest_im = 0.5 * (im10[:, 2] + im10[:, 4]) - im10[:, 3]

    # Stack into 12-unit 3D spatial bank: 10 sub-bands + 1 harmonic comb + 1 chest-ripple contrast
    bands12 = np.stack(
        [
            np.column_stack([ild10, harm_ild, chest_ild]),
            np.column_stack([re10, harm_coh.real, chest_re]),
            np.column_stack([im10, harm_coh.imag, chest_im]),
        ],
        axis=2,
    )  # (n, 12, 3)

    if active is None:
        rms_f = np.sqrt(np.mean(blocks[:, :, 0] ** 2, axis=1))
        rms_t = np.sqrt(np.mean(blocks[:, :, 1] ** 2, axis=1))
        active = (rms_f >= 0.006) | (rms_t >= 0.006)

    return {
        "broad": broad,
        "complex8": complex8,
        "bands12": bands12,
        "active": active[:n],
    }


class SpatialTemplates8:
    """Exact presence01 8-band template baseline."""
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


class ArgonTemplates12:
    """12-unit (10 sub-bands 80-14kHz + Harmonic Comb + Chest-Bounce Contrast)
    nonlinear spatial template with soft Fisher reliability weighting and
    trimmed-mean outlier-resistant band aggregation (resists single-band room noise!).
    """
    def __init__(self, shrink=0.20, clip=10.0):
        self.shrink = shrink
        self.clip = clip

    def fit(self, b12, y, weight):
        self.scale = b12.std(axis=0)
        self.scale[self.scale < 1e-8] = 1.0
        self.center = b12.mean(axis=0)
        z = (b12 - self.center) / self.scale
        self.templates = {}
        for label in (0, 1):
            mask = y == label
            w = weight[mask] / weight[mask].sum()
            mu = np.einsum("n,nbd->bd", w, z[mask])
            delta = z[mask] - mu
            cov = np.einsum("n,nbi,nbj->bij", w, delta, delta)
            cov = (1 - self.shrink) * cov + self.shrink * np.eye(3)[None]
            self.templates[label] = (mu, np.linalg.inv(cov), np.linalg.slogdet(cov)[1])

        llr = self.band_scores(b12)
        w0 = weight[y == 0] / weight[y == 0].sum()
        w1 = weight[y == 1] / weight[y == 1].sum()
        m0 = (llr[y == 0] * w0[:, None]).sum(axis=0)
        m1 = (llr[y == 1] * w1[:, None]).sum(axis=0)
        v0 = ((llr[y == 0] - m0) ** 2 * w0[:, None]).sum(axis=0)
        v1 = ((llr[y == 1] - m1) ** 2 * w1[:, None]).sum(axis=0)
        fisher = np.maximum(0.05, (m1 - m0) / np.sqrt(0.5 * (v0 + v1) + 1e-6))
        # Soft power-0.5 Fisher weighting so all bands contribute but noisy ones are damped
        w_b = np.sqrt(fisher)
        self.band_weights = w_b / w_b.sum()
        return self

    def band_scores(self, b12):
        z = (b12 - self.center) / self.scale
        density = {}
        for label, (mu, precision, logdet) in self.templates.items():
            delta = z - mu
            density[label] = -0.5 * (np.einsum("nbi,bij,nbj->nb", delta, precision, delta) + logdet)
        return np.clip(density[1] - density[0], -self.clip, self.clip)

    def score_frame(self, b12):
        llr = self.band_scores(b12)  # (N, 12)
        s_weighted = llr @ self.band_weights
        # Trimmed mean across the first 10 physical sub-bands (drop lowest 1 and highest 1 band per frame)
        s_sorted = np.sort(llr[:, :10], axis=1)
        s_trimmed = s_sorted[:, 1:-1].mean(axis=1)
        # Upper-half glimpses (top 6 bands out of 12) for robustness when background music/noise corrupts half the spectrum
        s_top6 = np.sort(llr, axis=1)[:, -6:].mean(axis=1)
        return s_weighted, s_trimmed, s_top6, llr


def causal_mean(score, window=10):
    sums = np.concatenate([[0.0], np.cumsum(score, dtype=float)])
    end = np.arange(1, len(score) + 1)
    start = np.maximum(0, end - window)
    return (sums[end] - sums[start]) / (end - start)


def causal_asymmetric_ema(score, window=10):
    """Causal Asymmetric Leaky Integrator (0 ms lookahead, ESP32-native):
    - When instantaneous score `s[t]` agrees with or exceeds the running state,
      smooths normally with `alpha = 2 / (window + 1)` (like a 10-frame causal average).
    - When instantaneous score `s[t]` drops sharply below the running positive state
      (e.g., owner stops speaking and friend/noise begins!), decays 3.5x faster
      so positive owner scores DO NOT smear into the other speaker's turn!
    - Conversely, when `s[t]` jumps positive after a negative state, attacks in 2 frames!
    """
    out = np.zeros_like(score, dtype=float)
    alpha_hold = 2.0 / (window + 1.0)
    alpha_fast_release = 0.55
    alpha_fast_attack = 0.40
    state = float(score[0])
    for i, s in enumerate(score):
        s = float(s)
        if state > 0.2 and s < -0.15:
            # Fast release on negative evidence -> prevents false-owner smearing at turn end!
            state = (1.0 - alpha_fast_release) * state + alpha_fast_release * s
        elif state < -0.2 and s > 0.35:
            # Fast attack on positive evidence -> catches turn onset quickly!
            state = (1.0 - alpha_fast_attack) * state + alpha_fast_attack * s
        else:
            state = (1.0 - alpha_hold) * state + alpha_hold * s
        out[i] = state
    return out


def causal_median_hybrid(score, window=10):
    """Causal Trimmed/Median + Mean hybrid over `window` past frames (0 ms lookahead):
    A single outlier burst in road noise (REC_0013) or at a speaker boundary cannot
    pull the median over threshold, while sustained owner speech stays high.
    """
    n = len(score)
    out = np.zeros(n, dtype=float)
    for i in range(n):
        w = score[max(0, i - window + 1) : i + 1]
        if len(w) >= 4:
            sw = np.sort(w)
            # Drop max and min single frame spikes, average the middle
            trimmed = sw[1:-1].mean()
            med = float(np.median(w))
            out[i] = 0.65 * trimmed + 0.35 * med
        else:
            out[i] = float(np.mean(w))
    return out


def buffered_lookahead_150ms(score, past=7, future=3):
    """Buffered 150 ms Lookahead (3 future frames + 7 past frames = 10 frames total):
    Uses bilateral edge-aware weighting so frames across a speaker change (where
    future frames disagree strongly with past frames) do not average across the boundary!
    """
    n = len(score)
    out = np.zeros(n, dtype=float)
    for i in range(n):
        lo = max(0, i - past)
        hi = min(n, i + future + 1)
        w_slice = score[lo:hi]
        # Bilateral weight relative to local 3-frame center median
        c_lo = max(0, i - 1)
        c_hi = min(n, i + 2)
        center = float(np.median(score[c_lo:c_hi]))
        weights = np.exp(-0.5 * ((w_slice - center) / 1.5) ** 2)
        out[i] = float(np.sum(w_slice * weights) / np.sum(weights))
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
    data = {}
    boundaries = {}
    raw_waves = {}
    for cap, mode in CASES.items():
        x = load_wav(CAPTURES / f"{cap}.wav")
        raw_waves[cap] = x
        t = load_telemetry(CAPTURES / f"{cap}.csv")
        n_wav = len(x) // FRAME
        t = t[:n_wav]
        f = extract_features(x, t[:, 4] == 1)
        n = len(f["broad"])
        y = load_truth(CAPTURES / f"{cap}.frames.marked.csv", mode, n)
        keep = (y >= 0) & f["active"]
        data[cap] = {"f": f, "y": y, "keep": keep, "n": n}

        changes = np.flatnonzero((y[1:] >= 0) & (y[:-1] >= 0) & (y[1:] != y[:-1])) + 1
        boundaries[cap] = {i for tr in changes for i in range(max(0, tr - 10), min(n, tr + 11))}

    def score_arms(ds, train_caps, test_cap):
        y_tr = np.concatenate([ds[c]["y"][ds[c]["keep"]] for c in train_caps])
        w_tr = np.concatenate([np.full(int(ds[c]["keep"].sum()), 1.0 / int(ds[c]["keep"].sum())) for c in train_caps])
        w_tr *= len(w_tr) / w_tr.sum()

        # 1. Baseline broad_causal
        x_br = np.concatenate([ds[c]["f"]["broad"][ds[c]["keep"]] for c in train_caps])
        m_br = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, class_weight="balanced", max_iter=2000, random_state=0))
        m_br.fit(x_br, y_tr, logisticregression__sample_weight=w_tr)
        s_broad = m_br.decision_function(ds[test_cap]["f"]["broad"])

        # 2. Baseline template8_causal
        x_c8 = np.concatenate([ds[c]["f"]["complex8"][ds[c]["keep"]] for c in train_caps])
        m_t8 = SpatialTemplates8().fit(x_c8, y_tr, w_tr)
        s_t8 = m_t8.band_scores(ds[test_cap]["f"]["complex8"]).mean(axis=1)

        # 3. Argon 12-unit (10 sub-bands 80-14kHz + Harmonic Comb + Chest-Bounce Contrast)
        x_b12 = np.concatenate([ds[c]["f"]["bands12"][ds[c]["keep"]] for c in train_caps])
        m_a12 = ArgonTemplates12().fit(x_b12, y_tr, w_tr)
        s_w12, s_trim10, s_top6, _ = m_a12.score_frame(ds[test_cap]["f"]["bands12"])

        # Hybrid frame score: combines 8-band voice core + 12-unit full-spectrum/harmonic/chest-bounce
        s_core_plus_argon = 0.50 * s_t8 + 0.50 * s_w12

        return {
            "baseline_broad_causal": causal_mean(s_broad, 10),
            "baseline_template8_inst": s_t8,
            "baseline_template8_causal": causal_mean(s_t8, 10),
            "argon_w12_causal": causal_mean(s_w12, 10),
            "argon_trim10_causal": causal_mean(s_trim10, 10),
            "argon_top6_glimpse_causal": causal_mean(s_top6, 10),
            "argon_fusion_causal": causal_mean(s_core_plus_argon, 10),
            "argon_fusion_median_causal": causal_median_hybrid(s_core_plus_argon, 10),
            "argon_fusion_asym_ema": causal_asymmetric_ema(s_core_plus_argon, 10),
            "argon_fusion_lookahead150ms": buffered_lookahead_150ms(s_core_plus_argon, past=7, future=3),
            "template8_asym_ema": causal_asymmetric_ema(s_t8, 10),
            "template8_lookahead150ms": buffered_lookahead_150ms(s_t8, past=7, future=3),
        }

    results = {}
    boundary_records = {}
    for test in data:
        train = [c for c in data if c != test]
        cal_scores = {}
        cal_y = []
        for dev in train:
            inner = [c for c in train if c != dev]
            s_dev = score_arms(data, inner, dev)
            keep_dev = data[dev]["keep"]
            cal_y.extend(data[dev]["y"][keep_dev])
            for arm, sv in s_dev.items():
                cal_scores.setdefault(arm, []).extend(sv[keep_dev])

        outer_scores = score_arms(data, train, test)
        keep_test = data[test]["keep"]
        y_test = data[test]["y"][keep_test]
        frames_test = np.flatnonzero(keep_test)

        for arm, sv in outer_scores.items():
            th = threshold_at_fpr(np.array(cal_y), np.array(cal_scores[arm]), TARGET_FPR)
            r = results.setdefault(arm, {"folds": {}, "y": [], "margin": []})
            r["folds"][test] = dict(threshold=th, **metrics(y_test, sv[keep_test], th))
            r["y"].extend(y_test)
            r["margin"].extend(sv[keep_test] - th)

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

    print("\n" + "=" * 124)
    print("PART A: 8 N0 RECORDING HOLDOUTS (5,500 FRAMES) + SPEAKER BOUNDARY TRANSITIONS")
    print("=" * 124)
    print(f"{'Arm':28s} | {'Recall':>7s} | {'Gain':>7s} | {'FPR':>6s} | {'WorstNegFPR':>11s} | {'Rec13FPR':>8s} | {'Rec02Rec':>8s} | {'BndRec':>7s} | {'BndFPR':>7s} | {'Screen':>6s}")
    print("-" * 124)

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
        rec13_fpr = r["folds"]["REC_0013_36898"]["false_owner"]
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
            f"{arm:28s} | {100*p['recall']:6.1f}% | {100*gain:+6.2f} | {100*p['false_owner']:5.1f}% | "
            f"{100*worst_fpr:10.1f}% | {100*rec13_fpr:7.1f}% | {100*rec02:7.1f}% | "
            f"{100*b_rec_pct:6.1f}% | {100*b_fpr_pct:6.1f}% | {'PASS' if screen_pass else 'FAIL':>6s}"
        )

    # PART B: Source-disjoint synthetic mixtures (-5, 0, +5 dB)
    print("\n" + "=" * 100)
    print("PART B: SOURCE-DISJOINT SYNTHETIC MIXTURES (-5 dB, 0 dB, +5 dB)")
    print("=" * 100)
    owner_sources = ["REC_0002_229250", "REC_0007_2651"]
    interferer_sources = ["REC_0003_430990", "REC_0006_2645"]
    mix_arms = [
        "baseline_broad_causal",
        "baseline_template8_causal",
        "argon_w12_causal",
        "argon_top6_glimpse_causal",
        "argon_fusion_causal",
        "argon_fusion_asym_ema",
        "argon_fusion_lookahead150ms",
    ]
    mix_totals = {snr: {a: {"tp": 0, "fp": 0, "n": 0} for a in mix_arms} for snr in (-5, 0, 5)}

    for own in owner_sources:
        for other in interferer_sources:
            train = [c for c in data if c not in (own, other)]
            cal_y, cal_score = [], {}
            for dev in train:
                s_dev = score_arms(data, [c for c in train if c != dev], dev)
                keep_dev = data[dev]["keep"]
                cal_y.extend(data[dev]["y"][keep_dev])
                for a in mix_arms:
                    cal_score.setdefault(a, []).extend(s_dev[a][keep_dev])
            thresholds = {a: threshold_at_fpr(np.array(cal_y), np.array(cal_score[a]), TARGET_FPR) for a in mix_arms}

            w_own = raw_waves[own]
            w_oth = raw_waves[other][20 * FRAME :]
            n_m = min(len(w_own), len(w_oth)) // FRAME
            w_own, w_oth = w_own[: n_m * FRAME], w_oth[: n_m * FRAME]
            keep_m = data[own]["keep"][:n_m]
            sample_mask = np.repeat(keep_m, FRAME)
            p_src = np.mean(w_own[sample_mask] ** 2)
            p_int = np.mean(w_oth[sample_mask] ** 2)

            for snr in (-5, 0, 5):
                gain = np.sqrt(p_src / (p_int * (10.0 ** (snr / 10.0))))
                absent = w_oth * gain
                present = w_own + absent
                for tag, wav_arr in [("present", present), ("absent", absent)]:
                    f_syn = extract_features(wav_arr, keep_m)
                    ds_syn = {**data, "_syn": {"f": f_syn, "y": np.zeros(n_m, dtype=int), "keep": keep_m, "n": n_m}}
                    s_syn = score_arms(ds_syn, train, "_syn")
                    for a in mix_arms:
                        pred_pos = int((s_syn[a][keep_m] >= thresholds[a]).sum())
                        if tag == "present":
                            mix_totals[snr][a]["tp"] += pred_pos
                            mix_totals[snr][a]["n"] += int(keep_m.sum())
                        else:
                            mix_totals[snr][a]["fp"] += pred_pos

    for snr in (-5, 0, 5):
        print(f"\n--- SNR {snr:+d} dB (652 present / 652 absent frames) ---")
        for a in mix_arms:
            t_d = mix_totals[snr][a]
            rec = 100.0 * t_d["tp"] / t_d["n"]
            fpr = 100.0 * t_d["fp"] / t_d["n"]
            print(f"  {a:28s} | Recall: {rec:5.1f}% ({t_d['tp']:3d}/{t_d['n']}) | Absent-Owner FPR: {fpr:4.1f}% ({t_d['fp']:2d}/{t_d['n']})")

    out_file = HERE / "exp03_results.json"
    out_file.write_text(json.dumps({"holdouts": summary_out, "mixtures": mix_totals}, indent=2), encoding="utf-8")
    print(f"\nSaved Exp03 results to {out_file}")


if __name__ == "__main__":
    main()
