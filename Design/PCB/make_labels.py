# -*- coding: utf-8 -*-
"""Label all 53 footprints on the silkscreen so the 3D viewer and PCB editor
show WHAT each black component is (including the new R8..R12 and C6..C13).

The Reference and Value fields keep their REAL data; the human-friendly
description is a separate PCB_TEXT item.  All silk text is clamped inside the
board outline so DRC `silk_edge_clearance` stays clean.

Run after build_pcb.py / route_pcb.py:
    D:\\APPS\\bin\\python.exe -B make_labels.py
"""
import pcbnew

BOARD = r"D:\projects\brain2v2\Design\PCB\brain2_pendant.kicad_pcb"
b = pcbnew.LoadBoard(BOARD)

# Authoritative ref -> value, taken from build_pcb.py.
PARTS = {
    "U1":"ESP32-S3-WROOM-1-N8R2", "MK1":"INMP441_TOP", "MK2":"INMP441_FRONT",
    "J1":"USB_C_16P", "J2":"microSD", "J3":"JST_PH_2P_BAT",
    "JP1":"PWR_SW_PORT", "J4":"PAUSE_BTN_PORT", "SW1":"PAUSE_BTN",
    "D1":"SS14", "D2":"LED_REC", "L1":"10uH", "BAT1":"LiPo_800mAh",
    "U2":"AP2112K-3.3", "U3":"TP4056", "U4":"DW01A", "U5":"FS8205A",
    "U6":"MT3608", "U7":"CH343P", "Q1":"MMBT3904", "Q2":"MMBT3904",
    "C1":"22uF", "C2":"100nF", "C3":"100nF", "C4":"100nF", "C5":"100nF",
    "C6":"100nF", "C7":"100nF", "C8":"100nF", "C9":"1uF", "C10":"1uF",
    "C11":"100nF", "C12":"22uF", "C13":"10uF",
    "R1":"100k", "R2":"13.7k", "R3":"220R", "R4":"2k", "R5":"5.1k",
    "R6":"5.1k", "R7":"1k", "R8":"10k", "R9":"10k", "R10":"10k",
    "R11":"100k", "R12":"100R",
    "TP1":"UART_TX", "TP2":"UART_RX", "TP3":"EN", "TP4":"BOOT",
    "TP5":"GND", "TP6":"+5V", "TP7":"+3V3",
}

# Short descriptive text for the major parts. Passives/test points use their
# real value from PARTS (e.g. "10k", "100nF", "UART_TX") as the description.
SILK = {
    "U1":"ESP32-S3", "MK1":"MIC-TOP", "MK2":"MIC-FRONT", "J1":"USB-C",
    "J2":"microSD", "J3":"BATT-JST", "JP1":"PWR-SW", "J4":"PAUSE-EXT",
    "SW1":"BTN", "BAT1":"LiPo 800mAh", "U2":"3V3-LDO", "U3":"TP4056",
    "U4":"DW01A", "U5":"FS8205A", "U6":"MT3608", "U7":"CH343P",
    "D1":"SS14", "D2":"LED-REC", "L1":"10uH", "Q1":"Q1-EN", "Q2":"Q2-BOOT",
}

# Older versions of this script replaced the Reference text with the
# descriptive name. Map those back so re-running is safe and non-destructive.
OLD_LABEL_TO_REF = {
    "ESP32-S3":"U1", "MIC-TOP":"MK1", "MIC-FRONT":"MK2", "USB-C":"J1",
    "microSD":"J2", "BATT":"J3", "PWR-SW":"JP1", "PAUSE":"J4", "BTN":"SW1",
    "LiPo 800mAh":"BAT1", "3V3":"U2", "TP4056":"U3", "DW01":"U4",
    "FS8205A":"U5", "MT3608":"U6", "CH343P":"U7", "SS14":"D1", "LED":"D2",
    "10uH":"L1", "Q1-EN":"Q1", "Q2-BOOT":"Q2",
}

def canonical_ref(f):
    r = f.GetReference()
    return OLD_LABEL_TO_REF.get(r, r)

# Keep every silk text item inside the board outline (with margin).
edge = b.GetBoardEdgesBoundingBox()
M = pcbnew.FromMM(0.4)
LIM_L, LIM_T = edge.GetLeft() + M, edge.GetTop() + M
LIM_R, LIM_B = edge.GetRight() - M, edge.GetBottom() - M

def clamp(fld):
    bb = fld.GetBoundingBox()
    dx = dy = 0
    if bb.GetLeft() < LIM_L:
        dx = LIM_L - bb.GetLeft()
    elif bb.GetRight() > LIM_R:
        dx = LIM_R - bb.GetRight()
    if bb.GetTop() < LIM_T:
        dy = LIM_T - bb.GetTop()
    elif bb.GetBottom() > LIM_B:
        dy = LIM_B - bb.GetBottom()
    if dx or dy:
        fld.SetPosition(pcbnew.VECTOR2I(fld.GetPosition().x + dx,
                                        fld.GetPosition().y + dy))

# Reuse descriptive text items created by earlier runs (never remove SWIG-owned
# drawing objects -- that crashes pcbnew). One text item per footprint, in order.
texts = [d for d in b.GetDrawings()
         if isinstance(d, pcbnew.PCB_TEXT) and d.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS)]

seen = set()
for i, f in enumerate(b.GetFootprints()):
    ref = canonical_ref(f)
    seen.add(ref)
    value = PARTS.get(ref, f.GetValue())
    back = f.GetLayerName() == "B.Cu"
    silk = pcbnew.B_SilkS if back else pcbnew.F_SilkS
    fab = pcbnew.B_Fab if back else pcbnew.F_Fab

    # Restore the REAL designator and value (data integrity), with the
    # designator visible on silk and the value kept on the fab layer.
    f.SetReference(ref)
    rf = f.Reference()
    rf.SetText(ref)
    rf.SetLayer(silk)
    rf.SetVisible(True)
    rf.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
    rf.SetTextThickness(pcbnew.FromMM(0.13))
    rf.SetMirrored(back)

    vf = f.Value()
    vf.SetText(value)
    vf.SetLayer(fab)
    vf.SetVisible(True)

    # Top-edge parts (y < 8 mm): put text BELOW; others: above.
    p = f.GetPosition()
    ry = p.y + pcbnew.FromMM(3.6) if p.y < pcbnew.FromMM(8) else p.y - pcbnew.FromMM(3.6)
    rf.SetPosition(pcbnew.VECTOR2I(p.x, ry))
    clamp(rf)

    # Descriptive line, one row further away from the part.
    desc = SILK.get(ref, value)
    if desc:
        if i < len(texts):
            t = texts[i]                      # update the existing item in place
        else:
            t = pcbnew.PCB_TEXT(b)
            b.Add(t)
        step = pcbnew.FromMM(1.2) if p.y < pcbnew.FromMM(8) else -pcbnew.FromMM(1.2)
        t.SetText(desc)
        t.SetLayer(silk)
        t.SetPosition(pcbnew.VECTOR2I(p.x, ry + step))
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8)))
        t.SetTextThickness(pcbnew.FromMM(0.13))
        t.SetMirrored(back)
        clamp(t)

unknown = sorted(seen - set(PARTS))
if unknown:
    print("WARNING: unknown footprints:", unknown)
pcbnew.SaveBoard(BOARD, b)
print("labels written to %s (%d footprints, %d silk text items)" %
      (BOARD, len(seen), len([d for d in b.GetDrawings() if isinstance(d, pcbnew.PCB_TEXT)])))
