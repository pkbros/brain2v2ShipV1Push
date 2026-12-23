"""Brain2 v2 — the CONE model: what can a 2-mic pendant actually resolve?

*** GEOMETRY SUPERSEDED 2026-10-20 — this script still uses the OLD
assumed ports (front mic 10 mm to the wearer's RIGHT, 26 mm below the
top mic). The measured ports are front mic (-15, 0) mm and top mic
(0, +29) mm, i.e. 15 mm to the wearer's LEFT and 29 mm below, which
FLIPS the ambiguous side. The anatomy/neck-ROM part of this script is
still valid; for the authoritative delay table use
`tools/tdoa_instrument.py` (PART B), and read
`firmware/dual_mic_rec_v4/DESIGN.md` §2/§4. ***

THE USER'S HYPOTHESIS (to be checked, not assumed)
--------------------------------------------------
"Both mics are not vertically aligned (the front mic is 10 mm to the
side), so there is only ONE dimension we can precisely measure. The
measurable direction is the vertical line in front of the user; sources
to the left, right, or straight ahead are at equal distance to both
mics and are therefore indistinguishable. Only the TOP is worth
measuring; the BOTTOM can be called other. There is an inverted cone
above the pendant that contains every position the owner's mouth can
reach (the neck limits head movement), and a nearby person standing
beside the wearer falls OUTSIDE that cone."

WHAT THIS TOOL DOES
-------------------
1. Recomputes the delay field of a 2-mic pair from first principles
   (spherical wavefronts, not the flat "far-field projection" table in
   the old context doc, which is wrong for a 15-20 cm near-field source).
2. Builds the CONE from real neck anatomy: the mouth cannot travel far
   because the head sits on a short neck, so the reachable mouth region
   is a small solid angle above the pendant.
3. Tests the hypothesis honestly:
      - can the geometry resolve LEFT vs RIGHT vs FRONT?
      - does a same-height person standing beside the wearer fall
        outside the cone?
      - what does the 10 mm lateral offset actually do to the delay
        field, and does removing it (DX = 0) help or hurt?
4. Reports the delay separation that the CONE buys, and the range of
   owner delays expected across neck poses, so the firmware threshold
   can be set with headroom for lanyard length / neck thickness.

Run:  python tools/tdoa_cone.py
"""
import math

C = 343.0            # m/s
RATE = 48000         # Hz (device sample rate)


# ---------------------------------------------------------------------
# 1. Delay field of a 2-mic pair
# ---------------------------------------------------------------------
def mic_positions(dx_mm, dy_mm, dz_mm=0.0):
    """Top mic at origin, front mic offset. X = wearer's right, Y = up."""
    return {"top": (0.0, 0.0, 0.0),
            "front": (dx_mm / 1000.0, dy_mm / 1000.0, dz_mm / 1000.0)}


def delay_us(src, top, front):
    """Arrival-time difference (us) of a POINT source at src (m).

    Exact spherical geometry: tau = (d_front - d_top) / c. This is the
    near-field truth; the far-field planar approximation
    (tau = B . u / c) is only valid for sources far compared with the
    baseline, and the owner's mouth at 15-20 cm is NOT far compared with
    a 28-80 mm baseline.
    """
    dt = math.dist(src, top)
    df = math.dist(src, front)
    return (df - dt) / C * 1e6


def far_field_us(src, top, front):
    """The planar approximation, for comparison."""
    b = (top[0] - front[0], top[1] - front[1], top[2] - front[2])
    r = math.sqrt(src[0] ** 2 + src[1] ** 2 + src[2] ** 2)
    if r < 1e-9:
        return 0.0
    u = (src[0] / r, src[1] / r, src[2] / r)
    dot = b[0] * u[0] + b[1] * u[1] + b[2] * u[2]
    return dot / C * 1e6


# ---------------------------------------------------------------------
# 2. Where can the mouth actually be?
# ---------------------------------------------------------------------
# Normative cervical ROM (peer-reviewed; JTSS 2023 large cohort, and
# AAOS reference ranges):
#   flexion  ~58 deg (34-78)      extension ~59 deg (25-82)
#   lateral flexion ~42 deg/side  rotation ~71 deg/side
# Neck length fixes how far the mouth TRANSLATES when the head moves.
#
# Pendant-to-mouth distance: user reports 28-36 cm today (lanyard
# dependent). We use 20-40 cm as the working range.
MOUTH_NOMINAL_UP = 0.30      # m above the pendant (30 cm)
MOUTH_NOMINAL_FWD = 0.04     # m in front of the pendant
NECK_MOUTH_ARM = 0.09        # m: mouth pivot radius from the atlanto-occipital joint
LARYNGEAL = 0.10             # m: vertical rise of the mouth above the neck base


def mouth_positions(pendant_mouth_dist=MOUTH_NOMINAL_UP, poses=None):
    """Reachable mouth positions given neck poses.

    The neck base sits at the pendant's height; the head can rotate
    about it. We model the head as a segment of length LARYNGEAL whose
    tip (the mouth) can swing within the cervical ROM limits. Tilting
    the head moves the mouth on a sphere of radius LARYNGEAL about the
    neck base, so:
      - flexion/extension swing the mouth FORWARD/BACK (changes its
        horizontal offset from the pendant, and lowers it)
      - rotation swings the mouth SIDEWAYS (changes the lateral offset)
      - lateral flexion also swings sideways
    """
    if poses is None:
        poses = []
        for flex in (-25, -10, 0, 15, 30, 45):        # extension..flexion
            for rot in (-60, -30, 0, 30, 60):           # yaw
                for lat in (-30, 0, 30):                # side bend
                    poses.append((flex, rot, lat))
    out = []
    for flex, rot, lat in poses:
        # head direction after flexion (chin down = mouth moves forward+down)
        f = math.radians(flex)
        # mouth height above neck base shrinks with flexion
        up = LARYNGEAL * math.cos(f)
        fwd = LARYNGEAL * math.sin(f) * 0.8
        # rotation + lateral flexion swing the mouth sideways
        r = math.radians(rot)
        l = math.radians(lat)
        side = LARYNGEAL * (math.sin(r) + math.sin(l) * 0.5)
        out.append((side, pendant_mouth_dist - LARYNGEAL + up, fwd))
    return out


def cone_geometry(pendant_mouth_dist=MOUTH_NOMINAL_UP, poses=None):
    """Solid angle / radius of the reachable mouth region."""
    pts = mouth_positions(pendant_mouth_dist, poses)
    ys = [p[1] for p in pts]
    xs = [p[0] for p in pts]
    zs = [p[2] for p in pts]
    return dict(
        x_range=(min(xs), max(xs)),
        y_range=(min(ys), max(ys)),
        z_range=(min(zs), max(zs)),
        n=len(pts),
    )


# ---------------------------------------------------------------------
# 3. Other humans
# ---------------------------------------------------------------------
def other_person_positions():
    """Same-height people in the wearer's world.

    Wearer's mouth is ~30 cm above the pendant. A same-height person's
    mouth is at a similar HEIGHT but further away horizontally, so their
    elevation angle (as seen from the pendant) is much shallower.
    """
    out = []
    # friend standing beside at 0.6 m, 1.0 m lateral, same mouth height
    for lat in (0.3, 0.6, 1.0):
        for side in (-1, 1):
            out.append((f"friend_beside_{lat}m_{'L' if side < 0 else 'R'}",
                        (side * lat, 0.30, 0.0)))
    # friend leaning in over the shoulder from 0.4 m
    for side in (-1, 1):
        out.append((f"friend_lean_{'L' if side < 0 else 'R'}", (side * 0.4, 0.25, 0.05)))
    # friend directly in front, 1.2 m
    out.append(("friend_front_1.2m", (0.0, 0.30, 1.2)))
    # phone / speaker on a table in front
    out.append(("speaker_table", (0.0, 0.05, 0.4)))
    # room speaker 2 m in front, lower
    out.append(("room_speaker_2m", (0.0, 0.10, 2.0)))
    # sound from directly below (floor, other side of the body)
    out.append(("below_floor", (0.0, -0.30, 0.0)))
    return out


def main():
    print("=" * 100)
    print("THE CONE MODEL — what a 2-mic pendant can and cannot resolve")
    print("=" * 100)

    # ---------------- geometry comparison ----------------
    print("\n1) THE 10 mm LATERAL OFFSET — does it matter?")
    print("   (top mic at origin; front mic below it. X = wearer's right.)")
    print(f"   {'config':<28}{'baseline_mm':>12}{'owner_overhead_us':>20}{'friend_right_us':>17}")
    for name, dx, dy in (("documented (DX=10,DY=26)", 10.0, -26.0),
                         ("vertically aligned (DX=0,DY=26)", 0.0, -26.0),
                         ("vertically aligned (DX=0,DY=40)", 0.0, -40.0),
                         ("documented (DX=10,DY=40)", 10.0, -40.0)):
        m = mic_positions(dx, dy)
        base_mm = math.dist(m["top"], m["front"]) * 1000
        owner = delay_us((0.0, 0.30, 0.04), m["top"], m["front"])
        fr = delay_us((0.6, 0.30, 0.0), m["top"], m["front"])
        print(f"   {name:<28}{base_mm:>12.1f}{owner:>20.1f}{fr:>17.1f}")
    print("\n   Far-field vs near-field (owner mouth 30 cm above, baseline 28 mm):")
    m = mic_positions(10.0, -26.0)
    for lbl, s in (("owner mouth overhead (0,0.30,0.04)", (0.0, 0.30, 0.04)),
                   ("friend right 0.6 m", (0.6, 0.30, 0.0)),
                   ("friend left 0.6 m", (-0.6, 0.30, 0.0)),
                   ("friend front 1.2 m", (0.0, 0.30, 1.2)),
                   ("speaker on table", (0.0, 0.05, 0.4))):
        print(f"     {lbl:<34} exact {delay_us(s, m['top'], m['front']):+8.1f} us   "
              f"far-field {far_field_us(s, m['top'], m['front']):+8.1f} us")

    # ---------------- the cone ----------------
    print("\n2) THE CONE — reachable mouth region (cervical ROM limits applied)")
    for d in (0.20, 0.28, 0.36, 0.40):
        g = cone_geometry(d)
        print(f"   pendant->mouth {int(d*100):>3} cm:  x {g['x_range'][0]*100:+.0f}..{g['x_range'][1]*100:+.0f} cm"
              f"   y {g['y_range'][0]*100:+.0f}..{g['y_range'][1]*100:+.0f} cm"
              f"   z {g['z_range'][0]*100:+.0f}..{g['z_range'][1]*100:+.0f} cm")

    # ---------------- resolution test ----------------
    print("\n3) RESOLUTION TEST — are LEFT / RIGHT / FRONT separable?")
    for name, dx, dy in (("DX=10 (as built)", 10.0, -26.0),
                         ("DX=0  (vertically aligned)", 0.0, -26.0)):
        m = mic_positions(dx, dy)
        print(f"\n   --- {name} ---")
        rows = []
        for lbl, s in other_person_positions():
            rows.append((lbl, delay_us(s, m["top"], m["front"])))
        for lbl, v in rows:
            print(f"     {lbl:<24} {v:+8.1f} us")
        # owner cone range
        own = [delay_us(p, m["top"], m["front"])
               for p in mouth_positions(0.30)]
        print(f"     {'OWNER (all neck poses)':<24} {min(own):+8.1f} .. {max(own):+8.1f} us"
              f"   (span {max(own)-min(own):.1f})")
        fr = [v for lbl, v in rows if lbl.startswith("friend_beside")]
        frmax = max(fr)
        print(f"     worst-case friend-beside {frmax:+.1f} us  ->  "
              f"overlap with owner cone: {'YES (threshold alone CANNOT separate)' if frmax > min(own) else 'no'}")

    # ---------------- the decisive number ----------------
    print("\n4) HEADROOM — owner delay spread across neck poses & lanyard length")
    for name, dx, dy in (("DX=10 (as built)", 10.0, -26.0),
                         ("DX=0  (vertically aligned)", 0.0, -26.0)):
        m = mic_positions(dx, dy)
        allv = []
        for d in (0.20, 0.28, 0.36, 0.40):
            for p in mouth_positions(d):
                allv.append(delay_us(p, m["top"], m["front"]))
        allv = np.array(allv)
        print(f"   {name:<28} owner delay {allv.min():+7.1f} .. {allv.max():+7.1f} us "
              f"(span {allv.max()-allv.min():5.1f} us)")
    print("\n   => the firmware threshold must sit ABOVE the owner minimum and BELOW")
    print("      the worst 'other' maximum, with margin for that span.")


if __name__ == "__main__":
    import numpy as np
    main()
