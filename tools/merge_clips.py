"""Brain2 v2 — merge kept segments for Gemini (PC side).

Reads a .silero.json (or .vad.json) manifest + source WAV, concatenates kept
segments into ONE speech-only file with an offset map, so a single Gemini
call gets full conversational context while timestamps stay recoverable:

    .venv\\Scripts\\python.exe tools\\merge_clips.py G:\\REC_0001_3162.silero.json

Output: <base>.merged.wav + <base>.merged.json —
    {source_wav, wall_start_ms, merged_s, maps:
     [{m_start, m_end, src_start, abs_start_ms}]}
Gemini timestamps against the merged file map back via m_start brackets
(deterministic code join — the model never sees raw timelines).
Doubles as the ear-check file: ~minutes, not hours.
"""

import json
import os
import sys
import wave


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    mpath = sys.argv[1]
    m = json.load(open(mpath))
    base = os.path.splitext(mpath)[0]
    # manifest may be .silero.json/.vad.json; source wav = same stem minus suffix
    for suf in (".silero", ".vad"):
        if base.endswith(suf):
            base = base[: -len(suf)]
            break
    wpath = base + ".wav"
    segs = m["segments"]
    wall = m.get("wall_start_ms")

    with wave.open(wpath, "rb") as w:
        params, n = w.getparams(), w.getnframes()
        raw = w.readframes(n)
    out_frames = bytearray()
    maps = []
    cursor = 0.0
    for s in segs:
        a, b = int(s["start_s"] * 16000) * 2, int(s["end_s"] * 16000) * 2
        chunk = raw[a:b]
        out_frames += chunk
        dur = len(chunk) / 2 / 16000.0
        maps.append({"m_start": round(cursor, 2), "m_end": round(cursor + dur, 2),
                     "src_start": s["start_s"],
                     "abs_start_ms": int(wall + s["start_s"] * 1000) if wall else None})
        cursor += dur

    mpath_out = base + ".merged.wav"
    with wave.open(mpath_out, "wb") as c:
        c.setparams(params)
        c.writeframes(bytes(out_frames))
    jpath_out = base + ".merged.json"
    json.dump({"source_wav": os.path.basename(wpath), "wall_start_ms": wall,
               "merged_s": round(cursor, 1), "n_segs": len(segs), "maps": maps},
              open(jpath_out, "w", encoding="utf-8"), indent=1)
    print(f"{len(segs)} segs -> {mpath_out} ({cursor:.0f}s) + map {jpath_out}")


if __name__ == "__main__":
    main()
