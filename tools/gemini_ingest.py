"""Brain2 v2 — Gemini ingest (PC side): merged speech WAV -> diarized transcript.

    $env:GEMINI_API_KEY = "<key>" in .env (repo root, git-ignored)
    .venv\\Scripts\\python.exe tools\\gemini_ingest.py G:\\REC_0001_3162.merged.wav

Input: <base>.merged.wav + <base>.merged.json (offset map from merge_clips.py).
Model: BRAIN2_GEMINI_MODEL (default gemini-3.8-flash on Vertex — our ear
bake-off winner; the AI Studio path defaults to 3.7-flash;
override per file via env, never flags). Structured JSON output enforced by
response_schema: {summary, segments: [{speaker, m_start, m_end, text}]}.

Output: <base>.gemini.json — same segments PLUS abs_start_ms mapped through
the offset map (deterministic code join: Gemini times against the merged
file, code adds the true clock base). Upstream files untouched.
Cost: ~1920 input tokens/min audio; this stage is why vad+silero exist.
"""

import json
import os
import sys


def load_dotenv():
    """Repo-root .env, stdlib-only. Real environment wins if both set."""
    here = os.path.dirname(os.path.abspath(__file__))
    for cand in (os.path.join(here, "..", ".env"), os.path.join(os.getcwd(), ".env")):
        try:
            with open(cand) as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip().strip("\"'"))
            break
        except OSError:
            continue


load_dotenv()

BACKEND = os.environ.get("BRAIN2_BACKEND", "aistudio")  # aistudio | vertex
GCP_PROJECT = os.environ.get("BRAIN2_GCP_PROJECT", "brain2-vertex-2026")
# global serves 3.x (3.8/3.7); regional endpoints lack them (404, 2026-10-11).
# Default global IFF it serves 3.8/3.7 — verified live, user verdict 3.8 wins.
GCP_LOCATION = os.environ.get("BRAIN2_GCP_LOCATION", "global")
VERTEX_MODEL_DEFAULT = "gemini-3.8-flash"


def make_client(model_default):
    """(client, model_name, is_vertex). Vertex spends GCP credits (Vertex AI
    API); aistudio spends AI Studio prepay. Same staged outputs either way."""
    from google import genai  # noqa: lazy, heavy

    if BACKEND == "vertex":
        model = os.environ.get("BRAIN2_GEMINI_MODEL", VERTEX_MODEL_DEFAULT)
        return genai.Client(vertexai=True, project=GCP_PROJECT,
                            location=GCP_LOCATION), model, True
    from google.genai import types  # noqa: keep import site narrow
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        print("set GEMINI_API_KEY (.env) or BRAIN2_BACKEND=vertex first")
        sys.exit(3)
    model = os.environ.get("BRAIN2_GEMINI_MODEL", model_default)
    return genai.Client(api_key=key), model, False


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    wpath = sys.argv[1]
    base = os.path.splitext(wpath)[0]
    mpath = base + ".json" if base.endswith(".merged") else base + ".merged.json"
    if not os.path.exists(mpath):
        print(f"need offset map: {mpath} (run merge_clips.py first)")
        sys.exit(2)
    client, model_name, is_vertex = make_client("gemini-3.7-flash")

    mmap = json.load(open(mpath))
    maps = mmap["maps"]
    wall = mmap.get("wall_start_ms")

    def to_abs(m_start):
        base_ms, prev_end = None, 0.0
        for m in maps:
            if m["m_start"] <= m_start < m["m_end"] or (
                    m_start >= m["m_end"] and m == maps[-1]):
                # inside (or past the end of) this bracket: offset + base
                src = m["src_start"] + max(0.0, m_start - m["m_start"])
                return int(wall + src * 1000) if wall else None, m["src_start"]
        return None, None

    import datetime as _dt

    wall_clock = "unknown (no wall clock in sidecar)"
    if wall:
        wall_clock = _dt.datetime.fromtimestamp(
            wall / 1000).strftime("%A, %B %d, %Y, %H:%M (Asia/Kolkata)")
    prompt = (
        "Transcribe this audio. It is Hinglish (Hindi + English code-mixed, "
        "Roman script preferred, keep Hindi words as spoken). Some regions "
        "may be handling noise, thumps, or fan hum — mark those segments "
        "with speaker \"noise\" instead of guessing words. Distinguish "
        "speakers as spk_1, spk_2, ... by voice. For EVERY segment give "
        "start/end in SECONDS (numbers, not MM:SS) and the verbatim text. "
        "Transcription first and verbatim — do not clean up speech to make "
        "it read nicely. Also give a one-paragraph summary of what happened. "
        f"Recording date/time: {wall_clock}. The speakers' 'today' lasts "
        "until they sleep (after midnight still counts as the same day) — "
        "resolve 'tomorrow', 'Monday' etc. against this anchor, and copy the "
        "speaker's exact relative words into due_text.\n"
        "Finally propose SIGNALS — candidate task/memory/followup/review "
        "items (zero or more; empty array if none). These are PROPOSALS, not "
        "verdicts: you do not know who the owner is. Each signal cites the "
        "segment start times it comes from (turn_refs). Types: task "
        "(someone must do something), memory (fact/decision/outcome worth "
        "keeping), followup (someone else owes something), review (unclear "
        "or faint — needs a human look)."
    )
    if is_vertex:
        # Vertex has no Files API: inline bytes (cap ~20 MB — our merged
        # files run 0.2–19 MB; bigger needs a GCS hop, future work).
        from google.genai import types  # noqa: lazy

        size = os.path.getsize(wpath)
        if size > 19 * 1024 * 1024:
            print(f"{size / 1e6:.1f} MB exceeds Vertex inline cap — split first")
            sys.exit(5)
        audio_part = types.Part.from_bytes(
            data=open(wpath, "rb").read(), mime_type="audio/wav")
        contents = [prompt, audio_part]
    else:
        from google.genai import types  # noqa: lazy

        up = client.files.upload(file=wpath)
        contents = [prompt, up]
    schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "segments": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "speaker": {"type": "string"},
                        "m_start": {"type": "number"},
                        "m_end": {"type": "number"},
                        "text": {"type": "string"},
                    },
                    "required": ["speaker", "m_start", "m_end", "text"],
                },
            },
            "signals": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string",
                                 "enum": ["task", "memory", "followup", "review"]},
                        "text": {"type": "string"},
                        "due_text": {"type": "string"},
                        "turn_refs": {"type": "array",
                                      "items": {"type": "number"}},
                    },
                    "required": ["type", "text", "due_text", "turn_refs"],
                },
            },
        },
        "required": ["summary", "segments", "signals"],
    }
    import time as _time

    from google.genai import errors as _gerrors  # noqa: lazy

    resp = None
    # Batch robustness (2026-10-11: 429/503s are routine on shared tiers):
    # retry rate/capacity errors, fail fast on everything else.
    for attempt in (60, 180, 600):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema,
                ),
            )
            break
        except _gerrors.APIError as e:
            if getattr(e, "code", None) in (429, 503):
                print(f"backend busy ({e.code}), retry in {attempt}s...")
                _time.sleep(attempt)
                continue
            raise
    if resp is None:
        print("backend still busy after retries — rerun later (nothing spent)")
        sys.exit(6)
    data = json.loads(resp.text)
    # debug trail: raw model output + usage, saved BEFORE mapping so any
    # parse/mapping bug can be replayed without spending another call.
    # utf-8 explicitly: on Windows the default cp1252 cannot encode
    # Devanagari and the whole (already paid for) response would be lost
    open(base + ".gemini.raw.json", "w", encoding="utf-8").write(resp.text)
    # signal hygiene (code, not trust): known types only, turn_refs must
    # point at real segments — anything else is dropped with a warning.
    valid_starts = set(round(float(s["m_start"]), 2) for s in data.get("segments", []))
    clean_signals = []
    for sig in data.get("signals", []):
        refs = [r for r in sig.get("turn_refs", [])
                if round(float(r), 2) in valid_starts]
        if sig.get("type") in ("task", "memory", "followup", "review") and refs:
            sig["turn_refs"] = refs
            clean_signals.append(sig)
        else:
            print(f"signal dropped (bad type/refs): {str(sig)[:100]}")
    data["signals"] = clean_signals
    print(f"signals proposed: {len(clean_signals)}")
    try:
        usage = resp.usage_metadata
        print(f"tokens: in={usage.prompt_token_count} out={usage.candidates_token_count}")
    except AttributeError:
        pass
    for s in data.get("segments", []):
        abs_ms, src = to_abs(float(s["m_start"]))
        s["abs_start_ms"] = abs_ms
        s["src_start_s"] = src
    data["source_wav"] = mmap["source_wav"]
    data["wall_start_ms"] = wall
    data["model"] = model_name
    out = base + ".gemini.json"
    json.dump(data, open(out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    n = len(data.get("segments", []))
    print(f"{os.path.basename(wpath)} -> {n} segments -> {out}")
    print("summary:", data.get("summary", "")[:300])


if __name__ == "__main__":
    main()
