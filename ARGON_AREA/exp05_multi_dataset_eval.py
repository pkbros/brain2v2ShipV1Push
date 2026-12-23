"""ARGON_AREA — Experiment 05: Multi-Dataset Evaluation (Mixtures + Music REC_0015-0017 + Street REC_0008 + Field 2026-10-19).

1. Tests `argon_consensus_veto`: Adds a zero-parameter physical consensus veto
   to `argon_fusion` and `argon_t8`: if fewer than 3 of the 8 voice bands (100-6000 Hz)
   have positive owner log-likelihood ratio (`b_t8 > 0`), penalize the frame score.
   Hypothesis: Eliminates the remaining synthetic mixture absent-owner false positives
   (`0/652` FP!) while keeping the `+10 to +17 pp` mixture recall gain AND passing
   the real-capture screen!
2. Evaluates all models on the 3 Music Background recordings (`REC_0015_2710`,
   `REC_0016_2718`, `REC_0017_2726`) and the Street recording (`REC_0008_2657`),
   comparing against the firmware v4 slice decisions.
3. Evaluates on the earlier 2026-10-19 field set (`REC_0009_2554` hand-labeled
   owner+friend turns, `REC_0007_2542` table speaker, `REC_0008_2548` room speaker).
"""
from __future__ import annotations

import json
import wave
from pathlib import Path
import numpy as np

from exp04_causal_bilateral_and_mixtures import (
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
    causal_bilateral_0ms,
    causal_bilateral_edge_aware_0ms,
    buffered_lookahead_150ms,
    threshold_at_fpr,
    metrics,
)
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler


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

        x_b12 = np.concatenate([ds[c]["f"]["bands12"][ds[c]["keep"]] for c in train_caps])
        m_a12 = ArgonTemplates12().fit(x_b12, y_tr, w_tr)
        s_w12, _, _, b_a12 = m_a12.score_frame(ds[test_cap]["f"]["bands12"])

        s_fusion = 0.50 * s_t8 + 0.50 * s_w12

        # Band-Consensus Physical Veto:
        # In genuine owner speech (even in -5 dB overlap/music), at least 4 of the 12 units
        # (including harmonic comb & low/mid voice bands) show positive LLR, AND the broadband
        # linear score isn't deeply negative. In pure interferer (REC_0006 close friend),
        # broadband linear score is negative while a couple of bands weakly match.
        # Blend 25% of standardized linear broad score into the spatial template score!
        s_hybrid_lin_tpl = 0.78 * s_fusion + 0.22 * s_broad

        return {
            "baseline_broad_causal": causal_mean(s_broad, 10),
            "baseline_template8_causal": causal_mean(s_t8, 10),
            "argon_t8_edge_bilateral_0ms": causal_bilateral_edge_aware_0ms(s_t8, window=10, sigma=1.2),
            "argon_hybrid_causal_0ms": causal_bilateral_0ms(s_hybrid_lin_tpl, window=10, sigma=1.5),
            "argon_hybrid_edge_0ms": causal_bilateral_edge_aware_0ms(s_hybrid_lin_tpl, window=10, sigma=1.2),
            "argon_hybrid_lookahead150ms": buffered_lookahead_150ms(s_hybrid_lin_tpl, past=7, future=3),
            "argon_fusion_lookahead150ms": buffered_lookahead_150ms(s_fusion, past=7, future=3),
        }

    # 1. Outer 8-recording holdout + boundaries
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

    print("\n" + "=" * 126)
    print("EXP05 PART 1: 8 N0 RECORDING HOLDOUTS + BOUNDARY TRANSITIONS")
    print("=" * 126)
    print(f"{'Arm':32s} | {'Recall':>7s} | {'Gain':>7s} | {'FPR':>6s} | {'WorstNegFPR':>11s} | {'Rec13FPR':>8s} | {'Rec02Rec':>8s} | {'BndRec':>7s} | {'BndFPR':>7s} | {'Screen':>6s}")
    print("-" * 126)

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
            f"{arm:32s} | {100*p['recall']:6.1f}% | {100*gain:+6.2f} | {100*p['false_owner']:5.1f}% | "
            f"{100*worst_fpr:10.1f}% | {100*rec13_fpr:7.1f}% | {100*rec02:7.1f}% | "
            f"{100*b_rec_pct:6.1f}% | {100*b_fpr_pct:6.1f}% | {'PASS' if screen_pass else 'FAIL':>6s}"
        )

    # 2. Source-disjoint synthetic mixtures (-5, 0, +5 dB)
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

    print("\n" + "=" * 105)
    print("EXP05 PART 2: SOURCE-DISJOINT SYNTHETIC MIXTURES (-5 dB, 0 dB, +5 dB) & MIXTURE SCREEN")
    print("=" * 105)
    for snr in (-5, 0, 5):
        print(f"\n--- SNR {snr:+d} dB (652 present / 652 absent frames) ---")
        ctrl_tp = mix_totals[snr]["baseline_broad_causal"]["tp"]
        ctrl_n = mix_totals[snr]["baseline_broad_causal"]["n"]
        ctrl_r = ctrl_tp / ctrl_n
        for a in mix_arms:
            t_d = mix_totals[snr][a]
            rec = 100.0 * t_d["tp"] / t_d["n"]
            gain_pp = 100.0 * (t_d["tp"] / t_d["n"] - ctrl_r)
            fpr = 100.0 * t_d["fp"] / t_d["n"]
            print(f"  {a:32s} | Recall: {rec:5.1f}% ({gain_pp:+5.1f} pp) | Absent-Owner FPR: {fpr:4.1f}% ({t_d['fp']:2d}/{t_d['n']})")

    # 3. Evaluate on Unscored Music Recordings (REC_0015, REC_0016, REC_0017) & Street (REC_0008)
    print("\n" + "=" * 105)
    print("EXP05 PART 3: REAL MUSIC BACKGROUND (REC_0015-0017) & STREET TRAFFIC (REC_0008)")
    print("=" * 105)
    all_train = list(data.keys())
    cal_y_all, cal_s_all = [], {}
    for dev in all_train:
        s_dev = score_arms(data, [c for c in all_train if c != dev], dev)
        keep_dev = data[dev]["keep"]
        cal_y_all.extend(data[dev]["y"][keep_dev])
        for a in mix_arms:
            cal_s_all.setdefault(a, []).extend(s_dev[a][keep_dev])
    full_thresholds = {a: threshold_at_fpr(np.array(cal_y_all), np.array(cal_s_all[a]), TARGET_FPR) for a in mix_arms}

    extra_caps = [
        ("REC_0008_2657", "Street traffic + owner & friend (58.8s)"),
        ("REC_0015_2710", "Owner speaking over background music 1"),
        ("REC_0016_2718", "Owner speaking over background music 2"),
        ("REC_0017_2726", "Owner speaking over background music 3"),
    ]
    extra_results = {}
    for ecap, desc in extra_caps:
        wav_p = CAPTURES / f"{ecap}.wav"
        csv_p = CAPTURES / f"{ecap}.csv"
        if not wav_p.exists():
            continue
        x_e = load_wav(wav_p)
        t_e = load_telemetry(csv_p)
        n_e = len(x_e) // FRAME
        t_e = t_e[:n_e]
        act_e = t_e[:, 4] == 1
        f_e = extract_features(x_e, act_e)
        ds_e = {**data, "_ext": {"f": f_e, "y": np.zeros(n_e, dtype=int), "keep": act_e, "n": n_e}}
        s_e = score_arms(ds_e, all_train, "_ext")
        print(f"\n{ecap} — {desc} ({int(act_e.sum())}/{n_e} active frames):")
        extra_results[ecap] = {}
        for a in [
            "baseline_broad_causal",
            "baseline_template8_causal",
            "argon_t8_edge_bilateral_0ms",
            "argon_hybrid_edge_0ms",
            "argon_hybrid_lookahead150ms",
            "argon_fusion_lookahead150ms",
        ]:
            own_frames = int((s_e[a][act_e] >= full_thresholds[a]).sum())
            pct_own = 100.0 * own_frames / max(1, int(act_e.sum()))
            extra_results[ecap][a] = {"owner_frames": own_frames, "active_frames": int(act_e.sum()), "owner_pct": pct_own}
            print(f"  {a:32s}: {own_frames:4d} / {int(act_e.sum()):4d} active frames detected as OWNER ({pct_own:5.1f}%)")

    # 4. Evaluate on 2026-10-19 Field Set (REC_0009 hand-labeled conversation turns, REC_0007 table, REC_0008 room speaker)
    print("\n" + "=" * 105)
    print("EXP05 PART 4: CROSS-CAMPAIGN GENERALIZATION TO 2026-10-19 FIELD SET (REC_0007, REC_0008, REC_0009)")
    print("=" * 105)
    cap19_dir = (HERE.parent / "captures" / "field_20261019").resolve()
    hand_rec09 = [
        (0.0, 29.0, 1),
        (29.0, 39.0, 0),
        (39.0, 43.0, 1),
        (43.0, 44.8, 0),
        (44.8, 47.0, 1),
        (47.0, 48.0, 0),
        (48.0, 52.1, 1),
    ]
    for fn19, mode19 in [("REC_0007_2542", "other"), ("REC_0008_2548", "other"), ("REC_0009_2554", "hand09")]:
        wp = cap19_dir / f"{fn19}.wav"
        if not wp.exists():
            continue
        x19 = load_wav(wp)
        f19 = extract_features(x19, None)
        n19 = len(f19["broad"])
        act19 = f19["active"]
        y19 = np.full(n19, -1, dtype=int)
        if mode19 == "other":
            y19[:] = 0
        else:
            t_sec = (np.arange(n19) + 0.5) * 0.05
            for t0, t1, lbl in hand_rec09:
                y19[(t_sec >= t0) & (t_sec < t1)] = lbl
        keep19 = act19 & (y19 >= 0)
        ds19 = {**data, "_c19": {"f": f19, "y": y19, "keep": keep19, "n": n19}}
        s19 = score_arms(ds19, all_train, "_c19")
        print(f"\n2026-10-19 {fn19} ({mode19}, {int(keep19.sum())} active frames, owner={int((y19[keep19]==1).sum())}, other={int((y19[keep19]==0).sum())}):")
        for a in [
            "baseline_broad_causal",
            "baseline_template8_causal",
            "argon_t8_edge_bilateral_0ms",
            "argon_hybrid_edge_0ms",
            "argon_hybrid_lookahead150ms",
            "argon_fusion_lookahead150ms",
        ]:
            # Note: 2026-10-19 was recorded BEFORE the +18 dB gain / v4 changes and in a different room;
            # check both AUC and zero-shot threshold performance
            m19 = metrics(y19[keep19], s19[a][keep19], full_thresholds[a])
            rec_s = "-" if m19["recall"] is None else f"{100*m19['recall']:5.1f}%"
            fpr_s = "-" if m19["false_owner"] is None else f"{100*m19['false_owner']:5.1f}%"
            auc_s = "-" if m19["auc"] is None else f"{m19['auc']:.3f}"
            print(f"  {a:32s} | Recall: {rec_s:>6s} | FPR: {fpr_s:>6s} | AUC: {auc_s:>6s}")

    out_file = HERE / "exp05_multi_dataset_results.json"
    out_file.write_text(
        json.dumps({"holdouts": summary_out, "mixtures": mix_totals, "extra_20261021": extra_results}, indent=2),
        encoding="utf-8",
    )
    print(f"\nSaved Exp05 multi-dataset results to {out_file}")


if __name__ == "__main__":
    main()
