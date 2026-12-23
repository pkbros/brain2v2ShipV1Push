# -*- coding: utf-8 -*-
"""
Hybrid deterministic router for brain2_pendant.kicad_pcb.

Strategy
--------
1. Build a 0.1 mm obstacle grid from every pad (including unconnected pads and
   NPTH holes) plus J2's F.Cu keepout zones and the board edge.
2. Pre-route only the ultra-tight local connections (0.5 mm pitch QFN / EPAD
   fanouts, USB-C shield grounding, microphone GND rings).  Every pre-routed
   track and via is marked back onto the grid so A* can never cross it.
3. A 0.1 mm two-layer A* router (r_cells = 3, r_via = 4) routes all remaining
   terminals, growing a tree per net.
4. B.Cu GND zone is refilled and the board is saved.

Run after build_pcb.py:
    D:\\APPS\\bin\\python.exe -B route_pcb.py
Set environment variable PREONLY=1 to stop after the pre-routes (debug DRC).
"""
import os
import math
import heapq
import pcbnew
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_PATH = os.path.join(HERE, "brain2_pendant.kicad_pcb")
MM = pcbnew.FromMM
TOMM = pcbnew.ToMM

board = pcbnew.LoadBoard(BOARD_PATH)
nets = {n.GetNetname(): n for n in board.GetNetInfo().NetsByName().values() if n.GetNetname()}
CODE = {name: nets[name].GetNetCode() for name in nets}
F, B = pcbnew.F_Cu, pcbnew.B_Cu

# ---------------------------------------------------------------------------
# Grid
# ---------------------------------------------------------------------------
STEP = 0.1
NX, NY = 401, 501          # 0..40 mm, 0..50 mm at 0.1 mm
CELLS = NX * NY
PAD_EXPAND = 0.225         # track half width 0.075 + clearance 0.15
TRACK_MARK_R = 0.3         # r_cells = 3
VIA_MARK_R = 0.5           # via radius 0.225 + track half 0.075 + clearance 0.15 = 0.45 -> round up
VIA_CHECK_R = 2            # extra cells (beyond PAD_EXPAND) for via feasibility
VIA_COST = 40.0            # ~0.4 mm of track equivalent
WIDTH = 0.15

owner = np.full((2, NY, NX), -1, dtype=np.int16)   # -1 free, -2 hard, >=0 net code

def gi(v):
    return int(round(v / STEP))

def gm(i):
    return i * STEP

def dec(s):
    return s // CELLS, (s % CELLS) // NX, s % NX

def enc(L, iy, ix):
    return L * CELLS + iy * NX + ix

def mark_rect(L, x0, y0, x1, y1, code, expand=0.0):
    ix0 = max(0, int(math.floor((x0 - expand) / STEP)))
    ix1 = min(NX - 1, int(math.ceil((x1 + expand) / STEP)))
    iy0 = max(0, int(math.floor((y0 - expand) / STEP)))
    iy1 = min(NY - 1, int(math.ceil((y1 + expand) / STEP)))
    sub = owner[L, iy0:iy1 + 1, ix0:ix1 + 1]
    conflict = (sub != -1) & (sub != code)
    sub[...] = np.where(conflict, -2, code)

def mark_disc(L, cx, cy, radius, code):
    r = int(math.ceil(radius / STEP))
    gx, gy = gi(cx), gi(cy)
    ix0, ix1 = max(0, gx - r), min(NX - 1, gx + r)
    iy0, iy1 = max(0, gy - r), min(NY - 1, gy + r)
    ys, xs = np.mgrid[iy0:iy1 + 1, ix0:ix1 + 1]
    mask = ((xs * STEP - cx) ** 2 + (ys * STEP - cy) ** 2) <= radius ** 2
    sub = owner[L, iy0:iy1 + 1, ix0:ix1 + 1]
    conflict = mask & (sub != -1) & (sub != code)
    place = mask & ((sub == -1) | (sub == code))
    sub[conflict] = -2
    sub[place] = code

def mark_line(L, x1, y1, x2, y2, code, radius=TRACK_MARK_R):
    dist = math.hypot(x2 - x1, y2 - y1)
    n = max(1, int(math.ceil(dist / (STEP * 0.5))))
    for k in range(n + 1):
        t = k / n
        mark_disc(L, x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, radius, code)

# ---------------------------------------------------------------------------
# Obstacles: edge, all pads, J2 keepouts
# ---------------------------------------------------------------------------
owner[:, :3, :] = -2
owner[:, NY - 3:, :] = -2
owner[:, :, :3] = -2
owner[:, :, NX - 3:] = -2

PADS = []   # (ref, num, netname, code, x, y, layers, key)
for fp in board.GetFootprints():
    ref = fp.GetReference()
    for p in fp.Pads():
        pos = p.GetPosition()
        x, y = TOMM(pos.x), TOMM(pos.y)
        bb = p.GetBoundingBox()
        x0, y0 = TOMM(bb.GetX()), TOMM(bb.GetY())
        x1, y1 = x0 + TOMM(bb.GetWidth()), y0 + TOMM(bb.GetHeight())
        code = p.GetNetCode()
        name = p.GetNetname() or ""
        layers = [i for i, l in enumerate((F, B)) if p.IsOnLayer(l)]
        key = (ref, p.GetNumber(), round(x, 3), round(y, 3))
        drill = TOMM(max(p.GetDrillSize().x, p.GetDrillSize().y))
        PADS.append((ref, p.GetNumber(), name, code, x, y, layers, key, drill))
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
            mark_rect(0, x0, y0, x1, y1, -2, 0.15)
            mark_rect(1, x0, y0, x1, y1, -2, 0.15)
        else:
            c = code if code > 0 else -2
            for L in layers:
                mark_rect(L, x0, y0, x1, y1, c, PAD_EXPAND)

# J2 footprint keepout zones on F.Cu
for fp in board.GetFootprints():
    if fp.GetReference() != "J2":
        continue
    for z in fp.Zones():
        if z.GetLayer() != F:
            continue
        bb = z.GetBoundingBox()
        mark_rect(0, TOMM(bb.GetX()), TOMM(bb.GetY()),
                  TOMM(bb.GetX()) + TOMM(bb.GetWidth()),
                  TOMM(bb.GetY()) + TOMM(bb.GetHeight()), -2, 0.15)

# Cells where a drill is not allowed (all existing holes + clearance).
NOVIA = np.zeros((NY, NX), dtype=bool)

def mark_hole(x, y, drill):
    radius = drill / 2.0 + 0.125 + 0.20 + 0.05   # drill + via drill + hole clearance + margin
    r = int(math.ceil(radius / STEP))
    gx, gy = gi(x), gi(y)
    ix0, ix1 = max(0, gx - r), min(NX - 1, gx + r)
    iy0, iy1 = max(0, gy - r), min(NY - 1, gy + r)
    ys, xs = np.mgrid[iy0:iy1 + 1, ix0:ix1 + 1]
    mask = ((xs * STEP - x) ** 2 + (ys * STEP - y) ** 2) <= radius ** 2
    NOVIA[iy0:iy1 + 1, ix0:ix1 + 1] |= mask

for rec in PADS:
    if rec[8]:
        mark_hole(rec[4], rec[5], rec[8])

# ---------------------------------------------------------------------------
# Terminals (positions may be extended by escape stubs below)
# ---------------------------------------------------------------------------
terms = {name: [] for name in nets}
for ref, num, name, code, x, y, layers, key, _drill in PADS:
    if code <= 0:
        continue
    ix, iy = gi(x), gi(y)
    states = [enc(L, iy, ix) for L in layers]
    terms[name].append(dict(key=key, name=name, x=x, y=y, layers=layers,
                            states=states, L=layers[0], ix=ix, iy=iy))
TERM_BY_KEY = {t["key"]: t for ts in terms.values() for t in ts}

# ---------------------------------------------------------------------------
# Track / via emission (with obstacle marking)
# ---------------------------------------------------------------------------
done = {name: set() for name in nets}

def add_track(x1, y1, x2, y2, L, netname, width=WIDTH, mark=True):
    if abs(x1 - x2) < 1e-5 and abs(y1 - y2) < 1e-5:
        return
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(pcbnew.VECTOR2I(MM(x1), MM(y1)))
    t.SetEnd(pcbnew.VECTOR2I(MM(x2), MM(y2)))
    t.SetWidth(MM(width))
    t.SetLayer(F if L == 0 else B)
    t.SetNet(nets[netname])
    board.Add(t)
    if mark:
        mark_line(L, x1, y1, x2, y2, CODE[netname])

def add_via(x, y, netname, dia=0.45, drill=0.25, mark=True):
    v = pcbnew.PCB_VIA(board)
    v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
    v.SetWidth(MM(dia))
    v.SetDrill(MM(drill))
    v.SetNet(nets[netname])
    board.Add(v)
    if mark:
        mark_disc(0, x, y, VIA_MARK_R, CODE[netname])
        mark_disc(1, x, y, VIA_MARK_R, CODE[netname])
        mark_hole(x, y, drill)

def fix_transitions(seq):
    """Every layer change must happen at one exact (x, y)."""
    out = []
    for p in seq:
        if out and out[-1][0] != p[0] and (abs(out[-1][1] - p[1]) > 1e-9 or abs(out[-1][2] - p[2]) > 1e-9):
            out.append((out[-1][0], p[1], p[2]))
        out.append(p)
    return out

def emit_poly(netname, pts, width=WIDTH):
    """pts: list of (L, x, y). Inserts vias on layer changes."""
    # remove duplicates
    seq = []
    for p in pts:
        if seq and seq[-1][0] == p[0] and abs(seq[-1][1] - p[1]) < 1e-6 and abs(seq[-1][2] - p[2]) < 1e-6:
            continue
        seq.append(p)
    seq = fix_transitions(seq)
    for i in range(len(seq) - 1):
        l1, x1, y1 = seq[i]
        l2, x2, y2 = seq[i + 1]
        if l1 != l2:
            if abs(x1 - x2) > 1e-5 or abs(y1 - y2) > 1e-5:
                raise RuntimeError("layer change not co-located in %s" % netname)
            add_via(x1, y1, netname)
        else:
            add_track(x1, y1, x2, y2, l1, netname, width)

def compress(seq):
    out = []
    for p in seq:
        if out and p[0] == out[-1][0] and abs(p[1] - out[-1][1]) < 1e-6 and abs(p[2] - out[-1][2]) < 1e-6:
            continue
        out.append(p)
    changed = True
    while changed:
        changed = False
        i = 1
        while i < len(out) - 1:
            a, b, c = out[i - 1], out[i], out[i + 1]
            if a[0] == b[0] == c[0]:
                v1 = (b[1] - a[1], b[2] - a[2])
                v2 = (c[1] - b[1], c[2] - b[2])
                if abs(v1[0] * v2[1] - v1[1] * v2[0]) < 1e-6:
                    out.pop(i)
                    changed = True
                    continue
            i += 1
    return out

# ---------------------------------------------------------------------------
# Pre-routes: ultra-tight local connections (verified separately by DRC)
# ---------------------------------------------------------------------------
def pre(name, pts, keys, width=WIDTH):
    emit_poly(name, pts, width)
    for k in keys:
        done[name].add(k)

# U7.2 + U7.17 (CH343P EPAD) -> GND via at EPAD centre
pre("GND", [(0, 11.5375, 36.25), (0, 13.0, 36.5), (1, 13.0, 36.5)],
    [("U7", "2", 11.5375, 36.25), ("U7", "17", 13.0, 36.5)], 0.18)

# U3.1 / U3.3 -> U3.9 (TP4056 EPAD) -> GND via
pre("GND", [(0, 22.025, 39.895), (0, 24.5, 39.895), (0, 24.5, 41.8), (1, 24.5, 41.8)],
    [("U3", "1", 22.025, 39.895), ("U3", "9", 24.5, 41.8)], 0.2)
pre("GND", [(0, 22.025, 42.435), (0, 24.5, 42.435), (0, 24.5, 41.8)],
    [("U3", "3", 22.025, 42.435)], 0.2)

# USB-C shield / ground pads
pre("GND", [(0, 3.15, 40.82), (0, 2.03, 41.395)],
    [("J1", "A1", 3.15, 40.82), ("J1", "B12", 3.15, 40.82)], 0.2)
pre("GND", [(0, 9.55, 40.82), (0, 10.67, 41.395)],
    [("J1", "A12", 9.55, 40.82), ("J1", "B1", 9.55, 40.82)], 0.2)

# Microphone GND rings on B.Cu (outside the 0.65 mm NPTH hole clearance)
for cy in (4.0, 46.0):
    pre("GND", [
        (1, 19.37, cy), (1, 19.37, cy - 0.63), (1, 20.0, cy - 0.63),
        (1, 20.63, cy - 0.63), (1, 20.63, cy), (1, 20.63, cy + 0.63),
        (1, 20.0, cy + 0.63), (1, 19.37, cy + 0.63), (1, 19.37, cy),
    ], [])
    pre("GND", [(1, 20.295, cy + 1.33), (1, 20.63, cy + 0.63)],
        [("MK1" if cy == 4.0 else "MK2", "6", 20.295, cy + 1.33)])
    pre("GND", [(1, 17.145, cy + 1.33), (1, 17.145, cy), (1, 19.37, cy)],
        [("MK1" if cy == 4.0 else "MK2", "9", 17.145, cy + 1.33)])
pre("GND", [(1, 20.295, 44.67), (1, 20.63, 45.37)],
    [("MK2", "4", 20.295, 44.67)])

# USB_DP: A6/B6 fanout then F.Cu run to U7.7
pre("USB_DP", [(0, 6.1, 40.82), (0, 6.1, 39.7), (0, 7.1, 39.7), (0, 7.1, 40.82)],
    [("J1", "A6", 6.1, 40.82), ("J1", "B6", 7.1, 40.82)])
pre("USB_DP", [(0, 7.1, 39.7), (0, 13.25, 39.7), (0, 13.25, 37.9625)],
    [("U7", "7", 13.25, 37.9625)])

# USB_DM: B7/A7 joined on B.Cu, then B.Cu run to U7.8
pre("USB_DM", [(0, 5.6, 40.82), (0, 5.6, 42.0), (1, 5.6, 42.0),
               (1, 6.6, 42.0), (0, 6.6, 42.0), (0, 6.6, 40.82)],
    [("J1", "B7", 5.6, 40.82), ("J1", "A7", 6.6, 40.82)])
pre("USB_DM", [(1, 6.6, 42.0), (1, 6.6, 39.2), (1, 13.8, 39.2),
               (0, 13.8, 39.2), (0, 13.75, 37.9625)],
    [("U7", "8", 13.75, 37.9625)])

# V3_USB: U7.6 escapes straight down to a via clear of the 0.5 mm pitch pads
pre("V3_USB", [(0, 12.75, 37.9625), (0, 12.75, 38.6), (1, 12.75, 38.6),
               (1, 16.0, 38.6), (0, 16.0, 38.6), (0, 16.725, 38.5)],
    [("U7", "6", 12.75, 37.9625), ("C7", "1", 16.725, 38.5)])

# CC1 / CC2: USB-C CC pull-downs via B.Cu
pre("CC1", [(0, 5.1, 40.82), (0, 5.1, 42.9), (1, 5.1, 42.9),
            (1, 12.6, 42.9), (1, 12.6, 41.0), (0, 12.6, 41.0), (0, 13.375, 41.0)],
    [("J1", "A5", 5.1, 40.82), ("R5", "1", 13.375, 41.0)])
pre("CC2", [(0, 8.1, 40.82), (0, 8.1, 43.4), (1, 8.1, 43.4),
            (1, 16.4, 43.4), (1, 16.4, 41.0), (0, 16.4, 41.0), (0, 17.175, 41.0)],
    [("J1", "B5", 8.1, 40.82), ("R6", "1", 17.175, 41.0)])

if os.environ.get("PREONLY") == "1":
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(BOARD_PATH, board)
    print("PREONLY: saved pre-routed board to", BOARD_PATH)
    raise SystemExit(0)

# ---------------------------------------------------------------------------
# Escape stubs: reserve the fine-pitch escape corridors before A* runs so a
# later net cannot seal a pad inside the QFN / USB-C connector.
# ---------------------------------------------------------------------------
def padpos(ref, num):
    for rec in PADS:
        if rec[0] == ref and rec[1] == num:
            return rec[4], rec[5], rec[6], rec[7]
    raise KeyError((ref, num))

stubbed_positions = set()

def stub(netname, ref, num, dx, dy, length):
    x, y, layers, key = padpos(ref, num)
    if key in done[netname]:
        return
    sig = (netname, round(x, 3), round(y, 3))
    if sig in stubbed_positions:
        return
    stubbed_positions.add(sig)
    x2, y2 = x + dx * length, y + dy * length
    add_track(x, y, x2, y2, 0, netname)
    t = TERM_BY_KEY[key]
    t["x"], t["y"] = x2, y2
    t["ix"], t["iy"] = gi(x2), gi(y2)
    t["states"] = [enc(t["L"], t["iy"], t["ix"])]

# CH343P (U7): 0.5 mm pitch on all four sides; pad 2 already pre-routed to EPAD.
for n in ("1", "3", "4"):
    stub("+3V3" if n == "1" else ("VBUS" if n == "3" else "UART_RX"), "U7", n, -1, 0, 0.8)
stub("UART_TX", "U7", "5", 0, 1, 0.8)   # 6/7/8 are pre-routed above
for n in ("9", "12"):
    stub("VBUS" if n == "9" else "DTR", "U7", n, 1, 0, 0.8)
stub("RTS", "U7", "13", 0, -1, 0.8)

# ---------------------------------------------------------------------------
# A* router
# ---------------------------------------------------------------------------
def via_ok(ix, iy, code):
    r = VIA_CHECK_R
    if ix < r or ix >= NX - r or iy < r or iy >= NY - r or NOVIA[iy, ix]:
        return False
    for L in (0, 1):
        sub = owner[L, iy - r:iy + r + 1, ix - r:ix + r + 1]
        if np.any((sub != -1) & (sub != code)):
            return False
    return True

DIRS = ((1, 0, 10), (-1, 0, 10), (0, 1, 10), (0, -1, 10),
        (1, 1, 14), (1, -1, 14), (-1, 1, 14), (-1, -1, 14))

def build_heuristic(terminals):
    H = np.full((2, NY, NX), 1e9, dtype=np.float32)
    ys, xs = np.mgrid[0:NY, 0:NX]
    for (L, gx, gy) in terminals:
        dx = np.abs(xs - gx)
        dy = np.abs(ys - gy)
        d = 10.0 * np.maximum(dx, dy) + 4.0 * np.minimum(dx, dy)
        H[L] = np.minimum(H[L], d)
        H[1 - L] = np.minimum(H[1 - L], d + VIA_COST)
    return H

def astar(netname, start_states, goal_cells, goal_terminals, budget=900000):
    code = CODE[netname]
    H = build_heuristic(goal_terminals)
    g = np.full((2, NY, NX), 1e9, dtype=np.float32)
    par = np.full((2, NY, NX), -1, dtype=np.int32)
    heap = []
    for s in start_states:
        L, iy, ix = dec(s)
        if not (-1 == owner[L, iy, ix] or code == owner[L, iy, ix]):
            continue
        g[L, iy, ix] = 0.0
        heapq.heappush(heap, (float(H[L, iy, ix]), s))
    expanded = 0
    while heap:
        f, s = heapq.heappop(heap)
        L, iy, ix = dec(s)
        gs = float(g[L, iy, ix])
        if f > gs + float(H[L, iy, ix]) + 0.5:
            continue
        if s in goal_cells:
            path = [s]
            while par[L, iy, ix] != -1:
                s = int(par[L, iy, ix])
                L, iy, ix = dec(s)
                path.append(s)
            path.reverse()
            return path
        expanded += 1
        if expanded > budget:
            return None
        # same-layer moves
        for dx, dy, cost in DIRS:
            nx, ny = ix + dx, iy + dy
            if nx < 0 or nx >= NX or ny < 0 or ny >= NY:
                continue
            v = owner[L, ny, nx]
            if v != -1 and v != code:
                continue
            if dx and dy:
                v1 = owner[L, iy, nx]
                v2 = owner[L, ny, ix]
                if (v1 != -1 and v1 != code) or (v2 != -1 and v2 != code):
                    continue
            ng = gs + cost
            if ng < g[L, ny, nx]:
                g[L, ny, nx] = ng
                par[L, ny, nx] = s
                heapq.heappush(heap, (ng + float(H[L, ny, nx]), enc(L, ny, nx)))
        # layer change
        if via_ok(ix, iy, code):
            L2 = 1 - L
            v = owner[L2, iy, ix]
            if v == -1 or v == code:
                ng = gs + VIA_COST
                if ng < g[L2, iy, ix]:
                    g[L2, iy, ix] = ng
                    par[L2, iy, ix] = s
                    heapq.heappush(heap, (ng + float(H[L2, iy, ix]), enc(L2, iy, ix)))
    return None

# Connect every F.Cu-only SMD GND pad to the B.Cu plane early.  Try a via in
# the pad first, then spiral outwards for the nearest legal via site.
GND_CODE = CODE["GND"]

def gnd_path_clear(x1, y1, x2, y2):
    n = max(1, int(math.ceil(math.hypot(x2 - x1, y2 - y1) / (STEP * 0.5))))
    for k in range(n + 1):
        u = k / n
        ix, iy = gi(x1 + (x2 - x1) * u), gi(y1 + (y2 - y1) * u)
        v = owner[0, iy, ix]
        if v != -1 and v != GND_CODE:
            return False
    return True

for t in terms["GND"]:
    if t["key"] in done["GND"]:
        continue
    if 0 not in t["layers"] or 1 in t["layers"]:
        continue          # only F.Cu-only SMD pads need a via
    placed = False
    for rad in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.5):
        for deg in range(0, 360, 45):
            a = math.radians(deg)
            vx = round(t["x"] + rad * math.cos(a), 1)
            vy = round(t["y"] + rad * math.sin(a), 1)
            if not via_ok(gi(vx), gi(vy), GND_CODE):
                continue
            if rad and not gnd_path_clear(t["x"], t["y"], vx, vy):
                continue
            if rad:
                add_track(t["x"], t["y"], vx, vy, 0, "GND", 0.2)
            add_via(vx, vy, "GND")
            done["GND"].add(t["key"])
            placed = True
            break
        if placed:
            break
    if not placed:
        print("GND ESCAPE FAILED", t["key"])

# ---------------------------------------------------------------------------
# Route every net by growing a tree from its connected terminals
# ---------------------------------------------------------------------------
# Longest / most constrained first, while the grid is still open.
ROUTE_ORDER = [
    # U7 left-side pads share one narrow escape corridor: route them before
    # any other net can build a wall across it.
    "+3V3", "VBUS", "UART_RX", "UART_TX", "DTR", "RTS",
    "I2S_SCK", "I2S_WS", "I2S_SD",
    "SD_CS", "SD_MOSI", "SD_SCK", "SD_MISO", "BATT_M",
    "BTN",
    "LED_A", "LED_R", "Q1_B", "Q2_B", "DTR", "RTS",
    "PROG", "DW_CS", "DW_OC", "DW_OD", "DW_VCC", "FET_D12",
    "SW", "FB", "EN", "BOOT",
    "+5V", "BATT_P", "VBAT", "+3V3", "VBUS",
    "GND",
]

def tdist(a, b):
    return abs(a["ix"] - b["ix"]) + abs(a["iy"] - b["iy"])

failures = []
for name in ROUTE_ORDER:
    ts = terms.get(name, [])
    if not ts:
        continue
    connected = [t for t in ts if t["key"] in done[name]]
    remaining = [t for t in ts if t["key"] not in done[name]]
    if not remaining:
        continue
    if not connected:
        root = remaining.pop(0)
        connected.append(root)
        done[name].add(root["key"])
    tree_cells = set()
    for t in connected:
        tree_cells.update(t["states"])
    goal_terms = [(t["L"], t["ix"], t["iy"]) for t in connected]
    while remaining:
        # try terminals in order of distance to the connected tree
        remaining.sort(key=lambda t: min(tdist(t, c) for c in connected))
        success = False
        for idx, src in enumerate(remaining):
            path = astar(name, src["states"], tree_cells, goal_terms)
            if path is None:
                continue
            states = [dec(s) for s in path]
            # A PTH terminal is already connected on both layers: start on the
            # layer A* actually used, so no spurious via is emitted at the pad.
            seq = [(states[0][0], src["x"], src["y"])]
            seq += [(L, gm(ix), gm(iy)) for L, iy, ix in states]
            # If the path ends exactly on another terminal, extend to its centre.
            last = states[-1]
            for c in connected:
                if enc(*last) in c["states"]:
                    seq.append((last[0], c["x"], c["y"]))
                    break
            emit_poly(name, compress(seq))
            reached = set(path)
            for t in list(remaining):
                if any(s in reached for s in t["states"]):
                    done[name].add(t["key"])
                    connected.append(t)
                    tree_cells.update(t["states"])
                    goal_terms = [(q["L"], q["ix"], q["iy"]) for q in connected]
            remaining = [t for t in remaining if t["key"] not in done[name]]
            success = True
            break
        if not success:
            failures.append((name, [t["key"] for t in remaining]))
            print("FAILED:", name, [t["key"] for t in remaining])
            break

# ---------------------------------------------------------------------------
# Finish: stitch any isolated ground-plane islands together with vias, add a
# top-side GND plane so every B.Cu island is tied back, then refill both.
# ---------------------------------------------------------------------------
for gx in range(2, 40, 4):
    for gy in range(2, 50, 4):
        if via_ok(gi(float(gx)), gi(float(gy)), GND_CODE):
            add_via(float(gx), float(gy), "GND", mark=False)

fz = pcbnew.ZONE(board)
fz.SetLayer(F)
fz.SetNet(nets["GND"])
fz.SetLocalClearance(MM(0.20))
fz.SetMinThickness(MM(0.20))
fz.SetThermalReliefGap(MM(0.20))
fz.SetThermalReliefSpokeWidth(MM(0.25))
try:
    fz.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
except Exception:
    pass
fpoly = fz.Outline()
fpoly.NewOutline()
for px, py in ((0.3, 0.3), (39.7, 0.3), (39.7, 49.7), (0.3, 49.7)):
    fpoly.Append(pcbnew.VECTOR2I(MM(px), MM(py)))
board.Add(fz)

board.BuildConnectivity()
try:
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
except Exception as e:
    print("zone fill error:", e)
pcbnew.SaveBoard(BOARD_PATH, board)
print("Saved routed board to", BOARD_PATH)
print("unrouted nets:", failures if failures else "none")
print("tracks:", len(list(board.GetTracks())))
