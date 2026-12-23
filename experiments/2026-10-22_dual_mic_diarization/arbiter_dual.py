"""Brain2 v2 — arbiter (PC side): content-judged owner attribution.

The product question is BINARY (owner vs other bucket — spec section 7:
strangers are never counted or tracked). So this judge answers owner /
other / uncertain / overlap per turn, never "how many strangers". The
two-person reality enters only as a STRUCTURE prior:

- Gemini saw <=2 distinct labels: full turn-taking prior (A,B,A,B...).
- Gemini saw >=3 labels: alternation prior DISCOUNTED (multi-party or
  smeared clusters — both common); content + voiceprint carry the turn.
- A third stranger is posited only if a turn matches neither established
  voice in content AND score; when in doubt, keep two. The owner count is
  always exactly one (single wearer) — the only count ever asserted.

Pipeline: deterministic anchors in code (long + extreme voiceprint sim),
LLM judges the middle with full conversational context + honesty prompt.
Short/noisy turns the LLM can't call stay uncertain (review queue, never
the todo list).

    .venv\\Scripts\\python.exe tools\\arbiter.py <file.merged.gemini.json> [--tags <manual.json>]

Reads sibling .merged.ownermap.json for voiceprint sims (run owner_map.py
first), sibling merged.wav only if re-embedding (not needed — sims reused).
Output: <base>.conv.json — section 4.2 conversation file with provenance
(decided_by, confidence, anchor/llm). --tags scores vs hand labels.
Costs ~thousands of text tokens (trivial); the audio bill was already paid.
"""

import json
import os
import sys

# the repo's tools/ is needed for b2env (and the .env it loads)
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "tools"))

import b2env  # noqa: F401

LONG_S = 5.0
OWNER_SIM = float(os.environ.get("BRAIN2_ANCHOR_OWNER_SIM", "0.5"))
OTHER_SIM = float(os.environ.get("BRAIN2_ANCHOR_OTHER_SIM", "0.15"))


def main():
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0 if len(sys.argv) > 1 else 1)
    gpath = sys.argv[1]
    tags_path = None
    if "--tags" in sys.argv:
        tags_path = sys.argv[sys.argv.index("--tags") + 1]
    base = os.path.splitext(gpath)[0]  # <x>.merged.gemini
    omap_path = base + ".ownermap.json"
    if not os.path.exists(omap_path):
        print(f"need owner map: {omap_path} (run owner_map.py first)")
        sys.exit(2)
    BACKEND = os.environ.get("BRAIN2_BACKEND", "aistudio")
    if BACKEND == "vertex":
        from google import genai  # noqa: lazy

        client = genai.Client(
            vertexai=True,
            project=os.environ.get("BRAIN2_GCP_PROJECT", "brain2-vertex-2026"),
            location=os.environ.get("BRAIN2_GCP_LOCATION", "global"))
        model_name = os.environ.get("BRAIN2_GEMINI_MODEL", "gemini-3.8-flash")
    else:
        from google import genai  # noqa: lazy

        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            print("set GEMINI_API_KEY (.env) or BRAIN2_BACKEND=vertex first")
            sys.exit(3)
        client = genai.Client(api_key=key)
        model_name = os.environ.get("BRAIN2_GEMINI_MODEL", "gemini-3.7-flash")

    data = json.load(open(gpath))
    omap = json.load(open(omap_path))
    sim_by_m = {}
    for s in omap["segments"]:
        try:
            sim_by_m[round(s["m_start"], 2)] = float(s["why"].split("sim ")[1])
        except (KeyError, IndexError, ValueError):
            sim_by_m[round(s["m_start"], 2)] = None

    turns, anchors = [], []
    for s in data["segments"]:
        if s.get("speaker") == "noise":
            continue
        dur = s["m_end"] - s["m_start"]
        sim = sim_by_m.get(round(s["m_start"], 2))
        turns.append({"m_start": s["m_start"], "m_end": s["m_end"],
                      "gemini": s["speaker"], "text": s["text"],
                      "dur": round(dur, 1), "sim": sim,
                      "tdoa": s.get("tdoa_owner_frac")})

    # deterministic anchors (code decides extremes; LLM judges the middle)
    judged_idx = []
    verdict = {}
    for i, t in enumerate(turns):
        if t["dur"] >= LONG_S and t["sim"] is not None:
            if t["sim"] >= OWNER_SIM:
                verdict[i] = ("owner", "anchor", 0.95)
                anchors.append(i)
                continue
            if t["sim"] <= OTHER_SIM:
                verdict[i] = ("other", "anchor", 0.9)
                anchors.append(i)
                continue
        judged_idx.append(i)

    n_labels = len(set(t["gemini"] for t in turns))
    alt_prior = ("full turn-taking prior: speakers usually alternate A,B,A,B."
                 if n_labels <= 2 else
                 "DISCOUNTED turn-taking: 3+ observed voices (multi-party or "
                 "smeared clusters) — do NOT force alternation; weigh content "
                 "and voice scores above sequence pattern.")

    from google import genai  # noqa: lazy
    from google.genai import types  # noqa

    import datetime as _dt

    wall = data.get("wall_start_ms")
    wall_clock = "unknown date/time"
    if wall:
        wall_clock = _dt.datetime.fromtimestamp(wall / 1000).strftime(
            "%A, %B %d, %Y, %H:%M (Asia/Kolkata)")
    lines = []
    for i, t in enumerate(turns):
        tag = ""
        if i in verdict:
            tag = f" [ANCHORED {verdict[i][0].upper()} by voiceprint]"
        elif t["sim"] is None or (t["dur"] < LONG_S and t["sim"] < 0.35):
            # weak-score flag (2026-10-09): short-turn sims are coin flips —
            # the model must treat them as MISSING, never as 'other' evidence
            tag = " [voice score UNINFORMATIVE]"
        td = t.get("tdoa")
        if td is None:
            tdtag = ""
        elif td >= 0.8:
            tdtag = f" [TDOA SAYS OWNER {100*td:.0f}%]"
        elif td <= 0.2:
            tdtag = f" [TDOA SAYS OTHER {100*td:.0f}%]"
        else:
            tdtag = f" [tdoa mixed {100*td:.0f}% owner]"
        lines.append(f"turn {i} ({t['gemini']}, {t['dur']}s, voice={t['sim']}){tag}{tdtag}: {t['text']}")
    prompt = (
        "You are attributing a pendant recording to OWNER vs OTHER speakers.\n"
        f"Recording date/time: {wall_clock}. The speakers' 'today' lasts "
        "until they sleep (after midnight still counts as the same day) — "
        "resolve 'tomorrow', 'Monday' etc. against this anchor.\n"
        "Facts: exactly ONE wearer (owner). Usually two people total (owner + one "
        "other); a third stranger exists only if a turn matches neither voice in "
        "content AND score — when in doubt, keep two.\n"
        "HARD RULES (violations fail automatically):\n"
        "1. The owner speaks ENGLISH and HINDI/Hinglish in this file (proven). "
        "NEVER use language, topic, or mood to decide — a Hindi sentence about "
        "onions is as likely owner as an English sentence about batteries.\n"
        "2. Voice scores below 0.5 on short turns are UNINFORMATIVE (marked). "
        "They are MISSING evidence, never evidence of 'other'.\n"
        "3. Both the transcript and the voice scores may be slightly wrong; use "
        "conversation meaning (questions answered, topics continued, who would "
        "say this) as the judge. Short backchannels (haan/ok/nahi) carry no "
        "meaning — leave them uncertain unless neighbors decide them.\n"
        "4. Uncertain is CORRECT and expected; guessing is the failure mode. "
        "Two people talking at once -> overlap.\n"
        "5. The spk_1/spk_2/spk_3 tags are UNRELIABLE (measured: the owner's "
        "voice appears under all three tags across turns). NEVER use a turn's "
        "tag as evidence for or against owner — decide from meaning and voice "
        "score only. A turn tagged spk_1 is as likely owner as one tagged spk_3.\n"
        "6. The TDOA line is a THIRD witness, measured at 95.6 % slice accuracy "
        "on hand-scored data: it comes from the pendant's two microphones. "
        "[TDOA SAYS OWNER] is strong evidence FOR owner, [TDOA SAYS OTHER] is "
        "strong evidence FOR other. 'tdoa mixed' is MISSING evidence - never "
        "read it as 'other'. When the TDoA and the voiceprint disagree, prefer "
        "the TDoA unless the turn is under 2 s (the TDoA judges 2 s slices, so "
        "a short turn only inherits its slice's verdict).\n"
        "Turn pattern: " + alt_prior + "\n"
        "Decide ONLY these turn indices: " + ",".join(map(str, judged_idx)) + ". "
        "Anchored turns are fixed (do not relabel). For each judged turn reply "
        "owner/other/uncertain/overlap with confidence 0-1 and <10-word reason.\n"
        "Then rule on the PROPOSED SIGNALS below (candidate tasks/memories — "
        "you did not see the audio, only this transcript). CONFIRM a signal "
        "only if its cited turns are high-confidence OWNER speech (tasks and "
        "followups additionally require a real commitment, not chitchat); "
        "otherwise DROP it with a reason. A signal citing uncertain/overlap "
        "turns can never confirm — drop it. Resolve its due_text against the "
        "recording date above.\n\n"
        + "\n".join(lines)
    )
    proposed = data.get("signals", [])
    sig_lines = []
    for k, sig in enumerate(proposed):
        sig_lines.append(
            f"signal {k} [{sig.get('type')}] due='{sig.get('due_text', '')}' "
            f"turns={sig.get('turn_refs', [])}: {sig.get('text', '')[:160]}")
    if sig_lines:
        prompt += ("\n\nPROPOSED SIGNALS:\n" + "\n".join(sig_lines))
    schema = {
        "type": "object",
        "properties": {
            "decisions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "turn": {"type": "integer"},
                        "owner": {"type": "string",
                                 "enum": ["owner", "other", "uncertain", "overlap"]},
                        "confidence": {"type": "number"},
                        "reason": {"type": "string"},
                    },
                    "required": ["turn", "owner", "confidence", "reason"],
                },
            },
            "signal_verdicts": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "signal": {"type": "integer"},
                        "verdict": {"type": "string",
                                    "enum": ["confirmed", "dropped"]},
                        "due_resolved": {"type": "string"},
                        "reason": {"type": "string"},
                    },
                    "required": ["signal", "verdict", "due_resolved", "reason"],
                },
            },
        },
        "required": ["decisions", "signal_verdicts"],
    }
    import time as _time

    from google.genai import errors as _gerrors  # noqa: lazy

    resp = None
    for attempt in (60, 180, 600):
        try:
            resp = client.models.generate_content(
                model=model_name,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json", response_schema=schema),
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
    open(base + ".arbiter.raw.json", "w").write(resp.text)
    raw = json.loads(resp.text)
    for d in raw.get("decisions", []):
        i = d["turn"]
        if i in verdict:
            continue  # anchors fixed even if the model disagrees
        verdict[i] = (d["owner"], "context", float(d["confidence"]))
    for i, t in enumerate(turns):
        if i not in verdict:
            verdict[i] = ("uncertain", "context", 0.0)

    conv = {"source_wav": data.get("source_wav"), "model": model_name,
            "n_gemini_labels": n_labels, "wall_clock": wall_clock,
            "segments": []}
    for i, t in enumerate(turns):
        lab, src, conf = verdict[i]
        conv["segments"].append({
            "speaker": lab, "m_start": t["m_start"], "m_end": t["m_end"],
            "text": t["text"], "decided_by": src, "confidence": conf,
            "abs_start_ms": next(
                (s.get("abs_start_ms") for s in data["segments"]
                 if round(s["m_start"], 2) == round(t["m_start"], 2)), None)})

    opath = base + ".conv.json"
    # signal disposal: model proposes, CODE disposes. A confirmed task or
    # followup stands only if every cited turn is high-confidence owner;
    # anything else demotes to review (trust gate, not prompt hope).
    lab_by_m = {}
    for i, t in enumerate(turns):
        lab_by_m[round(t["m_start"], 2)] = verdict[i]
    confirmed, review = [], []
    for d in raw.get("signal_verdicts", []):
        k = d["signal"]
        if not (0 <= k < len(proposed)):
            continue
        sig = proposed[k]
        owners = [lab_by_m.get(round(float(r), 2), ("uncertain", "", 0.0))
                  for r in sig.get("turn_refs", [])]
        high_owner = owners and all(
            o[0] == "owner" and o[2] >= 0.8 for o in owners)
        entry = {"type": sig.get("type"), "text": sig.get("text"),
                 "due_text": sig.get("due_text", ""),
                 "due_resolved": d.get("due_resolved", ""),
                 "source_turns": sig.get("turn_refs", []),
                 "reason": d.get("reason", "")}
        if d.get("verdict") == "confirmed" and (
                high_owner or sig.get("type") in ("memory", "review")):
            entry["status"] = "confirmed"
            confirmed.append(entry)
        else:
            entry["status"] = "needs_review"
            review.append(entry)
    conv["confirmed"] = confirmed
    conv["review"] = review
    json.dump(conv, open(opath, "w"), indent=1, ensure_ascii=False)

    if tags_path:
        tags = {round(s["m_start"], 2): str(s.get("owner"))
                for s in json.load(open(tags_path))["segments"]}
        tot = ok = unc = 0
        for i, t in enumerate(turns):
            truth = tags.get(round(t["m_start"], 2))
            if truth not in ("True", "False"):
                continue
            tot += 1
            lab = verdict[i][0]
            if lab in ("uncertain", "overlap"):
                unc += 1
            elif (lab == "owner") == (truth == "True"):
                ok += 1
        print(f"accuracy {ok}/{tot} = {ok / tot:.2f} "
              f"(uncertain {unc}, anchors {len(anchors)}) -> {opath}")
        print(f"KILL TEST vs 0.78 majority baseline: "
              f"{'PASS' if ok / tot > 0.78 else 'FAIL'}")
    else:
        print(f"judged {len(judged_idx)} turns ({len(anchors)} anchored) -> {opath}")


if __name__ == "__main__":
    main()
