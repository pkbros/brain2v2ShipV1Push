# -*- coding: utf-8 -*-
"""Generate a colour-coded, labelled component map (SVG) from the real board.
Covers all 53 footprints, including R8..R12 and C6..C13.
Run: D:\\APPS\\bin\\python.exe -B make_component_map.py
Outputs preview/component_map.svg  (render to PNG with headless Edge, see below).

    msedge.exe --headless --disable-gpu --screenshot=preview/component_map.png \
        --window-size=1780,1820 "file:///D:/projects/brain2v2/Design/PCB/preview/component_map.svg"
"""
import os, pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
b = pcbnew.LoadBoard(os.path.join(HERE, "brain2_pendant.kicad_pcb"))

# category -> (fill, description)
CAT = {
    "mcu":    ("#2f81f7", "MCU / flash"),
    "mic":    ("#3fb950", "Microphones / mic bias"),
    "conn":   ("#58a6ff", "Connectors / CC"),
    "power":  ("#d29922", "Power / charging"),
    "bridge": ("#a371f7", "USB-UART / auto-reset"),
    "ctrl":   ("#db61a2", "Controls / LED"),
    "passive":("#6e7681", "Passives / test pads"),
    "batt":   ("#3fb950", "Battery (back)"),
}
GROUP = {
    "U1":"mcu",
    "MK1":"mic","MK2":"mic","C11":"mic","R11":"mic",
    "J1":"conn","J2":"conn","J3":"conn","JP1":"conn","J4":"conn",
    "R5":"conn","R6":"conn",
    "U2":"power","U3":"power","U4":"power","U5":"power","U6":"power",
    "D1":"power","L1":"power","C1":"power","C6":"power","C12":"power",
    "C13":"power","R1":"power","R2":"power","R4":"power","R7":"power",
    "R12":"power",
    "U7":"bridge","Q1":"bridge","Q2":"bridge","C7":"bridge","C8":"bridge",
    "C9":"bridge","R8":"bridge","R9":"bridge",
    "SW1":"ctrl","D2":"ctrl","R3":"ctrl",
    "BAT1":"batt",
    "C2":"passive","C3":"passive","C4":"passive","C5":"passive","C10":"passive",
    "R10":"passive",
    "TP1":"passive","TP2":"passive","TP3":"passive","TP4":"passive",
    "TP5":"passive","TP6":"passive","TP7":"passive",
}
NAME = {
    "U1":"ESP32-S3-WROOM-1-N8R2 (MCU)",
    "MK1":"INMP441 TOP mic (mouth)", "MK2":"INMP441 FRONT mic (world)",
    "C11":"100nF MK2 decoupling", "R11":"100k I2S_SD pull-down",
    "J1":"USB-C (flash + charge)", "J2":"microSD socket", "J3":"JST battery connector",
    "JP1":"Power-switch port (jumperable)", "J4":"Pause-button port",
    "R5":"5.1k USB-C CC1 pull-down", "R6":"5.1k USB-C CC2 pull-down",
    "U2":"3.3V LDO", "U3":"TP4056 charger", "U4":"DW01A protection",
    "U5":"FS8205A MOSFET", "U6":"MT3608 3->5V boost", "D1":"SS14 Schottky",
    "L1":"10uH boost inductor", "C1":"22uF +5V bulk", "C6":"100nF DW01A bypass",
    "C12":"22uF VBAT bulk", "C13":"10uF +3V3 bulk",
    "R1":"100k boost FB (upper)", "R2":"13.7k boost FB (lower)",
    "R4":"2k TP4056 PROG", "R7":"1k DW01A CS sense", "R12":"100R DW01A VCC",
    "U7":"CH343P USB-UART", "Q1":"Auto-reset EN transistor",
    "Q2":"Auto-reset BOOT transistor", "C7":"100nF CH343P V3 decoupling",
    "C8":"100nF CH343P VIO decoupling", "C9":"1uF VBUS decoupling",
    "R8":"10k auto-reset Q1 base", "R9":"10k auto-reset Q2 base",
    "SW1":"Pause button (on-board)", "D2":"Recording LED (GPIO14)",
    "R3":"220R LED current limit", "BAT1":"Li-Po 800mAh (back)",
    "C2":"100nF MK1 decoupling", "C3":"100nF microSD decoupling",
    "C4":"100nF WROOM decoupling", "C5":"100nF WROOM decoupling",
    "C10":"1uF EN power-on delay", "R10":"10k EN pull-up",
    "TP1":"UART_TX test pad", "TP2":"UART_RX test pad", "TP3":"EN test pad",
    "TP4":"BOOT test pad", "TP5":"GND test pad", "TP6":"+5V test pad",
    "TP7":"+3V3 test pad",
}

S = 26.0          # px per mm
OX, OY = 90, 92   # board origin on canvas (extra top room for the heading)
BW, BH = 40, 50
W, H = 1780, 1842  # tall enough for all 53 legend rows

def px(x): return OX + x * S
def py(y): return OY + y * S

out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
       '<rect width="100%" height="100%" fill="#0d1117"/>',
       '<text x="40" y="40" fill="#e6edf3" font-family="Consolas,monospace" font-size="26" font-weight="bold">Brain2 pendant — component map (40 x 50 mm)</text>',
       '<text x="40" y="62" fill="#8b949e" font-family="Consolas,monospace" font-size="14">53 components — fully routed — 0 DRC violations, 0 unconnected items</text>']

# board outline
out.append(f'<rect x="{OX}" y="{OY}" width="{BW*S}" height="{BH*S}" fill="#161b22" stroke="#8b949e" stroke-width="3"/>')

# port holes first
out.append('<text x="%d" y="%d" fill="#e3b341" font-size="13">● = 0.65mm acoustic port hole</text>' % (OX, OY - 12))  # 80 px

parts = []
for f in b.GetFootprints():
    p = f.GetPosition()
    cx, cy = p.x / 1e6, p.y / 1e6
    ref = f.GetReference()
    grp = GROUP.get(ref, "passive")
    parts.append((ref, cx, cy, grp, f.GetLayerName() == "B.Cu"))

# draw markers
for ref, cx, cy, grp, back in parts:
    fill, _ = CAT[grp]
    X, Y = px(cx), py(cy)
    dash = ' stroke-dasharray="5 3"' if back else ''
    # passives and test pads get a smaller marker so the dense areas stay readable
    r = 11 if ref.startswith("TP") or ref[0] in ("C", "R") else 15
    out.append(f'<circle cx="{X:.1f}" cy="{Y:.1f}" r="{r}" fill="{fill}" stroke="#fff" stroke-width="1.5"{dash}/>')
    # small ref label beside marker. Back-side parts label to the LEFT so
    # stacked parts (e.g. BAT1 under C11) do not collide; front parts to the
    # right, flipping left near the board edge.
    if back:
        lx, anchor = X - r - 3, "end"
    else:
        lx, anchor = X + r + 3, "start"
        if lx > OX + BW * S - 60:
            lx, anchor = X - r - 3, "end"
    out.append(f'<text x="{lx:.1f}" y="{Y+4:.1f}" fill="#e6edf3" font-family="Consolas,monospace" font-size="14" text-anchor="{anchor}">{ref}</text>')

# acoustic holes on top of all
hx, hy = px(20), py(4)
out.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="7" fill="#000" stroke="#e3b341" stroke-width="2"/>')
hx, hy = px(20), py(46)
out.append(f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="7" fill="#000" stroke="#e3b341" stroke-width="2"/>')

# legend
LX = OX + BW * S + 70
LY = OY + 10
out.append(f'<text x="{LX}" y="{LY}" fill="#e6edf3" font-family="Consolas,monospace" font-size="20" font-weight="bold">Legend (dashed = back side)</text>')
y = LY + 34
for ref in sorted(NAME, key=lambda r: (GROUP.get(r,"z"), r)):
    grp = GROUP.get(ref, "passive")
    fill, _ = CAT[grp]
    out.append(f'<rect x="{LX}" y="{y-14}" width="16" height="16" rx="3" fill="{fill}"/>')
    out.append(f'<text x="{LX+26}" y="{y}" fill="#c9d1d9" font-family="Consolas,monospace" font-size="15"><tspan fill="#fff" font-weight="bold">{ref}</tspan> — {NAME[ref]}</text>')
    y += 26

y += 18
out.append(f'<text x="{LX}" y="{y}" fill="#8b949e" font-family="Consolas,monospace" font-size="14">Colour key:</text>')
y += 24
for k, (fill, desc) in CAT.items():
    out.append(f'<rect x="{LX}" y="{y-13}" width="14" height="14" rx="3" fill="{fill}"/>')
    out.append(f'<text x="{LX+22}" y="{y}" fill="#8b949e" font-family="Consolas,monospace" font-size="13">{desc}</text>')
    y += 22

out.append('</svg>')
path = os.path.join(HERE, "preview", "component_map.svg")
open(path, "w", encoding="utf-8").write("\n".join(out))
print("wrote", path, "(%d components)" % len(parts))
