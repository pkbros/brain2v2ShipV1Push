"""Brain2 v2 — Silero neural VAD + energy gate (PC side): WAV -> manifest.

Why Silero and not WebRTC: measured on our corpus, WebRTC VAD keeps 99% of
a fan-hiss hour (stationary noise passes its GMM). Silero is a trained
neural VAD that rejects stationary noise far better. Costs torch-CPU +
minutes of batch compute — fine, this runs idle-time on the laptop.

    .venv\\Scripts\\python.exe tools\\silero_slice.py <file.wav> [--write-clips dir]

Two gates, reported separately so each earns its place:
  1. Silero speech prob with hysteresis (ENTER >= thresh, EXIT < exit)
  2. Energy: DISABLED by default (BRAIN2_ENERGY_FLOOR=0). Loudness must
     never decide — distance and movement modulate volume continuously.
     Applies to UNCERTAIN tier only, if ever enabled.
     Faint pocket speech may die here — accepted per 2026-10-08 decision
     (pocketed = user didn't intend to record).

Smoothing: BRAIN2_MIN_SILENCE_MS=500 (merge), BRAIN2_MIN_SPEECH_MS=250
(drop blips), BRAIN2_PAD_MS=300. Env, not flags.

Output: <file>.silero.json manifest — same schema as vad_slice.py plus
backend/thresh/energy_floor and per-segment peak_rms (tuning fuel).
Upstream files untouched.
"""

import json
import os
import sys
import wave

import b2env  # noqa: F401  (model caches -> repo .modelcache, .env first)


def cfg(name, default, typ=float):
    try:
        return typ(os.environ.get(name, default))
    except ValueError:
        return default


THRESH = cfg("BRAIN2_SILERO_THRESH", 0.5)   # ENTER: confident speech
EXIT = cfg("BRAIN2_SILERO_EXIT", 0.2)        # EXIT: only confident silence ends
LOW = cfg("BRAIN2_SILERO_LOW", 0.15)        # UNCERTAIN floor: anything above
# is kept for a smarter stage, never dropped here
# Schmitt trigger rationale (2026-10-09): pendant-mic channel makes silero
# oscillate mid-utterance (drop regions scored mean 0.6–0.7 with deep dips).
# Single threshold fragments speech; hysteresis anchors on confident frames
# and bridges dips. Recall-first: kept hiss costs cents, dropped speech is
# gone forever.
#
# TRUST-FIRST TIERS (2026-10-09, bedroom regime is CORE — online meetings
# happen in bedrooms; no word may be lost to save cents):
#   confident = hysteresis mask (ship it, transcribe it)
#   uncertain = prob >= LOW but not confident (ship it too, flagged;
#               Gemini marks noise itself — proven: thumps labeled "noise")
#   silence   = below LOW everywhere AND below the energy floor (the ONLY
#               thing ever dropped: unanimous confident-negative)
# Cost knob is explicit (drop uncertain only in cheap mode), never silent.
ENERGY_FLOOR = cfg("BRAIN2_ENERGY_FLOOR", 0.0)  # 0 = DISABLED (2026-10-09).
# Loudness filtering is BANNED by product logic, not just measurement: the
# other person is quieter by distance, and walking side-to-side modulates
# volume continuously — any loudness floor drops real speech by design.
# (Measurements agreed 3× already: pendant partner -1.4 dB, owner/other
# medians 0.204/0.214 identical, fan ≈ quiet speech.) The variable stays
# for experiments only; the pipeline must never depend on it.
MIN_SILENCE = cfg("BRAIN2_MIN_SILENCE_MS", 1000) / 1000.0
MIN_SPEECH = cfg("BRAIN2_MIN_SPEECH_MS", 250) / 1000.0
PAD = cfg("BRAIN2_PAD_MS", 300) / 1000.0
WIN = 512  # silero 16kHz window
CHUNK_S = 30  # inference chunk (bounds RAM)


def load_wav(path):
    with wave.open(path, "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            print(f"refusing {path}: need 16kHz/16-bit/mono")
            sys.exit(2)
        n = w.getnframes()
        raw = w.readframes(n)
    return raw, n / 16000.0


def silero_probs(raw, total_s):
    import numpy as np  # noqa
    import torch  # noqa: lazy, heavy

    torch.set_num_threads(max(1, os.cpu_count() // 2))
    model, _ = torch.hub.load("snakers4/silero-vad", "silero_vad", trust_repo=True)
    model.eval()
    a = np.frombuffer(raw, dtype=np.int16).astype("float32") / 32768.0
    # per-second peak RMS (energy gate fuel), computed alongside
    sec = a[: len(a) // 16000 * 16000].reshape(-1, 16000)
    rms = np.sqrt((sec ** 2).mean(axis=1))
    probs = []
    with torch.no_grad():
        for off in range(0, len(a) - WIN + 1, WIN):
            chunk = torch.from_numpy(a[off:off + WIN])
            probs.append(float(model(chunk, 16000).item()))
    # tail partial window
    rest = len(a) % WIN
    if rest >= WIN // 2:
        tail = np.zeros(WIN, dtype="float32")
        tail[:rest] = a[len(a) - rest:]
        with torch.no_grad():
            probs.append(float(model(torch.from_numpy(tail), 16000).item()))
    return probs, rms, len(a) / 16000.0


def mask_to_segments(mask, win_s, total_s):
    spans, start = [], None
    for i, m in enumerate(mask):
        if m and start is None:
            start = i * win_s
        elif not m and start is not None:
            spans.append([start, i * win_s])
            start = None
    if start is not None:
        spans.append([start, len(mask) * win_s])
    merged = []
    for s, e in spans:
        if merged and s - merged[-1][1] <= MIN_SILENCE:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    out = []
    for s, e in merged:
        s = max(0.0, s - PAD)
        e = min(total_s, e + PAD)
        if e - s >= MIN_SPEECH:
            out.append([s, e])
    return out


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    path = sys.argv[1]
    clips_dir = None
    if "--write-clips" in sys.argv:
        clips_dir = sys.argv[sys.argv.index("--write-clips") + 1]

    raw, total_s = load_wav(path)
    print(f"model loading + inference on {total_s:.0f}s audio (torch CPU, minutes)...")
    probs, rms, _ = silero_probs(raw, total_s)
    win_s = WIN / 16000.0
    # hysteresis mask: enter on THRESH, exit only below EXIT
    conf_mask, active = [], False
    for p in probs:
        if active:
            active = p >= EXIT
        else:
            active = p >= THRESH
        conf_mask.append(active)
    low_mask = [p >= LOW for p in probs]
    conf_spans = mask_to_segments(conf_mask, win_s, total_s)
    low_spans = mask_to_segments(low_mask, win_s, total_s)
    # uncertain = low spans minus confident spans (interval subtraction)
    unc_spans = []
    for ls, le in low_spans:
        for cs, ce in conf_spans:
            if ce <= ls or cs >= le:
                continue
            if cs > ls:
                unc_spans.append([ls, min(cs, le)])
            ls = max(ls, ce)
            if ls >= le:
                break
        if ls < le:
            unc_spans.append([ls, le])
    unc_spans = [[s, e] for s, e in unc_spans if e - s >= MIN_SPEECH]

    # energy gate per segment (peak second-RMS inside span)
    import numpy as np  # noqa

    def peak_of(s, e):
        lo, hi = max(0, int(s)), min(len(rms), int(e) + 1)
        return float(rms[lo:hi].max()) if hi > lo else 0.0

    kept, dropped_e, dropped_sil = [], 0.0, 0.0
    for s, e in conf_spans:
        kept.append([s, e, peak_of(s, e), "confident"])  # confident: ALWAYS kept
    for s, e in unc_spans:
        peak = peak_of(s, e)
        if peak >= ENERGY_FLOOR:
            kept.append([s, e, peak, "uncertain"])  # shipped flagged, not dropped
        else:
            dropped_e += e - s
    # silence = everything else (below LOW everywhere): the only true drops
    dropped_sil = max(0.0, total_s - sum(e - s for s, e in low_spans))

    wall = None
    sidecar = os.path.splitext(path)[0] + ".json"
    if os.path.exists(sidecar):
        try:
            wall = json.load(open(sidecar)).get("wall_start_ms")
        except (ValueError, KeyError):
            pass

    kept.sort()
    conf_s = sum(e - s for s, e, _, t in kept if t == "confident")
    unc_s = sum(e - s for s, e, _, t in kept if t == "uncertain")
    kept_s = conf_s + unc_s
    manifest = {
        "source": os.path.basename(path),
        "wall_start_ms": wall,
        "backend": "silero",
        "thresh": THRESH,
        "exit": EXIT,
        "low": LOW,
        "energy_floor": ENERGY_FLOOR,
        "audio_s": round(total_s, 1),
        "confident_s": round(conf_s, 1),
        "uncertain_s": round(unc_s, 1),
        "speech_s_kept": round(kept_s, 1),
        "frac_kept": round(kept_s / total_s, 3) if total_s else 0,
        "dropped_by_energy_s": round(dropped_e, 1),
        "dropped_silence_s": round(dropped_sil, 1),
        "segments": [
            {"start_s": round(s, 2), "end_s": round(e, 2),
             "peak_rms": round(pk, 4), "tier": t,
             "abs_start_ms": int(wall + s * 1000) if wall else None}
            for s, e, pk, t in kept
        ],
    }
    out = os.path.splitext(path)[0] + ".silero.json"
    json.dump(manifest, open(out, "w", encoding="utf-8"), indent=1)
    print(f"{manifest['source']}: {manifest['audio_s']}s -> confident "
          f"{conf_s:.0f}s + uncertain {unc_s:.0f}s = kept {kept_s:.0f}s "
          f"({manifest['frac_kept'] * 100:.0f}%) in {len(kept)} segs "
          f"[energy-dropped {dropped_e:.0f}s, silence-dropped {dropped_sil:.0f}s] -> {out}")

    if clips_dir and kept:
        os.makedirs(clips_dir, exist_ok=True)
        with wave.open(path, "rb") as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
        for i, (s, e, _, t) in enumerate(kept):
            a, b = int(s * 16000) * 2, int(e * 16000) * 2
            cp = os.path.join(clips_dir, f"{os.path.splitext(os.path.basename(path))[0]}_seg{i:03d}_{t}.wav")
            with wave.open(cp, "wb") as c:
                c.setparams(params)
                c.writeframes(frames[a:b])
        print(f"wrote {len(kept)} clips to {clips_dir}")


if __name__ == "__main__":
    main()
