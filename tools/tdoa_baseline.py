"""Brain2 v2 — fit the TRUE microphone baseline from impulse ground truth.

WHY THIS IS THE PIVOT NUMBER
-----------------------------
The firmware assumes the two mic ports are 27.86 mm apart
(DX=10, DY=26, DZ=0), which caps the physically possible arrival delay
at 81.2 us. But the impulse measurements (broadband transients, where the
correlation peak IS the direct path) give a median of ~+147 us in
REC_0009, where the owner was speaking with the pendant worn, mouth
~15-20 cm ABOVE the top mic.

    d = tau_max * c  =>  147 us * 343 m/s = 50.4 mm

That is nearly TWICE the documented baseline. And it explains everything
else in one stroke:

  * 71% of telemetry frames sit CLAMPED at 81.2 us -> the firmware's
    search horizon (+-4 samples) covers barely half the true range, so
    the peak is pinned at the window edge instead of being measured.
  * spatial aliasing: f_alias = c / (2d) = 343 / (2*0.050) = 3.4 kHz.
    The firmware low-passes at 3.5 kHz, i.e. right AT the aliasing
    frequency for the real baseline -> grating lobes -> the correlation
    becomes a RIDGE (measured prominence 0.027-0.055) instead of a peak.
  * the "81.2 us is a clamp, not a measurement" observation is right, but
    the fix is not "log a wider window": the horizon and the bandpass
    were derived from a wrong baseline.

This script fits d from every file's impulse delays and checks it
against the per-file scenarios.

Run:  python tools/tdoa_baseline.py
"""
import sys
import wave
from pathlib import Path

import numpy as np

RATE = 48000
C = 343.0
SCENARIO = {
    "REC_0004_2517.wav": "unlabelled, pendant worn",
    "REC_0005_2531.wav": "unlabelled, pendant worn",
    "REC_0006_2535.wav": "unlabelled, pendant worn",
    "REC_0007_2542.wav": "BOX ON TABLE, other speaker only",
    "REC_0008_2548.wav": "ROOM SPEAKER, no wearer",
    "REC_0009_2554.wav": "WORN, owner speaking (mouth above top mic)",
    "REC_0010_2561.wav": "unlabelled",
}
DOC_BASELINE_MM = 27.86


def load(p):
    with wave.open(str(p), "rb") as wf:
        ch, rate, n = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        raw = wf.readframes(n)
    if ch != 2 or rate != RATE:
        return None
    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    return pcm[0::2], pcm[1::2]


def impulse_delays(front, top, thr=0.02, min_gap_s=0.4, win=0.01, k_max=32):
    n = int(win * RATE)
    out = []
    i, last = 0, -10 ** 9
    while i + n <= len(front):
        ef = float(np.max(np.abs(front[i:i + n])))
        et = float(np.max(np.abs(top[i:i + n])))
        if ef > thr and et > thr and i - last > int(min_gap_s * RATE):
            a = i
            b = i + n
            sf, st = front[a:b], top[a:b]
            lags = np.arange(-k_max, k_max + 1)
            r = np.array([np.dot(sf[k_max + k:n - k_max + k], st[k_max:n - k_max])
                          for k in lags])
            j = int(np.argmax(r))
            conf = r[j] / (np.sqrt(np.sum(sf ** 2) * np.sum(st ** 2)) + 1e-12)
            if conf > 0.5:
                d = 0.0
                if 0 < j < len(r) - 1:
                    y0, y1, y2 = r[j - 1], r[j], r[j + 1]
                    div = y0 - 2 * y1 + y2
                    if abs(div) > 1e-9:
                        dd = 0.5 * (y0 - y2) / div
                        if -0.5 <= dd <= 0.5:
                            d = dd
                out.append(((lags[j] + d) * 1e6 / RATE, conf))
                last = i
            i += n
            continue
        i += n
    return out


def main():
    base = Path("captures/field_20261019")
    print("=" * 104)
    print("TRUE BASELINE FIT FROM IMPULSE GROUND TRUTH")
    print("=" * 104)
    print(f"  documented baseline = {DOC_BASELINE_MM} mm  ->  max delay = "
          f"{DOC_BASELINE_MM / 1000 / C * 1e6:.1f} us")
    print(f"  firmware search horizon = +-4 samples = +-83.3 us, clipped to 81.2 us\n")
    print(f"{'file':<20}{'n':>4}{'med_us':>9}{'p90_us':>9}{'max_us':>9}"
          f"{'d_med_mm':>10}{'d_max_mm':>10}{'d_med/c':>9}   scenario")
    for p in sorted(base.glob("REC_*.wav")):
        d = load(p)
        if d is None:
            continue
        front, top = d
        res = impulse_delays(front, top)
        if len(res) < 3:
            print(f"{p.name:<20}{len(res):>4}   (too few impulses)")
            continue
        taus = np.array([t for t, _ in res])
        d_med = float(np.median(taus)) * 1e-6 * C * 1000
        d_max = float(taus.max()) * 1e-6 * C * 1000
        print(f"{p.name:<20}{len(res):>4}{np.median(taus):>+9.1f}"
              f"{np.percentile(taus,90):>+9.1f}{taus.max():>+9.1f}{d_med:>10.1f}{d_max:>10.1f}"
              f"{d_med / DOC_BASELINE_MM:>8.2f}x   {SCENARIO.get(p.name,'')}")
    print("\n" + "=" * 104)
    print("READING")
    print("=" * 104)
    print("  Files where the source is at pendant height (box on table, room")
    print("  speaker) should show a SMALL delay. Files where the owner speaks")
    print("  from directly above should approach the geometric maximum.")
    print("  A single baseline that explains all of them is the true one.")
    print()
    print(f"  If the true baseline is ~50 mm:")
    print(f"    * max possible delay  = {50/1000/C*1e6:.0f} us  (firmware assumes 81 us)")
    print(f"    * spatial aliasing f_alias = c/(2d) = {C/(2*0.050)/1000:.2f} kHz"
          f"  (firmware bandpasses up to 3.5 kHz -> INSIDE the aliasing band)")
    print(f"    * the +-4 sample search window covers only "
          f"{83.3/146.6*100:.0f}% of the true range -> most frames pin at the edge")
    print(f"    * a wider search is useless while the bandpass still admits grating lobes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
