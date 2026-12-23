# -*- coding: utf-8 -*-
"""Unified 40x50 packing: two round INMP441 breakouts (14mm) at DX=0, DY=36,
plus all other parts. Back-side J3 (battery connector) is an obstacle for the
through-hole mic pins. Prints CENTRES to paste into build_pcb.py.
"""
W, H = 40.0, 50.0
GAP = 0.3

SZ = {
    "MK1": (9.4, 6.8), "MK2": (9.4, 6.8),  # courtyard of pin area; 13.8mm body overhangs edge
    "U1": (19.3, 26.3),
    "J1": (10.69, 8.99), "J2": (17.10, 13.85),
    "JP1": (3.59, 6.14), "J4": (3.59, 6.14),
    "SW1": (8.55, 6.05), "D1": (7.09, 3.55), "L1": (4.65, 4.55),
    "U2": (4.15, 3.62), "U3": (7.5, 5.8), "U4": (4.15, 3.62),
    "U5": (4.15, 3.60), "U6": (4.15, 3.62), "U7": (4.4, 4.4),
    "Q1": (3.91, 3.45), "Q2": (3.91, 3.45),
    "C1": (3.45, 2.01), "D2": (3.1, 1.6),
    "C2": (3.1,1.6),"C3": (3.1,1.6),"C4": (3.1,1.6),"C5": (3.1,1.6),
    "R1": (3.1,1.6),"R2": (3.1,1.6),"R3": (3.1,1.6),"R4": (3.1,1.6),
    "R5": (3.1,1.6),"R6": (3.1,1.6),
    "TP1": (2.55,2.55),"TP2": (2.55,2.55),"TP3": (2.55,2.55),
    "TP4": (2.55,2.55),"TP5": (2.55,2.55),"TP6": (2.55,2.55),"TP7": (2.55,2.55),
}
# fixed design drivers
FIXED = {
    "MK1": (20.0, 4.0),   # top mic, port -> mouth (board vertical centreline)
    "MK2": (20.0, 46.0),  # front mic, port -> world (DX=0, DY=42, centred)
    "U1":  (10.0, 19.0),   # ESP32 left-centre
    "J2":  (29.9, 21.0),  # microSD right edge, below MK1
    "J1":  (6.35, 44.5),  # USB-C bottom-left edge
    "J4":  (14.5, 46.0),  # pause port bottom edge
    "JP1": (36.0, 46.0),  # power-switch port bottom-right
    "SW1": (5.0, 35.5),   # on-board pause button, bottom-left above USB-C
}
# back-side J3 battery connector footprint (~9.45x8.55) centre, must clear mic pins
BACK_J3 = (10.0, 35.0, 9.45, 8.55)
KEEPOUT = (0.0, 0.0, 0.0, 0.0)  # none (antenna cty removed from U1)

def ov(a, b, gap=GAP):
    return (a[0] < b[0]+b[2]+gap and a[0]+a[2]+gap > b[0] and
            a[1] < b[1]+b[3]+gap and a[1]+a[3]+gap > b[1])

def box(cx, cy, ref):
    w,h=SZ[ref]; return (cx-w/2, cy-h/2, w, h)

centres=dict(FIXED)
placed=[(r, box(cx,cy,r)) for r,(cx,cy) in FIXED.items()]
placed.append(("J3", BACK_J3))

rest=[r for r in SZ if r not in FIXED]
rest.sort(key=lambda r: SZ[r][0]*SZ[r][1], reverse=True)
for ref in rest:
    w,h=SZ[ref]; found=None
    for i in range(0,int((H-h)*4)+1):
        y=i*0.25
        for j in range(0,int((W-w)*4)+1):
            x=j*0.25; b=(x,y,w,h)
            if ov(b,KEEPOUT) or any(ov(b,pb) for _,pb in placed): continue
            found=(round(x+w/2,3),round(y+h/2,3)); placed.append((ref,b)); break
        if found: break
    if found: centres[ref]=found
    else: print("FAILED",ref)

print("PLACED %d/%d"%(len(centres),len(SZ)))
print("OOB:",[(r,b) for r,b in placed if b[0]<-0.01 or b[1]<-0.01 or b[0]+b[2]>W+0.01 or b[1]+b[3]>H+0.01])
print("MAX x %.2f y %.2f"%(max(b[0]+b[2] for _,b in placed),max(b[1]+b[3] for _,b in placed)))
print("CENTRES = {")
for r in sorted(centres): print('    "%s": (%.3f, %.3f),'%(r,centres[r][0],centres[r][1]))
print("}")
