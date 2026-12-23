#!/usr/bin/env python3
"""channel_experiment.py - which channel should Gemini get?

The pendant records stereo: left = FRONT mic (faces the world), right = TOP mic
(faces the wearer's mouth). Gemini takes one mono stream, so the diarization
experiment needs a decision. This drives the whole pipeline for the three
conditions of one capture and tabulates the outcome.

    # 1. build the conditions + run the free stages (Silero, sessions, merge)
    .venv\\Scripts\\python.exe tools\\channel_experiment.py captures\\field_20261021\\REC_0008_2657.wav --prepare

    # 2. check that Vertex answers (needs gcloud ADC), then transcribe (SPENDS CREDITS)
    .venv\\Scripts\\python.exe tools\\channel_experiment.py captures\\field_20261021\\REC_0008_2657.wav --check
    .venv\\Scripts\\python.exe tools\\channel_experiment.py captures\\field_20261021\\REC_0008_2657.wav --transcribe

    # 3. compare the conditions (owner/other per segment, and the TDoA witness)
    .venv\\Scripts\\python.exe tools\\channel_experiment.py captures\\field_20261021\\REC_0008_2657.wav --report

Every condition keeps the SAME timebase as the capture, so the device's TDoA
turns and any hand labels (audio seconds) still line up.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

PY = sys.executable
CONDITIONS = ("mix", "top", "front")


def run(cmd, label):
    print(f"\n$ {label}")
    r = subprocess.run(cmd, capture_output=True, text=True)
    tail = (r.stdout or "").strip().splitlines()[-3:]
    for line in tail:
        print("   " + line)
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()[-6:]
        for line in err:
            print("   ! " + line)
    return r.returncode == 0


def conditions_for(wav: Path):
    return {c: wav.with_name(f"{wav.stem}.{c}.wav") for c in CONDITIONS}


def prepare(wav: Path):
    run([PY, "tools/channel_conditions.py", str(wav)], "channel_conditions")
    for c, p in conditions_for(wav).items():
        if not p.exists():
            continue
        run([PY, "tools/silero_slice.py", str(p)], f"silero_slice [{c}]")
        run([PY, "tools/sessions.py", str(p.with_suffix("").with_suffix(".silero.json"))],
            f"sessions [{c}]")
        run([PY, "tools/merge_clips.py", str(p.with_suffix("").with_suffix(".silero.json"))],
            f"merge_clips [{c}]")


def check_vertex():
    """Does Vertex answer? Tiny call, minimal cost."""
    code = (
        "import os,sys;sys.path.insert(0,'tools');"
        "from google import genai;"
        "from google.auth import default;"
        "c,p=default(),os.environ.get('BRAIN2_GCP_PROJECT','brain2-vertex-2026');"
        "l=os.environ.get('BRAIN2_GCP_LOCATION','global');"
        "m=os.environ.get('BRAIN2_GEMINI_MODEL','gemini-3.8-flash');"
        "cl=genai.Client(vertexai=True,project=p,location=l);"
        "r=cl.models.generate_content(model=m,contents='reply with the single word: ok');"
        "print('VERTEX OK',p,l,m,'->',(r.text or '').strip()[:40])"
    )
    r = subprocess.run([PY, "-c", code], capture_output=True, text=True)
    out = (r.stdout or "").strip()
    err = (r.stderr or "").strip().splitlines()[-8:]
    for line in out.splitlines():
        print("   " + line)
    if r.returncode != 0:
        for line in err:
            print("   ! " + line)
        print("   -> fix: gcloud auth application-default login  (and set BRAIN2_GCP_PROJECT / "
              "BRAIN2_GCP_LOCATION=global in .env if the project differs)")
    return r.returncode == 0


def transcribe(wav: Path):
    for c, p in conditions_for(wav).items():
        merged = p.with_suffix("").with_suffix(".merged.wav")
        if not merged.exists():
            print(f"   [{c}] no merged file, run --prepare first")
            continue
        run([PY, "tools/gemini_ingest.py", str(merged)], f"gemini_ingest [{c}]")
        gj = merged.with_suffix("").with_suffix(".gemini.json")
        if gj.exists():
            run([PY, "tools/owner_map.py", str(gj)], f"owner_map [{c}]")
            run([PY, "tools/arbiter.py", str(gj)], f"arbiter [{c}]")


def load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def report(wav: Path):
    print(f"\n{'condition':10s} {'segs':>5s} {'speakers':>9s} {'owner segs':>11s} "
          f"{'other segs':>11s} {'uncertain':>10s}")
    for c, p in conditions_for(wav).items():
        base = p.with_suffix("").with_suffix(".merged")
        g = load(str(base) + ".gemini.json")
        om = load(str(base) + ".ownermap.json")
        if not g:
            print(f"{c:10s}   (not transcribed yet)")
            continue
        segs = g.get("segments", [])
        spk = {s.get("speaker") for s in segs}
        counts = {"owner": 0, "other": 0, "uncertain": 0}
        if om:
            for s in (om.get("segments") or om.get("ownermap") or []):
                lab = s.get("owner", "uncertain")
                counts[lab if lab in counts else "uncertain"] += 1
        else:
            counts["uncertain"] = len(segs)
        print(f"{c:10s} {len(segs):5d} {len(spk):9d} {counts['owner']:11d} "
              f"{counts['other']:11d} {counts['uncertain']:10d}")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("wav")
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--transcribe", action="store_true")
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args(argv[1:])
    wav = Path(args.wav)
    if not wav.exists():
        print(f"ERROR: {wav} not found")
        return 2
    if args.check:
        return 0 if check_vertex() else 1
    if args.prepare:
        prepare(wav)
    if args.transcribe:
        transcribe(wav)
    if args.report:
        report(wav)
    if not (args.prepare or args.transcribe or args.report):
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
