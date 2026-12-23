"""Brain2 v2 — owner voiceprint gallery + verifier (PC side).

Enroll once from owner-only pendant audio, then score ANY segment by cosine
similarity to the gallery. This is the external verifier that never trusts
Gemini's spk_N clusters (hand labels proved the owner smears across all 3).

    .venv\\Scripts\\python.exe tools\\voiceprint.py enroll corpus\\gallery.npz corpus\\REC_0001_2749.wav corpus\\REC_0002_3173.wav corpus\\REC_0003_469205.wav
    .venv\\Scripts\\python.exe tools\\voiceprint.py verify corpus\\gallery.npz corpus\\REC_0001_3162.merged.wav --tags corpus\\REC_0001_3162.merged.manual_tagged.json

enroll: 3 s windows / 1.5 s hop, skips digital-silence windows (RMS < 0.005
— a validity guard, NOT a loudness filter). Saves centroid + windows.
verify: per-segment cosine vs centroid; with --tags (manual owner labels)
reports owner-True vs owner-False score distributions, suggested threshold,
and accuracy — the number that decides if per-segment mapping ships.
Embeddings: resemblyzer default (fast); BRAIN2_EMB_BACKEND=ecapa selects
SpeechBrain ECAPA-TDNN (stronger, slower, downloads VoxCeleb weights once).
Backend recorded in the gallery file; verify refuses mismatched galleries.
Lazy imports; torch already in venv.
"""

import json
import os
import sys
import wave

import b2env  # noqa: F401  (model caches -> repo .modelcache, .env first)

import numpy as np


def load_wav(path):
    with wave.open(path, "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            print(f"refusing {path}: need 16kHz/16-bit/mono")
            sys.exit(2)
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0


def windows(a, win_s=3.0, hop_s=1.5, min_rms=0.005, mask=None):
    n, hop = int(win_s * 16000), int(hop_s * 16000)
    out = []
    for off in range(0, len(a) - n + 1, hop):
        t = off / 16000.0
        if mask is not None and not any(s <= t < e for s, e in mask):
            continue  # outside voice spans: fan/silence pollutes the gallery
        w = a[off:off + n]
        if np.sqrt((w ** 2).mean()) >= min_rms:
            out.append(w)
    return out


def mask_for(wav_path):
    """Same-stem .silero.json kept spans, if present (voice-based hygiene —
    fan windows excluded from the gallery, NOT a loudness filter)."""
    mp = os.path.splitext(wav_path)[0] + ".silero.json"
    if not os.path.exists(mp):
        return None
    try:
        segs = json.load(open(mp))["segments"]
        return [(s["start_s"], s["end_s"]) for s in segs]
    except (ValueError, KeyError):
        return None


BACKEND = os.environ.get("BRAIN2_EMB_BACKEND", "resemblyzer")


class Embedder:
    def __init__(self):
        if BACKEND == "ecapa":
            from speechbrain.inference import EncoderClassifier  # noqa: lazy

            self.model = EncoderClassifier.from_hparams(
                source="speechbrain/spkrec-ecapa-voxceleb")
            self.dim = 192
        else:
            from resemblyzer import VoiceEncoder  # noqa: lazy, heavy

            self.model = VoiceEncoder()
            self.dim = 256
        self.name = BACKEND

    def embed(self, wav_float16k):
        if BACKEND == "ecapa":
            import torch  # noqa

            with torch.no_grad():
                e = self.model.encode_batch(
                    torch.from_numpy(wav_float16k).unsqueeze(0))
            v = e.squeeze().numpy()
        else:
            v = self.model.embed_utterance(wav_float16k)
        n = float(np.linalg.norm(v))
        return v / max(1e-9, n)


def encoder():
    return Embedder()


def enroll(gallery_path, wavs):
    enc = encoder()
    embs, srcs = [], []
    for wav in wavs:
        a = load_wav(wav)
        mask = mask_for(wav)
        wins = windows(a, mask=mask)
        print(f"{os.path.basename(wav)}: {len(a) / 16000:.0f}s -> {len(wins)} windows"
              f"{' (silero-masked)' if mask else ''}")
        for w in wins:
            embs.append(enc.embed(w))
            srcs.append(os.path.basename(wav))
    embs = np.array(embs)
    centroid = embs.mean(axis=0)
    centroid /= max(1e-9, np.linalg.norm(centroid))
    np.savez(gallery_path, centroid=centroid, embs=embs,
             srcs=np.array(srcs), backend=np.array([enc.name]),
             note="owner gallery: pendant, fan-slow + fan-high rooms")
    # self-consistency: mean/min cosine of windows to centroid
    norms = embs / np.maximum(1e-9, np.linalg.norm(embs, axis=1, keepdims=True))
    sims = norms @ centroid
    print(f"gallery: {len(embs)} windows, self-sim mean {sims.mean():.3f} min {sims.min():.3f}")
    print(f"saved {gallery_path}")


def seg_audio(a, s, e, min_s=0.8):
    seg = a[int(s * 16000):int(e * 16000)]
    if len(seg) < int(min_s * 16000):
        pad = int(min_s * 16000) - len(seg)
        seg = np.pad(seg, (0, pad))
    return seg


def verify(gallery_path, wav_path, tags_path=None):
    enc = encoder()
    g = np.load(gallery_path, allow_pickle=True)
    gal_backend = str(g["backend"][0]) if "backend" in g else "resemblyzer"
    if gal_backend != enc.name:
        print(f"gallery is {gal_backend}, but backend is {enc.name} — re-enroll first")
        sys.exit(4)
    centroid = g["centroid"]
    a = load_wav(wav_path)
    if not tags_path:
        wins = windows(a)
        sims = [float(enc.embed(w) @ centroid) for w in wins]
        print(f"{len(wins)} windows scored, mean {np.mean(sims):.3f}")
        return
    tags = json.load(open(tags_path))["segments"]
    rows = []
    for s in tags:
        o = str(s.get("owner"))
        if o not in ("True", "False"):
            continue  # noise/both: not verifiable here
        emb = enc.embed(seg_audio(a, s["m_start"], s["m_end"]))
        sim = float(emb @ centroid)
        rows.append((o == "True", sim, s["speaker"], s["text"][:60]))
    trues = sorted(r[1] for r in rows if r[0])
    falses = sorted(r[1] for r in rows if not r[0])
    print(f"owner-True n={len(trues)} median {np.median(trues):.3f} "
          f"p10 {np.percentile(trues, 10):.3f}")
    print(f"owner-False n={len(falses)} median {np.median(falses):.3f} "
          f"p90 {np.percentile(falses, 90):.3f}")
    # suggested threshold: midpoint of medians; accuracy at it
    thr = (np.median(trues) + np.median(falses)) / 2
    ok = sum(1 for t, s, _, _ in rows if (s >= thr) == t)
    print(f"suggested thr {thr:.3f} -> accuracy {ok}/{len(rows)} = {ok / len(rows):.2f}")
    print("worst misses (owner=True scoring low):")
    for t, s, sp, tx in sorted([r for r in rows if r[0]], key=lambda r: r[1])[:5]:
        print(f"  {s:.3f} [{sp}] {tx}")
    print("worst false alarms (owner=False scoring high):")
    for t, s, sp, tx in sorted([r for r in rows if not r[0]], key=lambda r: -r[1])[:5]:
        print(f"  {s:.3f} [{sp}] {tx}")


def main():
    if len(sys.argv) < 4 or sys.argv[1] not in ("enroll", "verify"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    if sys.argv[1] == "enroll":
        enroll(sys.argv[2], sys.argv[3:])
    else:
        tags = None
        if "--tags" in sys.argv:
            tags = sys.argv[sys.argv.index("--tags") + 1]
        verify(sys.argv[2], sys.argv[3], tags)


if __name__ == "__main__":
    main()
