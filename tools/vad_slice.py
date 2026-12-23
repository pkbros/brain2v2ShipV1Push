"""Brain2 v2 — VAD pre-pass (PC side): WAV -> speech segments + manifest.

Why: Gemini bills per audio minute. Fan-hiss hours must not be transcribed.
This tool marks speech regions with WebRTC VAD (GMM sub-band, the same
front-end philosophy as our retired device VAD — but here a false KEEP
only costs cents, while on-device a false DROP lost the event).

    .venv\\Scripts\\python.exe tools\\vad_slice.py <file.wav> [--write-clips dir]

Input: 16 kHz 16-bit mono WAV (our pendant format; anything else is refused
rather than silently resampled). A same-basename .json sidecar with
wall_start_ms is picked up automatically for absolute timestamps.

Output (always): <file>.vad.json manifest —
    {source, wall_start_ms, audio_s, speech_s, speech_frac, segments:
     [{start_s, end_s, abs_start_ms}]}
New stages read the manifest and write new files; nothing upstream is
modified (staged-files discipline).

Tuning: BRAIN2_VAD_AGGRESSIVENESS=0..3 (default 2), BRAIN2_VAD_PAD_MS=300,
BRAIN2_VAD_MAXGAP_MS=500, BRAIN2_VAD_MINSEG_MS=250. Env, not flags.
"""

import json
import os
import struct
import sys
import wave


def cfg(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


AGGRESSIVENESS = cfg("BRAIN2_VAD_AGGRESSIVENESS", 2)
PAD_MS = cfg("BRAIN2_VAD_PAD_MS", 300)
MAXGAP_MS = cfg("BRAIN2_VAD_MAXGAP_MS", 500)
MINSEG_MS = cfg("BRAIN2_VAD_MINSEG_MS", 250)
FRAME_MS = 30  # webrtcvad supports 10/20/30; 30 = fewest calls


def load_wav(path):
    with wave.open(path, "rb") as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 16000):
            print(f"refusing {path}: need 16kHz/16-bit/mono, "
                  f"got {w.getnchannels()}ch/{w.getsampwidth() * 8}bit/{w.getframerate()}Hz")
            sys.exit(2)
        n = w.getnframes()
        pcm = w.readframes(n)
    return pcm, n / 16000.0


def vad_segments(pcm, aggressiveness):
    import webrtcvad  # lazy: CLI starts without heavy deps installed

    vad = webrtcvad.Vad(aggressiveness)
    frame_n = int(16000 * FRAME_MS / 1000)
    frame_bytes = frame_n * 2
    flags = []
    for off in range(0, len(pcm) - frame_bytes + 1, frame_bytes):
        flags.append(vad.is_speech(pcm[off:off + frame_bytes], 16000))
    return flags


def merge(flags, total_s):
    frame_s = FRAME_MS / 1000.0
    pad = PAD_MS / 1000.0
    maxgap = MAXGAP_MS / 1000.0
    minseg = MINSEG_MS / 1000.0
    # speech frames -> padded spans
    spans = []
    for i, f in enumerate(flags):
        if f:
            s = max(0.0, i * frame_s - pad)
            e = min(total_s, (i + 1) * frame_s + pad)
            spans.append([s, e])
    # merge overlaps / short gaps
    merged = []
    for s, e in spans:
        if merged and s - merged[-1][1] <= maxgap:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    # drop blips
    return [[s, e] for s, e in merged if e - s >= minseg]


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    path = sys.argv[1]
    clips_dir = None
    if "--write-clips" in sys.argv:
        clips_dir = sys.argv[sys.argv.index("--write-clips") + 1]

    pcm, total_s = load_wav(path)
    flags = vad_segments(pcm, AGGRESSIVENESS)
    segments = merge(flags, total_s)
    speech_s = sum(e - s for s, e in segments)

    wall = None
    sidecar = os.path.splitext(path)[0] + ".json"
    if os.path.exists(sidecar):
        try:
            wall = json.load(open(sidecar)).get("wall_start_ms")
        except (ValueError, KeyError):
            pass

    manifest = {
        "source": os.path.basename(path),
        "wall_start_ms": wall,
        "audio_s": round(total_s, 1),
        "speech_s": round(speech_s, 1),
        "speech_frac": round(speech_s / total_s, 3) if total_s else 0,
        "aggressiveness": AGGRESSIVENESS,
        "segments": [
            {"start_s": round(s, 2), "end_s": round(e, 2),
             "abs_start_ms": int(wall + s * 1000) if wall else None}
            for s, e in segments
        ],
    }
    out = os.path.splitext(path)[0] + ".vad.json"
    json.dump(manifest, open(out, "w", encoding="utf-8"), indent=1)
    print(f"{manifest['source']}: {manifest['audio_s']}s audio -> "
          f"{manifest['speech_s']}s speech in {len(segments)} segs "
          f"({manifest['speech_frac'] * 100:.0f}%) -> {out}")
    if wall is None:
        print("note: no wall clock in sidecar — segments are relative-only")

    if clips_dir:
        os.makedirs(clips_dir, exist_ok=True)
        with wave.open(path, "rb") as w:
            params = w.getparams()
            raw = w.readframes(w.getnframes())
        for i, (s, e) in enumerate(segments):
            a, b = int(s * 16000) * 2, int(e * 16000) * 2
            cp = os.path.join(clips_dir, f"{os.path.splitext(os.path.basename(path))[0]}_seg{i:03d}.wav")
            with wave.open(cp, "wb") as c:
                c.setparams(params)
                c.writeframes(raw[a:b])
        print(f"wrote {len(segments)} clips to {clips_dir}")


if __name__ == "__main__":
    main()
