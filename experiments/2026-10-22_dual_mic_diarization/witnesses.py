"""Witnesses for the 2026-10-22 dual-mic diarization experiment.

Three independent evidence channels, all on the SAME timebase (the source
capture's audio time, seconds):

  1. TDoA witness  - the pendant's own 2 s decision slices (the shipped rule:
                     median lag >= thr AND mean diff_db >= +0.5 dB AND mean
                     coherence >= 0.84).  Measured 95.6 % slice accuracy.
  2. Voiceprint    - local resemblyzer embedding vs the enrolled owner gallery.
  3. Gemini        - the cloud diarizer's spk_N labels (from gemini_ingest.py).

Plus the ground truth: the user's frame-level hand marks (REC_0001) and the
protocol ranges (REC_0013).
"""
from __future__ import annotations

import csv
import json
import os
import sys
import wave
from pathlib import Path

import numpy as np

REPO = Path(r"D:\projects\brain2v2")
sys.path.insert(0, str(REPO / "tools"))

FRAME_S = 0.050
FLOOR, REL, DMIN, CONF_MIN = 120.0, 0.62, 0.5, 0.84
GATE_DIFF_DB, GATE_MIN_FRAMES = 0.8, 4      # incidence gate (2026-10-22)
SLICE_FRAMES, GAP_FRAMES, MIN_FRAMES = 40, 6, 4


# ---------------------------------------------------------------- telemetry
def read_telemetry(csv_path):
    F = []
    for line in open(csv_path, encoding="utf-8", errors="replace"):
        if line.startswith("F,"):
            c = line.strip().split(",")
            F.append(dict(lag=float(c[5]), prom=float(c[6]), conf=float(c[7]),
                           act=int(c[9]), diff=float(c[4])))
    return F


def tdoa_slices(F):
    """The firmware's decision slices: <=40 active frames, closed early by a
    300 ms gap. Returns (slices, per-frame owner flag)."""
    thr, sess_max = FLOOR, 0.0
    out = []
    lag, dif, cf, fr = [], [], [], []
    last = None
    owner_flag = [False] * len(F)

    def verdict():
        """Incidence-gated first (frames whose source is in the top mic's
        lobe), slice means as the fallback - exactly the firmware rule."""
        med = float(np.median(lag))
        nonlocal thr, sess_max
        if med > sess_max:
            sess_max = med
            thr = max(FLOOR, sess_max * REL)
        dm = float(np.mean(dif))
        cm = float(np.mean(cf))
        slice_owner = (med >= thr) and (dm >= DMIN) and (cm >= CONF_MIN)
        gate = [(l, c) for l, d, c in zip(lag, dif, cf) if d >= GATE_DIFF_DB]
        if len(gate) >= GATE_MIN_FRAMES:
            gmed = float(np.median([g[0] for g in gate]))
            gconf = float(np.mean([g[1] for g in gate]))
            own = (gmed >= thr) and (gconf >= CONF_MIN)
            by = "gate"
        else:
            own = slice_owner
            by = "slice"
        return dict(start=fr[0] * FRAME_S, end=(fr[-1] + 1) * FRAME_S,
                    med=med, dmean=dm, conf=cm, thr=thr, owner=own,
                    gate_n=len(gate), decided_by=by)

    def close():
        s = verdict()
        out.append(s)
        for i in fr:
            owner_flag[i] = s["owner"]

    for i, f in enumerate(F):
        if f["act"]:
            lag.append(f["lag"]); dif.append(f["diff"]); cf.append(f["conf"]); fr.append(i)
            last = i
        elif last is not None and (i - last) * FRAME_S * 1000 >= GAP_FRAMES * FRAME_S * 1000:
            if len(lag) >= MIN_FRAMES:
                close()
            lag, dif, cf, fr = [], [], [], []
            last = None
        if len(lag) >= SLICE_FRAMES:
            close()
            lag, dif, cf, fr = [], [], [], []
    if len(lag) >= MIN_FRAMES:
        close()
    return out, owner_flag


# ------------------------------------------------------------------- truth
def hand_truth(frames_key: Path):
    """frame index -> 'owner'/'other' from the user's hand-marked key."""
    out = {}
    with open(frames_key, encoding="utf-8-sig", newline="") as f:
        r = csv.reader(f)
        hdr = [x.strip() for x in next(r)]
        for line in r:
            if not line:
                continue
            row = {hdr[i]: (line[i].strip() if i < len(line) else "") for i in range(len(hdr))}
            if row["pred"] == "none":
                continue
            if (row.get("Both", "") or "").strip() not in ("", "0"):
                continue
            wrong = (row.get("wrong", "") or "").strip() not in ("", "0")
            out[int(row["frame"])] = ("other" if row["pred"] == "owner" else "owner") if wrong \
                else row["pred"]
    return out


PROTO = {
    "REC_0013_36898": [(0, 5, "other"), (5, 15, "other"), (15, 20, "other"),
                        (20, 30, "other"), (30, 35, "other"), (35, 60, "owner"),
                        (60, 70, "other"), (70, 85, "owner"), (85, 100, "other")],
}


def proto_truth(capture: str):
    out = {}
    for lo, hi, lab in PROTO.get(capture, []):
        for i in range(int(lo / FRAME_S), int(hi / FRAME_S)):
            out[i] = lab
    return out


def segment_truth(src_start, dur, truth_by_frame):
    """Majority truth of the frames a segment covers (None if unscored)."""
    a = int(src_start / FRAME_S)
    b = int((src_start + dur) / FRAME_S)
    labs = [truth_by_frame[i] for i in range(a, b) if i in truth_by_frame]
    if not labs:
        return None
    return "owner" if labs.count("owner") >= labs.count("other") else "other"


# --------------------------------------------------------- local diarizer
def load_mono16k(path):
    with wave.open(str(path), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    return x.astype(np.float32) / 32768.0


def local_units(audio, win_s=3.0, hop_s=1.5, min_rms=0.005):
    """3 s windows / 1.5 s hop, skipping near-silent windows (a validity
    guard, not a loudness filter - same rule as tools/voiceprint.py)."""
    n, hop = int(win_s * 16000), int(hop_s * 16000)
    out = []
    for off in range(0, max(1, len(audio) - n + 1), hop):
        w = audio[off:off + n]
        if len(w) < n:
            break
        if np.sqrt((w ** 2).mean()) >= min_rms:
            out.append((off / 16000.0, w))
    return out


def embed_units(units, gallery_path):
    """Embed with the repo voiceprint embedder; score every unit against the
    enrolled owner gallery; cluster into 2 groups and anchor them."""
    from voiceprint import Embedder          # repo tool (read-only import)
    from scipy.cluster.hierarchy import linkage, fcluster
    from scipy.spatial.distance import squareform

    enc = Embedder()
    g = np.load(gallery_path, allow_pickle=True)
    if "backend" in g.files and str(g["backend"][0]) != enc.name:
        raise SystemExit(f"gallery is {g['backend'][0]} but the embedder is {enc.name}")
    centroid = g["centroid"]
    embs = []
    for t, w in units:
        embs.append(enc.embed(w))
    if len(embs) < 4:
        return []
    E = np.array(embs)
    sims = E @ centroid
    # agglomerative clustering (cosine) into 2 groups
    D = np.sqrt(np.maximum(0, 2 - 2 * (E @ E.T)))
    np.fill_diagonal(D, 0)
    Z = linkage(squareform(D, checks=False), method="average")
    labels = fcluster(Z, 2, criterion="maxclust") - 1
    out = []
    for (t, _), e, s, l in zip(units, E, sims, labels):
        out.append(dict(start=t, end=t + 3.0, sim=float(s), cluster=int(l),
                        emb=e))
    # anchor: the cluster whose members are closest to the gallery
    owners = {}
    for l in set(labels.tolist()):
        members = [o for o in out if o["cluster"] == l]
        owners[l] = float(np.mean([m["sim"] for m in members]))
    best = max(owners, key=owners.get)
    runner = sorted(owners.values())[-2] if len(owners) > 1 else -1
    margin = owners[best] - runner
    for o in out:
        o["owner_cluster"] = (o["cluster"] == best)
        o["margin"] = margin
        o["label"] = "owner" if o["owner_cluster"] else "other"
    return out, owners, margin


def units_in(units, src_start, dur):
    return [u for u in units if u["start"] < src_start + dur and u["end"] > src_start]
