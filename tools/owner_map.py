"""Brain2 v2 — owner map (PC side): per-segment owner labels that work on SHORT turns.

Short turns (<5 s) carry no reliable voiceprint alone (measured: 52%).
So short turns are NEVER decided in isolation here. Three mechanisms:

1. CLUSTER: embed all segments in the file, agglomerative-cluster by voice
   (BRAIN2_NCLUSTER, default 2 = owner vs rest, the product's binary world).
   A 1.5 s turn inherits its cluster's verdict — the cluster has minutes
   of audio even when the turn has seconds.
2. ANCHOR: each cluster is scored by its LONG members (>=5 s, measured 100%
   accurate) falling back to voiceprint mean. The cluster closest to the
   owner gallery becomes owner — if it clears BRAIN2_ANCHOR_MARGIN
   (default 0.05) over the runner-up, else the whole file stays uncertain.
3. ALTERNATE: conversations turn-take. A short (<2 s) segment sandwiched
   between two same-label LONG (>5 s) segments of the opposite label is
   flipped to match its neighbors (deterministic, explainable, logged).

    .venv\\Scripts\\python.exe tools\\owner_map.py <file.merged.gemini.json> [--tags <manual.json>]

Input: gemini transcript + sibling merged.wav + gallery (BRAIN2_GALLERY or
corpus/gallery_ecapa2.npz default). Output: <base>.ownermap.json —
per-segment {speaker, owner ('owner'/'other'/'uncertain'), conf, why}.
--tags scores against hand labels (the number that matters).
"""

import json
import os
import sys

import b2env  # noqa: F401

import numpy as np

BACKEND = os.environ.get("BRAIN2_EMB_BACKEND", "ecapa")
NCLUSTER = int(os.environ.get("BRAIN2_NCLUSTER", "2"))
ANCHOR_MARGIN = float(os.environ.get("BRAIN2_ANCHOR_MARGIN", "0.05"))
LONG_S = 5.0
GAL_DEFAULT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "corpus", "gallery_ecapa2.npz")


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    gpath = sys.argv[1]
    tags_path = None
    if "--tags" in sys.argv:
        tags_path = sys.argv[sys.argv.index("--tags") + 1]

    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
    from voiceprint import Embedder, load_wav, seg_audio

    data = json.load(open(gpath))
    base = os.path.splitext(gpath)[0]
    wav_path = base + ".wav"  # <x>.merged.gemini.json -> <x>.merged.wav
    if not os.path.exists(wav_path):
        cand = base.replace(".merged.gemini", ".merged")
        wav_path = cand + ".wav"
    gal_path = os.environ.get("BRAIN2_GALLERY", GAL_DEFAULT)
    enc = Embedder()
    g = np.load(gal_path, allow_pickle=True)
    gal_backend = str(g["backend"][0]) if "backend" in g else "resemblyzer"
    if gal_backend != enc.name:
        print(f"gallery is {gal_backend}, backend is {enc.name} — re-enroll first")
        sys.exit(4)
    centroid = g["centroid"]

    a = load_wav(wav_path)
    segs = [s for s in data["segments"] if s.get("speaker") != "noise"]
    embs = np.array([enc.embed(seg_audio(a, s["m_start"], s["m_end"])) for s in segs])
    sims = embs @ centroid
    durs = np.array([s["m_end"] - s["m_start"] for s in segs])

    from sklearn.cluster import AgglomerativeClustering  # noqa: lazy

    dist = 1.0 - embs @ embs.T
    np.fill_diagonal(dist, 0.0)
    labels = AgglomerativeClustering(
        n_clusters=min(NCLUSTER, len(segs)),
        metric="precomputed", linkage="average").fit_predict(dist)

    # anchor: cluster score from LONG members first, else all members
    clust_score, clust_why = {}, {}
    for c in sorted(set(labels)):
        idx = [i for i, l in enumerate(labels) if l == c]
        long_idx = [i for i in idx if durs[i] >= LONG_S]
        pool = long_idx if long_idx else idx
        clust_score[c] = float(np.mean([sims[i] for i in pool]))
        clust_why[c] = f"{len(long_idx)} long of {len(idx)}"
    ranked = sorted(clust_score, key=clust_score.get, reverse=True)
    owner_c = ranked[0]
    margin = clust_score[ranked[0]] - (clust_score[ranked[1]] if len(ranked) > 1 else -1)
    file_uncertain = margin < ANCHOR_MARGIN

    out = []
    for i, s in enumerate(segs):
        if file_uncertain:
            out.append({"owner": "uncertain", "conf": 0.0,
                        "why": f"anchor margin {margin:.3f} < {ANCHOR_MARGIN}"})
            continue
        lab = "owner" if labels[i] == owner_c else "other"
        out.append({"owner": lab, "conf": round(float(abs(sims[i])), 3),
                    "why": f"cluster {labels[i]} ({clust_why[labels[i]]}), sim {float(sims[i]):.3f}"})
    # alternate: short singleton sandwiched by long opposites flips
    for i in range(1, len(segs) - 1):
        d = durs[i]
        if d < 2.0 and out[i]["owner"] != "uncertain":
            pl, nl = out[i - 1]["owner"], out[i + 1]["owner"]
            if (pl == nl and pl != out[i]["owner"] and pl != "uncertain"
                    and durs[i - 1] > LONG_S and durs[i + 1] > LONG_S):
                out[i] = dict(out[i], owner=pl, conf=0.55,
                              why=out[i]["why"] + " + alternation-flip")
                out[i]["flipped"] = True

    result = {"source": data.get("source_wav"), "n_clusters": NCLUSTER,
              "anchor_margin": round(float(margin), 3),
              "file_uncertain": file_uncertain,
              "segments": [
                  {"m_start": s["m_start"], "m_end": s["m_end"],
                   "gemini_speaker": s["speaker"], "text": s["text"],
                   **o} for s, o in zip(segs, out)]}
    opath = base + ".ownermap.json"
    json.dump(result, open(opath, "w", encoding="utf-8"), indent=1, ensure_ascii=False)

    if tags_path:
        tags = {round(t["m_start"], 2): str(t.get("owner"))
                for t in json.load(open(tags_path))["segments"]}
        tot = ok = unc = 0
        for s, o in zip(segs, out):
            truth = tags.get(round(s["m_start"], 2))
            if truth not in ("True", "False"):
                continue
            tot += 1
            if o["owner"] == "uncertain":
                unc += 1
            elif (o["owner"] == "owner") == (truth == "True"):
                ok += 1
        decided = tot - unc
        print(f"accuracy {ok}/{tot} = {ok / tot:.2f} "
              f"(decided {decided}, uncertain {unc}) -> {opath}")
    else:
        print(f"mapped {len(segs)} segments "
              f"({sum(1 for o in out if o['owner'] == 'owner')} owner) -> {opath}")


if __name__ == "__main__":
    main()
