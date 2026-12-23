"""Brain2 v2 — fit the TRUE mic geometry to the measured delays.

*** SUPERSEDED 2026-10-20 — DO NOT USE THE RESULT OF THIS FIT. ***
The user measured the ports with calipers (`mic_position.md`): front mic
(-15, 0) mm, top mic (0, +29) mm => baseline 32.6 mm. This script's
premise — that the measured ~+150 us owner delay is a DIRECT-PATH delay,
and therefore that the baseline must be ~50 mm — is false: the estimator
was verified unbiased (tools/tdoa_instrument.py), and 32.6 mm caps any
direct-path delay at 95.2 us. The +55-70 us owner excess is a path effect
that is still unidentified (see DESIGN.md §5). This fit traded an
unmodelled path effect for a fictitious baseline. Kept only as a record of
the wrong turn; `tools/tdoa_instrument.py` and the measured ports win.

WHY IT EXISTED
--------------
The documented geometry (DX=10 mm, DY=26 mm, baseline 27.9 mm) predicts
an owner-overhead delay of ~+76 us. The MEASURED owner delay in
REC_0009 is ~+150 us. A source overhead can NEVER exceed baseline/c, so
either the baseline is much larger than documented, or something else
is going on. The measured delays let us SOLVE for the geometry instead
of trusting a doc written for a different box.

The fit uses four independent measured points from two files with
different scenarios (owner overhead, friend in front, friend beside,
speaker at table height). A correct geometry explains all of them; a
wrong one explains none.

This is what decides the firmware: the search horizon, the bandpass
(aliasing limit) and the threshold all follow from the fitted geometry.

Run:  python tools/tdoa_fit.py
"""
import itertools
import math

C = 343.0

# measured per-turn medians (tools/tdoa_final.py, wide-search estimator)
MEASURED = [
    # label, file, turn window (s), measured lag (us), assumed source position (m)
    ("owner overhead", "REC_0009", (4.85, 16.50), 150.3, (0.00, 0.30, 0.04)),
    ("owner overhead", "REC_0009", (17.05, 25.25), 162.6, (0.00, 0.30, 0.04)),
    ("owner overhead", "REC_0009", (48.55, 52.00), 124.2, (0.00, 0.30, 0.04)),
    ("friend front", "REC_0009", (29.80, 31.65), 42.2, (0.00, 0.30, 1.20)),
    ("friend front", "REC_0009", (32.10, 34.50), 44.5, (0.00, 0.30, 1.20)),
    ("friend beside 0.4m", "REC_0009", (43.00, 44.20), 90.2, (-0.40, 0.30, 0.00)),
    ("speaker/other low", "REC_0007", (0.0, 35.0), 9.3, (0.00, 0.05, 0.40)),
]


def delay_us(src, dx_m, dy_m):
    """Exact spherical delay for a pair: top mic at origin, front at (dx,dy).

    dy_m is NEGATIVE when the front mic is below the top mic.
    """
    d_top = math.sqrt(src[0] ** 2 + src[1] ** 2 + src[2] ** 2)
    d_front = math.sqrt((src[0] - dx_m) ** 2 + (src[1] - dy_m) ** 2 + src[2] ** 2)
    return (d_front - d_top) / C * 1e6


def rms_resid(dx_m, dy_m, rows):
    res = []
    for _, _, _, meas, src in rows:
        res.append(delay_us(src, dx_m, dy_m) - meas)
    return math.sqrt(sum(r * r for r in res) / len(res)), res


def main():
    print("=" * 100)
    print("GEOMETRY FIT — solve (DX, DY) from measured delays")
    print("=" * 100)
    print("  documented: DX=+10 mm, DY=-26 mm (baseline 27.9 mm)")

    # grid search over plausible geometry
    best = None
    for dx_mm in range(-20, 21, 1):
        for dy_mm in range(-80, -19, 1):
            dx_m, dy_m = dx_mm / 1000.0, dy_mm / 1000.0
            rms, _ = rms_resid(dx_m, dy_m, MEASURED)
            if best is None or rms < best[0]:
                best = (rms, dx_mm, dy_mm)
    rms, dx_mm, dy_mm = best
    base_mm = math.hypot(dx_mm, dy_mm)
    print(f"\n  BEST FIT: DX={dx_mm:+d} mm, DY={dy_mm:+d} mm  (baseline {base_mm:.1f} mm)"
          f"   RMS residual = {rms:.1f} us")
    rms_doc, res_doc = rms_resid(0.010, -0.026, MEASURED)
    print(f"  documented geometry RMS residual = {rms_doc:.1f} us   <-- rejected" if rms_doc > 3 * rms
          else f"  documented geometry RMS residual = {rms_doc:.1f} us")

    dx_m, dy_m = dx_mm / 1000.0, dy_mm / 1000.0
    print(f"\n  {'measurement':<22}{'measured_us':>13}{'predicted_us':>14}{'residual':>10}")
    for lbl, f, win, meas, src in MEASURED:
        pred = delay_us(src, dx_m, dy_m)
        print(f"  {lbl:<22}{meas:>13.1f}{pred:>14.1f}{pred-meas:>+10.1f}")

    print(f"\n  baseline = {base_mm:.1f} mm")
    print(f"  max physical delay  = baseline/c = {base_mm/10/C*1e6:.1f} us")
    print(f"  at 48 kHz that is   = {base_mm/10/C*1e6/20.8333:.1f} SAMPLES")
    print(f"  firmware search horizon = +-4 samples = +-83.3 us  "
          f"(covers only {83.3/(base_mm/10/C*1e6)*100:.0f}% of the range)")
    print(f"  spatial aliasing f_alias = c/(2d) = {C/(2*base_mm/1000)/1000:.2f} kHz")
    print(f"  -> firmware bandpass must stay BELOW that; currently 300-3500 Hz.")

    # ---------------- owner cone spread with fitted geometry ----------------
    print("\n" + "=" * 100)
    print("OWNER CONE — delay spread across neck poses and lanyard length (fitted geometry)")
    print("=" * 100)
    NECK_ARM = 0.09
    LARYNGEAL = 0.10
    vals = []
    per_dist = {}
    for d in (0.20, 0.28, 0.36, 0.40):
        vv = []
        for flex in (-25, -10, 0, 15, 30, 45):
            for rot in (-60, -30, 0, 30, 60):
                for lat in (-30, 0, 30):
                    f = math.radians(flex)
                    r = math.radians(rot)
                    l = math.radians(lat)
                    up = LARYNGEAL * math.cos(f)
                    fwd = LARYNGEAL * math.sin(f) * 0.8
                    side = LARYNGEAL * (math.sin(r) + math.sin(l) * 0.5)
                    src = (side, d - LARYNGEAL + up, fwd)
                    vv.append(delay_us(src, dx_m, dy_m))
        per_dist[d] = (min(vv), max(vv))
        vals.extend(vv)
    for d, (lo, hi) in per_dist.items():
        print(f"   pendant->mouth {int(d*100):>3} cm : owner delay {lo:+7.1f} .. {hi:+7.1f} us"
              f"   (span {hi-lo:5.1f})")
    print(f"   ALL POSE/DISTANCE COMBINATIONS: {min(vals):+.1f} .. {max(vals):+.1f} us "
          f"(total span {max(vals)-min(vals):.1f} us)")

    # ---------------- other-source envelope ----------------
    print("\n" + "=" * 100)
    print("OTHER-SOURCE ENVELOPE (fitted geometry) — what must stay BELOW the threshold")
    print("=" * 100)
    others = []
    for lat in (0.3, 0.4, 0.6, 1.0):
        for side in (-1, 1):
            others.append((f"friend beside {lat}m {'L' if side<0 else 'R'}",
                           (side * lat, 0.30, 0.0)))
    for side in (-1, 1):
        others.append((f"friend leaning {side:+d}", (side * 0.4, 0.25, 0.05)))
    others.append(("friend front 1.2 m", (0.00, 0.30, 1.20)))
    others.append(("friend front 2.0 m", (0.00, 0.30, 2.00)))
    others.append(("phone on table", (0.00, 0.05, 0.40)))
    others.append(("room speaker 2 m", (0.00, 0.10, 2.00)))
    others.append(("below pendant (floor)", (0.00, -0.30, 0.0)))
    others.append(("wearer looking DOWN (head flexed 45deg)", (0.00, 0.20, 0.08)))
    for lbl, src in others:
        print(f"   {lbl:<44}{delay_us(src, dx_m, dy_m):+8.1f} us")

    print("\n" + "=" * 100)
    print("DECISION BANDS (fitted geometry)")
    print("=" * 100)
    owner_lo, owner_hi = min(vals), max(vals)
    oth = [delay_us(s, dx_m, dy_m) for _, s in others]
    worst = max(oth)
    print(f"   owner cone (all neck poses, 20-40 cm): {owner_lo:+.1f} .. {owner_hi:+.1f} us")
    print(f"   worst 'other' (same-height, close):    {worst:+.1f} us")
    if worst < owner_lo:
        print(f"   => CLEAN SEPARATION of {owner_lo-worst:.1f} us. "
              f"Threshold band {worst:.0f}..{owner_lo:.0f} us (use midpoint "
              f"{(worst+owner_lo)/2:.0f} us).")
    else:
        print(f"   => OVERLAP of {worst-owner_lo:.1f} us — threshold alone CANNOT separate;")
        print("      need the session-adaptive threshold (proven 95% pooled) on top.")


if __name__ == "__main__":
    main()
