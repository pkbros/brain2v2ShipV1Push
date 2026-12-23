"""2026-10-22 dual-mic diarization experiment - harness.

Runs every arm (single witnesses, joins, full pipeline) on the dual-mic
captures, per channel condition, and scores them against the ground truth.

    --prepare   copy the inputs into this folder and run the free stages
    --run       run the Gemini + arbiter stages (SPENDS CREDITS) and score
    --report    write results/REPORT.md from what is on disk
    --all       prepare + run + report
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools"))

import witnesses as W          # noqa: E402

PY = sys.executable
CAPTURES = REPO / "captures" / "field_20261021"
INPUTS = HERE / "inputs"
RESULTS = HERE / "results"
CONDITIONS = ("mix", "top", "front")
CAPS = ("REC_0001_2618", "REC_0008_2657", "REC_0013_36898")
GALLERY = REPO / "corpus" / "gallery.npz"



def P(base, suffix):
    """base is "<cap>.<cond>" - with_suffix() would eat the .mix/.top part."""
    return Path(str(base) + suffix)


def sh(cmd, label):
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO))
    ok = r.returncode == 0
    print(f"  [{'ok ' if ok else 'FAIL'}] {label} ({time.time()-t0:.0f}s)")
    if not ok:
        for line in (r.stdout or "").strip().splitlines()[-4:] + \
                    (r.stderr or "").strip().splitlines()[-6:]:
            print("        " + line)
    return ok


def truth_for(cap):
    key = CAPTURES / f"{cap}.frames.marked.csv"
    if key.exists():
        return W.hand_truth(key)
    if cap in W.PROTO:
        return W.proto_truth(cap)
    return {}


# ------------------------------------------------------------------ prepare
def prepare():
    INPUTS.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["BRAIN2_BACKEND"] = "vertex"
    for cap in CAPS:
        tel = CAPTURES / f"{cap}.csv"
        if not tel.exists():
            print(f"  skip {cap}: no telemetry")
            continue
        shutil.copy(tel, INPUTS / f"{cap}.csv")
        for cond in CONDITIONS:
            src = CAPTURES / f"{cap}.{cond}.wav"
            if not src.exists():
                print(f"  skip {cap}.{cond}: no condition wav")
                continue
            dst = INPUTS / f"{cap}.{cond}.wav"
            if not dst.exists():
                shutil.copy(src, dst)
            base = INPUTS / f"{cap}.{cond}"
            if not P(base, ".silero.json").exists():
                sh([PY, "tools/silero_slice.py", str(dst)], f"silero {cap}.{cond}")
            if not P(base, ".silero.sessions.json").exists():
                sh([PY, "tools/sessions.py", str(base) + ".silero.json"],
                   f"sessions {cap}.{cond}")
            if not P(base, ".merged.wav").exists():
                sh([PY, "tools/merge_clips.py", str(base) + ".silero.json"],
                   f"merge {cap}.{cond}")
            gpath = P(base, ".merged.gemini.json")
            if gpath.exists():
                try:                       # a half-written file must be redone
                    json.loads(gpath.read_text(encoding="utf-8"))
                except Exception:
                    print(f"  !! {gpath.name} is not valid JSON - re-running the call")
                    gpath.unlink(missing_ok=True)
                    P(base, ".merged.gemini.raw.json").unlink(missing_ok=True)
            if not P(base, ".merged.gemini.json").exists():
                sh([PY, "tools/gemini_ingest.py", str(P(base, ".merged.wav"))],
                   f"gemini {cap}.{cond}")


# ------------------------------------------------------------ local witness
def local_witness(cap, cond):
    """The local diarizer (no cloud): VAD windows -> resemblyzer -> clusters
    -> gallery anchor. Cached as <cap>.<cond>.local.json."""
    out = INPUTS / f"{cap}.{cond}.local.json"
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    wav = INPUTS / f"{cap}.{cond}.wav"
    audio = W.load_mono16k(wav)
    units = W.local_units(audio)
    res, owners, margin = W.embed_units(units, GALLERY)
    data = dict(units=[{k: v for k, v in u.items() if k != "emb"} for u in res],
                cluster_sim=owners, margin=margin, n_units=len(res))
    out.write_text(json.dumps(data, indent=1), encoding="utf-8")
    return data


# ------------------------------------------------------------------- arms
def build_arms(cap, cond):
    """Every arm's per-segment decision for one capture x condition."""
    base = INPUTS / f"{cap}.{cond}"
    gem_path = P(base, ".merged.gemini.json")
    if not gem_path.exists():
        return None
    gem = json.loads(gem_path.read_text(encoding="utf-8"))
    segs = gem.get("segments", [])
    if not segs:
        return None

    tel = W.read_telemetry(INPUTS / f"{cap}.csv")
    slices, owner_flag = W.tdoa_slices(tel)
    truth_by_frame = truth_for(cap)
    local = local_witness(cap, cond)

    # merged time -> source time (the merge map is authoritative; Gemini's
    # src_start_s is only set on some segments)
    mpath = P(base, ".merged.json")
    maps = json.loads(mpath.read_text(encoding="utf-8")).get("maps", []) if mpath.exists() else []

    def to_src(m):
        for mp in maps:
            if mp["m_start"] <= m < mp["m_end"]:
                return mp["src_start"] + (m - mp["m_start"])
        return None

    rows = []
    for s in segs:
        dur = float(s["m_end"]) - float(s["m_start"])
        src = to_src(float(s["m_start"]))
        if src is None:
            src = float(s.get("src_start_s", 0.0))
        # TDoA owner fraction over the segment's source time
        own_t = tot_t = 0.0
        for sl in slices:
            lo, hi = max(sl["start"], src), min(sl["end"], src + dur)
            if hi > lo:
                tot_t += hi - lo
                if sl["owner"]:
                    own_t += hi - lo
        tdoa_frac = (own_t / tot_t) if tot_t > 0 else None
        # local voiceprint evidence
        us = W.units_in(local["units"], src, dur)
        sims = [u["sim"] for u in us]
        vsim = float(np.median(sims)) if sims else None
        vown = sum(1 for u in us if u["label"] == "owner")
        vlab = ("owner" if vown * 2 > len(us) else "other") if us else None
        rows.append(dict(seg=s, dur=dur, src=src, tdoa_frac=tdoa_frac,
                         vsim=vsim, vlab=vlab, n_units=len(us),
                         truth=W.segment_truth(src, dur, truth_by_frame)))

    # gemini label mapping
    by_label = {}
    for r in rows:
        by_label.setdefault(r["seg"]["speaker"], []).append(r)
    oracle = {}
    for lab, rs in by_label.items():
        ts = [r["truth"] for r in rs if r["truth"]]
        if ts:
            oracle[lab] = "owner" if ts.count("owner") >= ts.count("other") else "other"
    anchored = {}
    if by_label:
        best, bestt = None, -1
        for lab, rs in by_label.items():
            t = sum((r["tdoa_frac"] or 0.0) * r["dur"] for r in rs)
            if t > bestt:
                best, bestt = lab, t
        for lab in by_label:
            anchored[lab] = "owner" if lab == best else "other"

    def tdoa_arm(r):
        if r["tdoa_frac"] is None:
            return "uncertain"
        return "owner" if r["tdoa_frac"] >= 0.5 else "other"

    def vprint_arm(r):
        if r["vsim"] is None:
            return "uncertain"
        if r["vsim"] >= 0.5:
            return "owner"
        if r["vsim"] <= 0.15:
            return "other"
        return "uncertain"

    def vcluster_arm(r):
        return r["vlab"] or "uncertain"

    def join_vt(r):
        v = vprint_arm(r)
        if v != "uncertain":
            return v
        return tdoa_arm(r)

    def join_tdoa_first(r):
        # the measured hierarchy: the TDoA witness is the strongest (87.7 %,
        # 1 false owner) and the voiceprint the weakest (75 %, 12 false
        # owners) -> trust the TDoA, fall back to the voiceprint only when the
        # device had no slice covering this turn.
        t = tdoa_arm(r)
        if t != "uncertain":
            return t
        return vprint_arm(r)

    def join_all(r):
        score = 0.0
        v = vprint_arm(r)
        if v == "owner":
            score += 1.0
        elif v == "other":
            score -= 1.0
        t = tdoa_arm(r)
        if t == "owner":
            score += 1.2
        elif t == "other":
            score -= 1.2
        g = anchored.get(r["seg"]["speaker"])
        if g == "owner":
            score += 0.8
        elif g == "other":
            score -= 0.8
        if score > 0.2:
            return "owner"
        if score < -0.2:
            return "other"
        return "uncertain"

    arms = {
        "tdoa_only": tdoa_arm,
        "voiceprint_only": vprint_arm,
        "local_cluster_only": vcluster_arm,
        "gemini_only_oracle": lambda r: oracle.get(r["seg"]["speaker"], "uncertain"),
        "gemini_only_tdoa_anchored": lambda r: anchored.get(r["seg"]["speaker"], "uncertain"),
        "join_voiceprint_tdoa": join_vt,
        "join_tdoa_first": join_tdoa_first,
        "join_all_code": join_all,
    }
    for name, fn in arms.items():
        for r in rows:
            r.setdefault("pred", {})[name] = fn(r)
    return rows, gem


# ---------------------------------------------------------------- scoring
def score(rows, arm):
    tot = ok = unc = fo = 0
    owner_tot = owner_ok = 0
    for r in rows:
        t = r["truth"]
        if t is None:
            continue
        p = r["pred"].get(arm, "uncertain")
        tot += 1
        if p == "uncertain":
            unc += 1
        elif p == t:
            ok += 1
        if t == "owner":
            owner_tot += 1
            if p == "owner":
                owner_ok += 1
        if p == "owner" and t == "other":
            fo += 1
    return dict(arm=arm, n=tot, ok=ok, wrong=tot - ok, uncertain=unc,
                false_owner=fo, owner_tot=owner_tot, owner_ok=owner_ok)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args(argv[1:])
    if args.all or args.prepare:
        print("PREPARE")
        prepare()
    if args.all or args.run:
        print("RUN (spends Vertex credits)")
        for cap in CAPS:
            for cond in CONDITIONS:
                base = INPUTS / f"{cap}.{cond}"
                if not P(base, ".merged.gemini.json").exists():
                    continue
                print(f"  {cap}.{cond}")
                res = build_arms(cap, cond)
                if res is None:
                    continue
                rows, gem = res
                # the arbiter arm: an ownermap-shaped input + the LLM
                om = P(base, ".merged.gemini.ownermap.json")
                if not om.exists():
                    build_ownermap(cap, cond, rows, gem)
                arb = P(base, ".merged.gemini.conv.json")
                if not arb.exists():
                    # the arbiter takes the GEMINI json and reads the sibling
                    # .ownermap.json for the voiceprint sims
                    sh([PY, str(HERE / "arbiter_dual.py"),
                        str(P(base, ".merged.gemini.json"))], f"arbiter {cap}.{cond}")
                if arb.exists():
                    apply_arbiter(rows, arb)
    if args.all or args.report:
        write_report()
    return 0


def build_ownermap(cap, cond, rows, gem):
    """ownermap-shaped JSON (the arbiter's input) with the voiceprint sims and
    the TDoA evidence attached to every turn."""
    base = INPUTS / f"{cap}.{cond}"
    local = local_witness(cap, cond)
    segs = []
    for r in rows:
        s = r["seg"]
        v = r["vsim"]
        lab = r["vlab"] or "uncertain"
        segs.append({
            "m_start": s["m_start"], "m_end": s["m_end"],
            "gemini_speaker": s["speaker"], "text": s.get("text", ""),
            "owner": lab, "conf": round(abs(v), 3) if v is not None else 0.0,
            "why": f"local cluster {lab} (margin {local.get('margin', 0):.3f}), "
                   f"sim {v:.3f}" if v is not None else "no voiceprint sim",
            "tdoa_owner_frac": r["tdoa_frac"],
            "tdoa_slice_median_us": None,
        })
    out = dict(source_wav=gem.get("source_wav"), n_clusters=2,
               anchor_margin=round(float(local.get("margin", 0.0)), 3),
               file_uncertain=False, segments=segs)
    P(base, ".merged.gemini.ownermap.json").write_text(
        json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")


def apply_arbiter(rows, conv_path):
    """The arbiter's conversation file: one decision per turn, in turn order."""
    d = json.loads(conv_path.read_text(encoding="utf-8"))
    segs = d.get("segments", [])
    for i, r in enumerate(rows):
        lab = None
        if i < len(segs):
            lab = segs[i].get("speaker")
        r.setdefault("pred", {})["full_pipeline_arbiter"] = lab or "uncertain"


def write_report():
    RESULTS.mkdir(exist_ok=True)
    lines = []
    allres = []
    for cap in CAPS:
        for cond in CONDITIONS:
            base = INPUTS / f"{cap}.{cond}"
            if not P(base, ".merged.gemini.json").exists():
                continue
            rows, _ = build_arms(cap, cond)
            if rows is None:
                continue
            conv = P(base, ".merged.gemini.conv.json")
            if conv.exists():
                apply_arbiter(rows, conv)
            arms = list(rows[0]["pred"].keys())
            for arm in arms:
                s = score(rows, arm)
                s.update(capture=cap, condition=cond)
                allres.append(s)
    if not allres:
        print("no results yet")
        return
    with open(RESULTS / "arms.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(allres[0].keys()))
        w.writeheader()
        w.writerows(allres)
    lines.append("# 2026-10-22 dual-mic diarization - arm comparison\n")
    lines.append("Score = per-segment owner/other against the ground truth. "
                 "'uncertain' counts as wrong (and is reported separately). "
                 "False-owner = a non-owner segment called owner.\n")
    for cond in CONDITIONS:
        sel = [r for r in allres if r["condition"] == cond]
        if not sel:
            continue
        lines.append(f"## channel: {cond}\n")
        lines.append("| capture | arm | n | acc | wrong | uncertain | false-owner | owner recall |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for r in sel:
            if r["n"] == 0:
                lines.append(f"| {r['capture']} | {r['arm']} | - | no ground truth yet | | | | |")
                continue
            rec = f"{100*r['owner_ok']/r['owner_tot']:.0f}%" if r["owner_tot"] else "-"
            lines.append(f"| {r['capture']} | {r['arm']} | {r['n']} | "
                         f"{100*r['ok']/max(1,r['n']):.1f}% | {r['wrong']} | "
                         f"{r['uncertain']} | {r['false_owner']} | {rec} |")
        lines.append("")
    (RESULTS / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines[:8]))
    print(f"-> {RESULTS/'REPORT.md'}")


if __name__ == "__main__":
    import csv
    sys.exit(main(sys.argv))
