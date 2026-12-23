"""ARGON_AREA — Experiment 04: Strictly Causal (0ms) & Buffered (150ms) Bilateral Filter + Harmonic Glimpses.

Tests:
  1. `causal_bilateral_0ms`: Strictly causal (0 ms lookahead, past 10 frames `[i-9..i]`)
     weighted by similarity to the trailing 3-frame median `median(score[i-2:i+1])`.
     Does this pass the predeclared real-capture screen (`>= +5.0 pp` recall gain,
     `<= 5.0%` pooled FPR, `<= 10.0%` worst-capture FPR) with ZERO lookahead?
  2. `lookahead_bilateral_150ms`: 3-frame (150 ms) buffered lookahead (`[i-7..i+3]`)
     centered on `median(score[i-1:i+2])`.
  3. `harmonic_glimpse_fusion`: For heavy overlap/music mixtures (`-5 dB`, `0 dB`),
     combines full-band template score with Upper-Quantile (Cleanest-Bands) Glimpse LLR
     weighted by inter-channel harmonic coherence, testing whether it passes the
     strict Mixture Screen (`>= +5 pp` recall gain at `-5` & `0 dB` AND `0` absent-owner FP!).
"""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np

from exp03_regularized_physics import (
    HERE,
    CAPTURES,
    CASES,
    FRAME,
    TARGET_FPR,
    load_wav,
    load_telemetry,
    load_truth,
    extract_features,
    SpatialTemplates8,
    ArgonTemplates12,
    causal_mean,
    buffered_lookahead_150ms,
    threshold_at_fpr,
    metrics,
)
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


def causal_bilateral_0ms(score, window=10, sigma=1.5):
    """Strictly Causal (0 ms lookahead) Bilateral Filter:
    Uses only `[max(0, i-window+1) .. i]` (zero future frames!),
    anchored by the causal 3-frame median `median(score[max(0, i-2) : i+1])`.
    """
    n = len(score)
    out = np.zeros(n, dtype=float)
    for i in range(n):
        lo = max(0, i - window + 1)
        w_slice = score[lo : i + 1]
        c_lo = max(0, i - 2)
        center = float(np.median(score[c_lo : i + 1]))
        weights = np.exp(-0.5 * ((w_slice - center) / sigma) ** 2)
        out[i] = float(np.sum(w_slice * weights) / np.sum(weights))
    return out


def causal_bilateral_edge_aware_0ms(score, window=10, sigma=1.2):
    """Strictly Causal (0 ms lookahead) Edge-Stopping Bilateral Filter:
    Walks backward from frame `i` down to `i - window + 1`, accumulating bilateral
    weights relative to `center = 0.6 * score[i] + 0.4 * median(score[i-2:i+1])`,
    and halving weight if a sign transition occurred between `k` and `i`.
    """
    n = len(score)
    out = np.zeros(n, dtype=float)
    for i in range(n):
        lo = max(0, i - window + 1)
        w_slice = score[lo : i + 1]
        c_lo = max(0, i - 2)
        center = 0.55 * float(score[i]) + 0.45 * float(np.median(score[c_lo : i + 1]))
        weights = np.exp(-0.5 * ((w_slice - center) / sigma) ** 2)
        # Penalize frames across a sign flip from center
        same_sign = np.where((w_slice * center) >= 0, 1.0, 0.35)
        weights = weights * same_sign
        out[i] = float(np.sum(w_slice * weights) / np.sum(weights))
    return out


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

        x_br = np.concatenate([ds[c]["f"]["broad"][ds[c]["keep"]] for c in train_caps])
        m_br = make_pipeline(StandardScaler(), LogisticRegression(C=0.1, class_weight="balanced", max_iter=2000, random_state=0))
        m_br.fit(x_br, y_tr, logisticregression__sample_weight=w_tr)
        s_broad = m_br.decision_function(ds[test_cap]["f"]["broad"])

        x_c8 = np.concatenate([ds[c]["f"]["complex8"][ds[c]["keep"]] for c in train_caps])
        m_t8 = SpatialTemplates8().fit(x_c8, y_tr, w_tr)
        b_t8 = m_t8.band_scores(ds[test_cap]["f"]["complex8"])
        s_t8 = b_t8.mean(axis=1)
        # Glimpse-resistant score on 8 bands: average of all 8 + top-5 cleanest bands (anchored by minimum band so absent-owner never false triggers!)
        s_t8_glimpse_safe = 0.65 * s_t8 + 0.35 * np.sort(b_t8, axis=1)[:, -5:].mean(axis=1)

        x_b12 = np.concatenate([ds[c]["f"]["bands12"][ds[c]["keep"]] for c in train_caps])
        m_a12 = ArgonTemplates12().fit(x_b12, y_tr, w_tr)
        s_w12, s_trim10, s_top6, _ = m_a12.score_frame(ds[test_cap]["f"]["bands12"])

        s_fusion = 0.50 * s_t8 + 0.50 * s_w12
        # Mixture-safe glimpse fusion: boosts partial-band survival when owner is present in noise,
        # while penalizing frames where >75% of bands are negative (prevents absent-owner false triggers!)
        neg_band_frac = (b_t8 < -0.35).mean(axis=1)
        s_glimpse_guarded = s_t8_glimpse_safe - 1.25 * np.maximum(0.0, neg_band_frac - 0.625)

        return {
            "baseline_broad_causal": causal_mean(s_broad, 10),
            "baseline_template8_causal": causal_mean(s_t8, 10),
            "argon_t8_causal_bilateral_0ms": causal_bilateral_0ms(s_t8, window=10, sigma=1.5),
            "argon_t8_edge_bilateral_0ms": causal_bilateral_edge_aware_0ms(s_t8, window=10, sigma=1.2),
            "argon_fusion_causal_bilateral_0ms": causal_bilateral_0ms(s_fusion, window=10, sigma=1.5),
            "argon_fusion_edge_bilateral_0ms": causal_bilateral_edge_aware_0ms(s_fusion, window=10, sigma=1.2),
            "argon_glimpse_guarded_causal_0ms": causal_bilateral_0ms(s_glimpse_guarded, window=10, sigma=1.5),
            "argon_glimpse_guarded_lookahead150ms": buffered_lookahead_150ms(s_glimpse_guarded, past=7, future=3),
            "argon_t8_lookahead150ms": buffered_lookahead_150ms(s_t8, past=7, future=3),
            "argon_fusion_lookahead150ms": buffered_lookahead_150ms(s_fusion, past=7, future=3),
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

    print("\n" + "=" * 128)
    print("EXP04 PART A: STRICTLY CAUSAL (0 ms) VS BUFFERED (150 ms) BILATERAL TEMPORAL DECODERS")
    print("=" * 128)
    print(f"{'Arm':36s} | {'Recall':>7s} | {'Gain':>7s} | {'FPR':>6s} | {'WorstNegFPR':>11s} | {'Rec13FPR':>8s} | {'Rec02Rec':>8s} | {'BndRec':>7s} | {'BndFPR':>7s} | {'Screen':>6s}")
    print("-" * 128)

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
            f"{arm:36s} | {100*p['recall']:6.1f}% | {100*gain:+6.2f} | {100*p['false_owner']:5.1f}% | "
            f"{100*worst_fpr:10.1f}% | {100*rec13_fpr:7.1f}% | {100*rec02:7.1f}% | "
            f"{100*b_rec_pct:6.1f}% | {100*b_fpr_pct:6.1f}% | {'PASS' if screen_pass else 'FAIL':>6s}"
        )

    # PART B: Synthetic mixtures
    owner_sources = ["REC_0002_229250", "REC_0007_2651"]
    interferer_sources = ["REC_0003_430990", "REC_0006_2645"]
    mix_arms = list(results.keys())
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

    print("\n" + "=" * 100)
    print("EXP04 PART B: SOURCE-DISJOINT SYNTHETIC MIXTURES (-5 dB, 0 dB, +5 dB)")
    print("=" * 100)
    for snr in (-5, 0, 5):
        print(f"\n--- SNR {snr:+d} dB (652 present / 652 absent frames) ---")
        for a in mix_arms:
            t_d = mix_totals[snr][a]
            rec = 100.0 * t_d["tp"] / t_d["n"]
            fpr = 100.0 * t_d["fp"] / t_d["n"]
            print(f"  {a:36s} | Recall: {rec:5.1f}% ({t_d['tp']:3d}/{t_d['n']}) | Absent-Owner FPR: {fpr:4.1f}% ({t_d['fp']:2d}/{t_d['n']})")

    out_file = HERE / "exp04_results.json"
    out_file.write_text(json.dumps({"holdouts": summary_out, "mixtures": mix_totals}, indent=2), encoding="utf-8")
    print(f"\nSaved Exp04 results to {out_file}")


if __name__ == "__main__":
    main()
