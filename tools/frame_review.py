#!/usr/bin/env python3
"""frame_review.py - turn dual-mic telemetry into an editable, per-50 ms answer key.

WHY THIS EXISTS
---------------
The firmware logs one row per 50 ms window, but two things can make row order
differ from audio position:
  * `t_ms` is WALL time (millis), not audio time, and
  * when the card cannot keep up, whole windows of audio are dropped, so the
    CSV has more rows than the WAV has windows.

This tool therefore maps every logged row to the WAV window that actually
contains it, by aligning the per-window RMS sequences (the CSV logs RMS, the
WAV has the samples). Rows whose audio never reached the card are marked
`no_audio=1` and are not labelable. No guessing, no drift.

WHAT YOU GET
------------
<base>.frames.csv         one row per 50 ms, `wrong` prefilled 0. THAT is the
                          only column you edit: 1 = the device got this frame
                          wrong.
<base>.pred_labels.txt    combined Audacity label track (OWNER + OTHER).
<base>.owner_labels.txt   OWNER only - import as its own track (colour it).
<base>.other_labels.txt   OTHER only - import as its own track.
<base>.turns.txt          turn map: start, end, pred, frames, lag p50.
<base>.spans.json         same spans, machine-readable.

Columns
    frame                  logged window index (arbitrary id)
    audio_start_s/end_s    position in the WAV - USE THESE to mark
    pred                   owner | other | none (none = no decision or no audio)
    wrong                  0/1  <-- YOU EDIT
    lag_us                 raw per-frame TDoA lag (never clipped)
    prom/conf/edge/active  device diagnostics
    thr_us, turn           the turn decision that covered this frame
    wall_ms                the device's millis clock (diagnostic only)
    splice                 1 = the audio starts with a discontinuity at this
                           point (a chunk was dropped) - distrust that frame
    no_audio               1 = this logged frame has no audio in the WAV

USAGE
    .venv\\Scripts\\python.exe tools\\frame_review.py captures\\field_20261020
    .venv\\Scripts\\python.exe tools\\frame_review.py G:\\REC_0002_2542.wav

Then, after marking:
    .venv\\Scripts\\python.exe tools\\frame_score.py <base>.frames.csv
"""
from __future__ import annotations

import csv
import json
import math
import sys
import wave
from array import array
from pathlib import Path

WIN_S = 0.050          # one window = 50 ms
WIN_SAMPLES = 2400     # at 48 kHz (per channel)
SPLICE_RATIO = 20.0    # boundary jump vs the frame's own mean |diff|
SPLICE_ABS = 0.010     # ignore tiny absolute jumps (digital silence)
MAX_DP_CELLS = 1_500_000


# --------------------------------------------------------------------------
# parsing
# --------------------------------------------------------------------------
def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def parse_telemetry(csv_path: Path):
    """Return (frames, turns, version, meta). Supports v3 (plain) and v4 (F/T)."""
    frames, turns, meta = [], [], {}
    fhdr = ["t_ms", "rms_front", "rms_top", "diff_db", "lag_us", "prom",
            "conf", "edge", "active"]
    thdr = ["start_ms", "end_ms", "frames", "lag_med_us", "lag_p25_us",
            "lag_p75_us", "prom", "owner", "thr_us"]
    version = "v3"

    with open(csv_path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith("#"):
                body = line[1:].strip()
                if body.startswith("F,"):
                    fhdr = [x.strip() for x in body.split(",")][1:]
                    version = "v4"
                elif body.startswith("T,"):
                    thdr = [x.strip() for x in body.split(",")][1:]
                elif "rate=" in body:
                    for tok in body.split():
                        if "=" in tok:
                            k, v = tok.split("=", 1)
                            meta[k] = v
                continue
            c = [x.strip() for x in line.split(",")]
            if c[0] == "F":
                frames.append(dict(zip(fhdr, c[1:])))
            elif c[0] == "T":
                turns.append(dict(zip(thdr, c[1:])))
            elif c[0].isdigit():           # v3: no type prefix
                frames.append(dict(zip(fhdr, c)))
    return frames, turns, version, meta


# --------------------------------------------------------------------------
# WAV: per-window RMS + boundary discontinuities
# --------------------------------------------------------------------------
def read_wav_windows(wav_path: Path):
    with wave.open(str(wav_path), "rb") as w:
        ch = w.getnchannels()
        sr = w.getframerate()
        n = w.getnframes()
        raw = w.readframes(n)
    x = array("h")
    x.frombytes(raw)
    if ch > 1:
        x = x[0::ch]                     # front mic = left channel
    win = int(round(WIN_S * sr))
    nwin = len(x) // win
    rms, splices = [], [0] * nwin
    for i in range(nwin):
        seg = x[i * win:(i + 1) * win]
        rms.append((sum(v * v for v in seg) / max(1, len(seg))) ** 0.5 / 32768.0)
        if i:
            local = sum(abs(seg[j] - seg[j - 1]) for j in range(1, len(seg)))
            local = local / max(1, len(seg) - 1) / 32768.0
            jump = abs(seg[0] - x[i * win - 1]) / 32768.0
            if jump > SPLICE_ABS and jump > SPLICE_RATIO * local:
                splices[i] = 1
    return sr, nwin, rms, splices


# --------------------------------------------------------------------------
# alignment: which WAV window does each logged frame belong to?
# --------------------------------------------------------------------------
def align_frames(csv_rms, wav_rms, del_cost=0.25):
    """Monotone alignment allowing a logged frame to have no audio.

    Both sequences are z-scored log RMS, so the cost is amplitude-independent.
    Returns (mapping, lost, aligned). mapping[i] = wav window index or None;
    aligned is False when the sequences were too large to align, in which case
    only the overlap is mapped (audio times after the first loss may drift).
    """
    n, m = len(csv_rms), len(wav_rms)
    if n == m:
        return list(range(n)), 0, True
    if n < m or n * m > MAX_DP_CELLS:
        # cannot align safely: keep the overlap, flag the rest
        return [i if i < m else None for i in range(n)], max(0, n - m), False

    lc = [math.log(max(v, 1e-6)) for v in csv_rms]
    lw = [math.log(max(v, 1e-6)) for v in wav_rms]
    mc = sum(lc) / n
    mw = sum(lw) / m
    sc = (sum((v - mc) ** 2 for v in lc) / n) ** 0.5 or 1.0
    sw = (sum((v - mw) ** 2 for v in lw) / m) ** 0.5 or 1.0
    lc = [(v - mc) / sc for v in lc]
    lw = [(v - mw) / sw for v in lw]

    INF = float("inf")
    dp = [[INF] * (m + 1) for _ in range(n + 1)]
    back = [[0] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] + del_cost
        back[i][0] = 1                    # delete
    for i in range(1, n + 1):
        lci = lc[i - 1]
        row, prev = dp[i], dp[i - 1]
        for j in range(1, m + 1):
            match = prev[j - 1] + (lci - lw[j - 1]) ** 2
            delete = row[j - 1] + del_cost
            if match <= delete:
                row[j] = match
                back[i][j] = 0
            else:
                row[j] = delete
                back[i][j] = 1
    mapping = [None] * n
    i, j = n, m
    while i > 0:
        if j > 0 and back[i][j] == 0:
            mapping[i - 1] = j - 1
            i -= 1
            j -= 1
        else:
            i -= 1                        # this logged frame has no audio
    return mapping, sum(1 for v in mapping if v is None), True


# --------------------------------------------------------------------------
# turn -> frame mapping
# --------------------------------------------------------------------------
def map_turns(frames, turns, version):
    n = len(frames)
    pred = ["none"] * n
    thr = [None] * n
    turn_id = [None] * n

    if version == "v3":
        for i, fr in enumerate(frames):
            pred[i] = "owner" if int(_num(fr.get("owner"), 0)) else "other"
        return pred, thr, turn_id

    wall = [int(_num(fr.get("t_ms"), 0)) for fr in frames]
    for ti, t in enumerate(turns, start=1):
        if "a_start_ms" in t and t.get("a_start_ms"):
            # a_start/a_end are audio positions: start of the first frame and
            # end of the last active frame, so the last index is a_end/50 - 1.
            i0 = int(round(_num(t["a_start_ms"]) / (WIN_S * 1000)))
            i1 = int(round(_num(t["a_end_ms"]) / (WIN_S * 1000))) - 1
        else:
            sw, ew = _num(t.get("start_ms")), _num(t.get("end_ms"))
            i0 = min(range(n), key=lambda i: abs(wall[i] - sw))
            i1 = min(range(n), key=lambda i: abs(wall[i] - ew))
        if i1 < i0:
            i0, i1 = i1, i0
        i0, i1 = max(0, i0), min(n - 1, i1)
        owner = int(_num(t.get("owner"), 0))
        label = "owner" if owner else "other"
        for i in range(i0, i1 + 1):
            # the turn verdict covers its SPEECH frames, not the pauses inside
            if int(_num(frames[i].get("active"), 1)) != 1:
                continue
            pred[i] = label
            thr[i] = _num(t.get("thr_us"), 0.0)
            turn_id[i] = ti
    return pred, thr, turn_id


# --------------------------------------------------------------------------
# output
# --------------------------------------------------------------------------
def audio_spans(rows):
    """Merge consecutive decided rows into spans of AUDIO time.

    Row index is not audio time once windows have been lost, so this walks the
    `audio_start_s`/`audio_end_s` columns and breaks a span whenever the audio
    is not contiguous.
    """
    out, cur = [], None
    for r in rows:
        if r["pred"] == "none" or r["audio_start_s"] == "":
            if cur:
                out.append(cur)
                cur = None
            continue
        s, e = float(r["audio_start_s"]), float(r["audio_end_s"])
        if cur and r["pred"] == cur[2] and abs(s - cur[1]) < 1e-6:
            cur = (cur[0], e, cur[2])
        else:
            if cur:
                out.append(cur)
            cur = (s, e, r["pred"])
    if cur:
        out.append(cur)
    return out


def has_hand_marks(path: Path) -> bool:
    """True if an existing frames key already contains hand marks.

    The review tool must never silently overwrite a marked key - that is how
    a marking session gets destroyed (it happened once on 2026-10-21).
    """
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            r = csv.reader(f)
            hdr = [x.strip() for x in next(r)]
            if "wrong" not in hdr:
                return False
            i = hdr.index("wrong")
            for line in r:
                if len(line) > i and line[i].strip() not in ("", "0"):
                    return True
    except Exception:
        return False
    return False


def write_outputs(base, frames, pred, thr, turn_id, mapping, splices,
                  wav_s, meta):
    cols = ["frame", "audio_start_s", "audio_end_s", "pred", "wrong",
            "lag_us", "prom", "conf", "edge", "active", "thr_us", "turn",
            "wall_ms", "splice", "no_audio"]
    rows = []
    for i, fr in enumerate(frames):
        j = mapping[i]
        no_audio = 1 if j is None else 0
        if j is None:
            a0 = a1 = ""
            p = "none"
        else:
            a0 = f"{j * WIN_S:.3f}"
            a1 = f"{(j + 1) * WIN_S:.3f}"
            p = pred[i]
        rows.append({
            "frame": i,
            "audio_start_s": a0, "audio_end_s": a1, "pred": p, "wrong": 0,
            "lag_us": fr.get("lag_raw_us", fr.get("lag_us", "")),
            "prom": fr.get("prom", ""), "conf": fr.get("conf", ""),
            "edge": fr.get("edge", ""), "active": fr.get("active", ""),
            "thr_us": "" if (thr[i] is None or j is None) else f"{thr[i]:.1f}",
            "turn": "" if turn_id[i] is None else turn_id[i],
            "wall_ms": fr.get("t_ms", ""),
            "splice": splices[j] if j is not None else 0,
            "no_audio": no_audio,
        })
    out_csv = base.with_suffix(".frames.csv")
    if has_hand_marks(out_csv):
        out_csv = base.with_suffix(".frames.v2.csv")
        print(f"  !! {base.name}.frames.csv already contains hand marks - "
              f"writing {out_csv.name} instead (marks are never overwritten)")
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        f.write(",".join(cols) + "\n")
        for r in rows:
            f.write(",".join(str(r[c]) for c in cols) + "\n")

    lab = base.with_suffix(".pred_labels.txt")
    with open(lab, "w", encoding="utf-8") as f:
        for a, b, name in audio_spans(rows):
            f.write(f"{a:.3f}\t{b:.3f}\t{name.upper()}\n")

    # One file per class: Audacity imports each as its own label track, so
    # OWNER and OTHER can be coloured separately. The combined track above is
    # still there for a single import.
    for cls in ("owner", "other"):
        fn = base.with_name(base.name + f".{cls}_labels.txt")
        with open(fn, "w", encoding="utf-8") as f:
            for a, b, name in audio_spans(rows):
                if name == cls:
                    f.write(f"{a:.3f}\t{b:.3f}\t{name.upper()}\n")

    # Human-readable turn map: jump straight to a turn instead of hunting for
    # a label on the timeline.
    turns = {}
    for r in rows:
        t = r["turn"]
        if not t:
            continue
        d = turns.setdefault(t, {"start": None, "end": None, "pred": "none",
                                 "n": 0, "lag": []})
        if r["audio_start_s"]:
            s, e = float(r["audio_start_s"]), float(r["audio_end_s"])
            d["start"] = s if d["start"] is None else min(d["start"], s)
            d["end"] = e if d["end"] is None else max(d["end"], e)
            d["n"] += 1
        if r["pred"] != "none" and d["pred"] == "none":
            d["pred"] = r["pred"]
        if r["lag_us"] not in ("", None):
            d["lag"].append(float(r["lag_us"]))
    tt = base.with_name(base.name + ".turns.txt")
    with open(tt, "w", encoding="utf-8") as f:
        f.write("turn\tstart_s\tend_s\tpred\tframes\tlag_p50_us\n")
        for t, d in sorted(turns.items(), key=lambda kv: (kv[1]["start"] or 0)):
            lags = sorted(d["lag"])
            med = lags[len(lags) // 2] if lags else float("nan")
            f.write(f"{t}\t{d['start'] or 0:.2f}\t{d['end'] or 0:.2f}\t"
                    f"{d['pred']}\t{d['n']}\t{med:.1f}\n")

    with open(base.with_suffix(".spans.json"), "w", encoding="utf-8") as f:
        json.dump({"wav": str(base.with_suffix(".wav")), "win_s": WIN_S,
                   "audio_s": wav_s, "meta": meta,
                   "spans": [{"start": a, "end": b, "label": n}
                             for a, b, n in audio_spans(rows)]}, f, indent=1)

    decided = sum(1 for r in rows if r["pred"] != "none")
    no_audio = sum(r["no_audio"] for r in rows)
    owner = sum(1 for r in rows if r["pred"] == "owner")
    turns = len({r["turn"] for r in rows if r["turn"] != ""})
    print(f"  {out_csv.name}: {len(rows)} frames, decided {decided} "
          f"({100.0 * decided / max(1, len(rows)):.0f}%), owner {owner}, "
          f"turns {turns}")
    if no_audio:
        print(f"  !! {no_audio} logged frames ({no_audio * WIN_S:.2f}s) have "
              f"NO AUDIO in the WAV - marked no_audio=1, not labelable")
    if wav_s:
        print(f"  WAV {wav_s:.2f}s; splices {sum(splices)}")
    print(f"  label track: {lab.name}"
          f"  (+ {base.name}.owner_labels.txt / .other_labels.txt, {tt.name})")


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    targets = []
    for arg in argv[1:]:
        p = Path(arg)
        if p.is_dir():
            targets += sorted(p.glob("*.csv"))
            targets += sorted(p.glob("*.wav"))
        else:
            targets.append(p)

    bases = []
    for p in targets:
        if p.suffix.lower() in (".wav", ".csv"):
            if p.name.endswith(".frames.csv"):
                continue
            b = p.with_suffix("")
            if b not in bases:
                bases.append(b)

    for base in bases:
        csv_path, wav_path = base.with_suffix(".csv"), base.with_suffix(".wav")
        if not csv_path.exists() or not wav_path.exists():
            continue
        print(f"{base.name}:")
        frames, turns, version, meta = parse_telemetry(csv_path)
        if not frames:
            print("  no frame rows")
            continue
        pred, thr, turn_id = map_turns(frames, turns, version)
        csv_rms = [(_num(f.get("rms_front")) + _num(f.get("rms_top"))) / 2
                   for f in frames]
        sr, nwin, wav_rms, splices = read_wav_windows(wav_path)
        mapping, lost, aligned = align_frames(csv_rms, wav_rms)
        if lost:
            print(f"  alignment: {len(frames)} logged rows -> {nwin} WAV "
                  f"windows, {lost} lost")
        if not aligned:
            print("  !! alignment skipped (file too large for the matcher): "
                  "audio times after the first loss may drift by one window")
        write_outputs(base, frames, pred, thr, turn_id, mapping, splices,
                      nwin * WIN_S, meta)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
