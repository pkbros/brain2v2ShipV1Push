#!/usr/bin/env python3
"""channel_conditions.py - build the three channel conditions for a capture.

The pendant records stereo 48 kHz:
    left  = FRONT mic (faces the world: the friend, the room, the street)
    right = TOP mic   (faces the wearer's mouth, 28-34 cm away)

Gemini takes one mono stream, so the diarization experiment needs a decision
about what to send. This writes the three candidates, all at 16 kHz mono (the
pipeline's format) and all on the SAME timebase as the original, so hand
labels in audio seconds still line up:

    <base>.mix.wav    (front + top) / 2   - what the pipeline sends today
    <base>.top.wav    top mic only         - better SNR for the wearer's voice
    <base>.front.wav  front mic only       - better SNR for the other people

Then run the normal pipeline on each and compare.

USAGE
    .venv\\Scripts\\python.exe tools\\channel_conditions.py captures\\field_20261021\\REC_0008_2657.wav
    .venv\\Scripts\\python.exe tools\\channel_conditions.py <wav> --out dir
"""
from __future__ import annotations

import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

OUT_RATE = 16000


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--out", default="")
    ap.add_argument("--rate", type=int, default=OUT_RATE)
    args = ap.parse_args(argv[1:])

    src = Path(args.wav)
    outdir = Path(args.out) if args.out else src.parent
    outdir.mkdir(parents=True, exist_ok=True)

    with wave.open(str(src), "rb") as w:
        ch, sr, n = w.getnchannels(), w.getframerate(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).reshape(-1, ch)
    if ch < 2:
        print("ERROR: the capture must be stereo (front | top)")
        return 2

    front = x[:, 0].astype(np.float32)
    top = x[:, 1].astype(np.float32)
    mix = (front + top) / 2.0

    # decimate to the pipeline rate (48 kHz -> 16 kHz is exact, factor 3)
    if sr % args.rate:
        step = sr / args.rate
        idx = (np.arange(int(len(x) / step)) * step).astype(int)
        idx = idx[idx < len(x)]
        front, top, mix = front[idx], top[idx], mix[idx]
    else:
        k = sr // args.rate
        front, top, mix = front[::k], top[::k], mix[::k]

    written = {}
    for name, sig in (("mix", mix), ("top", top), ("front", front)):
        p = outdir / f"{src.stem}.{name}.wav"
        data = np.clip(sig, -32768, 32767).astype(np.int16)
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(args.rate)
            w.writeframes(data.tobytes())
        written[name] = p.name

    manifest = {
        "source": src.name,
        "source_rate": sr,
        "out_rate": args.rate,
        "duration_s": len(mix) / args.rate,
        "conditions": written,
        "note": "left = front mic (world), right = top mic (wearer's mouth). "
                "Audio time is unchanged, so hand labels in seconds still apply.",
    }
    mp = outdir / f"{src.stem}.conditions.json"
    mp.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"{src.name}: {len(mix)/args.rate:.1f}s -> {', '.join(written.values())}")
    print(f"manifest: {mp.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
