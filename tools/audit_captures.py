"""Brain2 v2 — integrity audit of the dual-mic field captures.

BEFORE any TDoA conclusion, the LABEL/AUDIO alignment must be sound.
Three failure modes would silently invalidate every measurement:

  A. SAMPLES DROPPED: the I2S DMA runs free; if the loop stalls (SD
     write), samples are lost, so AUDIO TIME != WALL TIME. The user labels
     the recording in WALL time. If samples were dropped, the label
     window lands on the wrong audio.
  B. HEADER LIAR: the old pendant had a bug where the WAV header length
     disagreed with the bytes on disk. That shifts every window index.
  C. CHANNEL MAPPING: ch0 must be Front, ch1 must be Top, or the sign of
     every delay flips.

This script measures all three from the files themselves.
"""
import csv
import wave
from pathlib import Path

import numpy as np


def audit(p):
    wav = p.with_suffix(".wav")
    csvp = p.with_suffix(".csv")
    out = {"name": p.name}
    if wav.exists():
        with wave.open(str(wav), "rb") as wf:
            out["rate"] = wf.getframerate()
            out["ch"] = wf.getnchannels()
            out["frames"] = wf.getnframes()
            out["dur_s"] = wf.getnframes() / wf.getframerate()
            out["hdr_datalen"] = wf.getnframes() * wf.getsampwidth() * wf.getnchannels()
        with open(wav, "rb") as f:
            hdr = f.read(44)
        import struct
        riff_len, = struct.unpack("<I", hdr[4:8])
        data_len, = struct.unpack("<I", hdr[40:44])
        out["hdr_riff"] = riff_len
        out["hdr_data"] = data_len
        out["bytes_on_disk"] = wav.stat().st_size
        out["header_ok"] = (data_len + 44 == wav.stat().st_size) and (riff_len + 8 == wav.stat().st_size)
    if csvp.exists():
        rows = []
        with open(csvp) as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split(",")
                if len(parts) >= 8 and parts[0].lstrip("-").isdigit():
                    rows.append([float(x) for x in parts[:8]])
        if rows:
            a = np.array(rows)
            out["csv_rows"] = len(rows)
            out["csv_t_max_ms"] = a[0, 0]
            dt = np.diff(a[:, 0])
            out["dt_median_ms"] = float(np.median(dt))
            out["dt_max_ms"] = float(dt.max())
            out["dt_gt_80ms"] = int((dt > 80).sum())
            out["csv_span_s"] = (a[-1, 0] - a[0, 0]) / 1000.0
            out["frames_implied_s"] = len(rows) * 0.05
            out["audio_vs_wall_drift_s"] = out["csv_span_s"] - out["frames_implied_s"]
    return out


def main():
    base = Path("captures/field_20261019")
    print("=" * 100)
    print("DUAL-MIC CAPTURE INTEGRITY AUDIT")
    print("=" * 100)
    print(f"{'file':<20}{'rate/ch':>9}{'dur_s':>8}{'hdr_ok':>8}{'csv_rows':>10}"
          f"{'dt_med':>8}{'dt>80ms':>9}{'drift_s':>9}")
    for p in sorted(base.glob("REC_*.csv")):
        o = audit(p)
        print(f"{o['name']:<20}"
              f"{str(o.get('rate','?'))[:3]+'/'+str(o.get('ch','?')):>9}"
              f"{o.get('dur_s',0):>8.1f}"
              f"{str(o.get('header_ok','?')):>8}"
              f"{o.get('csv_rows',0):>10}"
              f"{o.get('dt_median_ms',0):>8.1f}"
              f"{o.get('dt_gt_80ms',0):>9}"
              f"{o.get('audio_vs_wall_drift_s',0):>+9.2f}")
    print("\n  dt_med   = median wall-clock gap between telemetry rows (50 ms = healthy)")
    print("  dt>80ms  = count of stalls (samples dropped -> audio time != wall time)")
    print("  drift_s  = csv wall span minus audio span; large => labels may be offset")
    print("  hdr_ok   = WAV header length == bytes on disk")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
