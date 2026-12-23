"""Brain2 v2 — sessions (PC side): split kept speech into coherent conversations.

Theory (2026-10-10, user's diagnosis, confirmed by data): the arbiter aces
a continuous 20-min walk and drowns in a pocket-hour of disjoint fragments.
Context quality beats context quantity — so cut the audio where life cuts
it: silence. A gap > SESSION_SILENCE_S (default 10 s, env) ends the session.
Sessions are the unit of transcription batching AND arbitration: short,
related context in, good judgments out.

    .venv\\Scripts\\python.exe tools\\sessions.py <file.silero.json>

Input: silero manifest (kept spans + wall clock). Output: <base>.sessions.json —
sessions [{id, start_s, end_s, dur_s, speech_s, abs_start_ms, n_spans}].
Rules: gaps measured edge-to-edge between kept spans; sessions shorter than
SESSION_MIN_S (default 8 s speech) merge into the next session (a lone
'haan' is context for its neighbor, never a $0.01 phone call home);
sessions capped at SESSION_MAX_S (default 600 s) by hard split (keeps every
Gemini call under duration limits with headroom).
Env, not flags. Upstream untouched.
"""

import json
import os
import sys

SILENCE_S = float(os.environ.get("BRAIN2_SESSION_SILENCE_S", "10"))
MIN_S = float(os.environ.get("BRAIN2_SESSION_MIN_S", "8"))
MAX_S = float(os.environ.get("BRAIN2_SESSION_MAX_S", "600"))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    mpath = sys.argv[1]
    m = json.load(open(mpath))
    spans = sorted([(s["start_s"], s["end_s"]) for s in m["segments"]])
    wall = m.get("wall_start_ms")

    sessions, cur = [], None
    for s, e in spans:
        if cur is None:
            cur = [s, e]
        elif s - cur[1] > SILENCE_S:
            sessions.append(cur)
            cur = [s, e]
        else:
            cur[1] = max(cur[1], e)
    if cur is not None:
        sessions.append(cur)

    # merge runts into next session (never strand a fragment alone);
    # a runt at the very end folds BACKWARD instead
    fixed = []
    for i, (s, e) in enumerate(sessions):
        if e - s < MIN_S:
            if i + 1 < len(sessions):
                sessions[i + 1][0] = s  # fold into next
                continue
            elif fixed:
                fixed[-1][1] = e  # last runt: fold into previous
                continue
        fixed.append([s, e])
    # hard cap long sessions
    capped = []
    for s, e in fixed:
        while e - s > MAX_S:
            capped.append([s, s + MAX_S])
            s += MAX_S
        capped.append([s, e])

    out = []
    for i, (s, e) in enumerate(capped):
        speech = sum(max(0.0, min(se, e) - max(ss, s))
                     for ss, se in spans)
        out.append({"id": i, "start_s": round(s, 2), "end_s": round(e, 2),
                    "dur_s": round(e - s, 1), "speech_s": round(speech, 1),
                    "n_spans": sum(1 for ss, se in spans if se > s and ss < e),
                    "abs_start_ms": int(wall + s * 1000) if wall else None})
    opath = os.path.splitext(mpath)[0] + ".sessions.json"
    json.dump({"source": m.get("source"), "wall_start_ms": wall,
               "silence_s": SILENCE_S, "sessions": out},
              open(opath, "w", encoding="utf-8"), indent=1)
    import datetime
    print(f"{len(out)} sessions -> {opath}")
    for x in out:
        t = datetime.datetime.fromtimestamp(x["abs_start_ms"] / 1000).strftime("%H:%M:%S") \
            if x["abs_start_ms"] else "??:??:??"
        print(f"  #{x['id']} {t} wall {x['dur_s']:.0f}s ({x['speech_s']:.0f}s speech, {x['n_spans']} spans)")


if __name__ == "__main__":
    main()
