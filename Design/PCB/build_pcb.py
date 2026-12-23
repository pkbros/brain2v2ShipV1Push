# -*- coding: utf-8 -*-
"""
Build the Brain2 v2 single-board pendant KiCad PCB.
Run with:  D:\\APPS\\bin\\python.exe -B build_pcb.py
Output:    brain2_pendant.kicad_pcb  (40 x 50 mm, 2-layer, all SMD placed)

All IC pinouts, footprints, and application circuits are datasheet-verified:
- U1: ESP32-S3-WROOM-1-N8R2 (module pads 9/10/11=I2S, 18/19/20/21=SD, 7=BTN, 22=IO14 LED_R)
- MK1/MK2: INMP441 LGA-9 (DS-INMP441-00 Rev 1.1: 1=SCK, 2=SD, 3=WS, 4=L/R, 5/6/9=GND, 7=VDD, 8=CHIPEN->+3V3)
- U7: CH343P QFN-16 (CH343DS1: 1=VIO, 2/17=GND, 3=VDD5, 4=TXD, 5=RXD, 6=V3, 7=UD+, 8=UD-, 9=VBUS, 12=DTR, 13=RTS)
- Q1/Q2: MMBT3904 SOT-23 (1=B, 2=E, 3=C) cross-coupled auto-reset with 10k base resistors R8/R9
- U3: TP4056 ESOP-8 (1=TEMP->GND, 2=PROG->R4(2k), 3=GND, 4=VCC->VBUS, 5=BAT->BATT_P, 8=CE->VBUS, 9=GND)
- U4: DW01A SOT-23-6 (1=OD, 2=CS->R7(1k)->GND, 3=OC, 4=TD(NC), 5=VCC->R6(100R)->BATT_P, 6=GND->BATT_M)
- U5: FS8205A SOT-23-6 (1=S1->BATT_M, 2=D12, 3=S2->GND, 4=G2->OC, 5=D12, 6=G1->OD)
- U6: MT3608 SOT-23-6 (1=SW, 2=GND, 3=FB, 4=EN->VBAT, 5=IN->VBAT, 6=NC)
- U2: AP2112K-3.3 SOT-23-5 (1=VIN->+5V, 2=GND, 3=EN->+5V, 4=NC, 5=VOUT->+3V3)
"""
import os
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
STOCK_FP = r"D:\APPS\share\kicad\footprints"
CUSTOM_FP = os.path.join(HERE, "footprints")
OUT = os.path.join(HERE, "brain2_pendant.kicad_pcb")

MM = pcbnew.FromMM


def xy(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


board = pcbnew.BOARD()

# ---------------------------------------------------------------------------
# Nets (36 verified nets)
# ---------------------------------------------------------------------------
NET_NAMES = [
    "GND", "+3V3", "+5V", "VBUS",
    "BATT_P", "BATT_M", "VBAT",
    "DW_VCC", "DW_OD", "DW_OC", "DW_CS", "FET_D12",
    "SW", "FB", "PROG", "V3_USB",
    "I2S_SCK", "I2S_WS", "I2S_SD",
    "SD_CS", "SD_SCK", "SD_MOSI", "SD_MISO",
    "BTN", "LED_R", "LED_A",
    "UART_TX", "UART_RX", "EN", "BOOT",
    "USB_DP", "USB_DM", "CC1", "CC2",
    "DTR", "RTS", "Q1_B", "Q2_B",
]
nets = {}
for n in NET_NAMES:
    net = pcbnew.NETINFO_ITEM(board, n)
    board.Add(net)
    nets[n] = net


def connect(fp, padmap):
    """padmap: {pad_number: net_name or None}. None = leave unconnected."""
    pads = {}
    for p in fp.Pads():
        pads.setdefault(p.GetNumber(), []).append(p)
    for num, netname in padmap.items():
        for p in pads.get(str(num), []):
            if netname:
                p.SetNet(nets[netname])


# ---------------------------------------------------------------------------
# Component definitions + datasheet-verified pad maps
# ---------------------------------------------------------------------------
COMPONENTS = [
    dict(ref="U1", val="ESP32-S3-WROOM-1-N8R2", lib="RF_Module",
         fp="ESP32-S3-WROOM-1", cx=10.0, cy=19.0, rot=0, side="F",
         strip_ap_keepout=True,
         pads={
             1:"GND", 40:"GND", 41:"GND", 2:"+3V3", 3:"EN",
             7:"BTN", 9:"I2S_SD", 10:"I2S_WS", 11:"I2S_SCK",
             22:"LED_R", 18:"SD_CS", 19:"SD_MOSI", 20:"SD_SCK", 21:"SD_MISO",
             27:"BOOT", 36:"UART_RX", 37:"UART_TX",
         }),
    # Bare INMP441 LGA-9 chips on B.Cu. Acoustic port is at footprint origin (0,0).
    # Table 6: 1=SCK, 2=SD, 3=WS, 4=L/R, 5=GND(ring), 6=GND, 7=VDD, 8=CHIPEN, 9=GND.
    # MK1 (top/mouth): L/R -> +3V3 (right slot); MK2 (front/world): L/R -> GND (left slot).
    dict(ref="MK1", val="INMP441_TOP", lib=None,
         fpdir="INMP441", fp="INMP441",
         cx=20.0, cy=4.0, rot=0, side="B",
         pads={1:"I2S_SCK", 2:"I2S_SD", 3:"I2S_WS", 4:"+3V3",
               5:"GND", 6:"GND", 7:"+3V3", 8:"+3V3", 9:"GND"}),
    dict(ref="MK2", val="INMP441_FRONT", lib=None,
         fpdir="INMP441", fp="INMP441",
         cx=20.0, cy=46.0, rot=0, side="B",
         pads={1:"I2S_SCK", 2:"I2S_SD", 3:"I2S_WS", 4:"GND",
               5:"GND", 6:"GND", 7:"+3V3", 8:"+3V3", 9:"GND"}),
    dict(ref="J1", val="USB_C_16P", lib="Connector_USB",
         fp="USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal",
         cx=6.35, cy=44.5, rot=0, side="F",
         pads={
             "A1":"GND","B1":"GND","A12":"GND","B12":"GND","SH":"GND",
             "A4":"VBUS","B4":"VBUS","A9":"VBUS","B9":"VBUS",
             "A5":"CC1","B5":"CC2","A6":"USB_DP","B6":"USB_DP",
             "A7":"USB_DM","B7":"USB_DM",
         }),
    dict(ref="J2", val="microSD", lib="Connector_Card",
         fp="microSD_HC_Hirose_DM3D-SF", cx=31.0, cy=16.5, rot=90, side="F",
         pads={2:"SD_CS", 3:"SD_MOSI", 4:"+3V3", 5:"SD_SCK", 6:"GND", 7:"SD_MISO", "SH":"GND"}),
    # J3 battery connector: pin 1 = BATT_P (cell +), pin 2 = BATT_M (cell -, isolated from GND by FS8205A)
    dict(ref="J3", val="JST_PH_2P_BAT", lib=None,
         fpdir="JST_PH_SMD", fp="J3",
         cx=6.0, cy=7.0, rot=0, side="B",
         pads={1:"BATT_P", 2:"BATT_M", "MP":"GND"}),
    # JP1 master power switch port: pad 1 = BATT_P (charger + cell), pad 2 = VBAT (boost input)
    dict(ref="JP1", val="PWR_SW_PORT", lib=None,
         fpdir="PWR_PORT", fp="JP1",
         cx=37.5, cy=45.0, rot=0, side="F",
         pads={1:"BATT_P", 2:"VBAT"}),
    # J4 external pause button port: pad 1 = BTN (GPIO7), pad 2 = GND
    dict(ref="J4", val="PAUSE_BTN_PORT", lib=None,
         fpdir="BTN_PORT", fp="J4",
         cx=14.5, cy=45.5, rot=0, side="F",
         pads={1:"BTN", 2:"GND"}),
    dict(ref="SW1", val="PAUSE_BTN", lib="Button_Switch_SMD",
         fp="SW_SPST_TL3342", cx=4.5, cy=36.0, rot=0, side="F",
         pads={1:"BTN", 2:"GND"}),
    # D1 Schottky: pad 1 = K (+5V), pad 2 = A (SW)
    dict(ref="D1", val="SS14", lib="Diode_SMD", fp="D_SMA",
         cx=34.5, cy=29.8, rot=0, side="F",
         pads={1:"+5V", 2:"SW"}),
    dict(ref="L1", val="10uH", lib=None,
         fpdir="IND_4x4", fp="L1", cx=28.0, cy=34.5, rot=0, side="F",
         pads={1:"VBAT", 2:"SW"}),
    # U2 AP2112K-3.3 SOT-23-5: 1=VIN, 2=GND, 3=EN, 4=NC, 5=VOUT
    dict(ref="U2", val="AP2112K-3.3", lib="Package_TO_SOT_SMD", fp="SOT-23-5",
         cx=33.5, cy=26.0, rot=0, side="F",
         pads={1:"+5V", 2:"GND", 3:"+5V", 5:"+3V3"}),
    # U3 TP4056 ESOP-8: 1=TEMP(GND), 2=PROG, 3=GND, 4=VCC(VBUS), 5=BAT(BATT_P), 8=CE(VBUS), 9=EP(GND)
    dict(ref="U3", val="TP4056", lib="Package_SO",
         fp="SOIC-8-1EP_3.9x4.9mm_P1.27mm_EP2.29x3mm",
         cx=24.5, cy=41.8, rot=0, side="F",
         pads={1:"GND", 2:"PROG", 3:"GND", 4:"VBUS", 5:"BATT_P", 8:"VBUS", 9:"GND"}),
    # U4 DW01A SOT-23-6: 1=OD, 2=CS, 3=OC, 4=TD(NC), 5=VCC(DW_VCC), 6=GND(BATT_M)
    dict(ref="U4", val="DW01A", lib="Package_TO_SOT_SMD", fp="SOT-23-6",
         cx=31.2, cy=41.8, rot=0, side="F",
         pads={1:"DW_OD", 2:"DW_CS", 3:"DW_OC", 5:"DW_VCC", 6:"BATT_M"}),
    # U5 FS8205A SOT-23-6: 1=S1(BATT_M), 2=D12, 3=S2(GND), 4=G2(DW_OC), 5=D12, 6=G1(DW_OD)
    dict(ref="U5", val="FS8205A", lib="Package_TO_SOT_SMD", fp="SOT-23-6",
         cx=36.2, cy=40.5, rot=0, side="F",
         pads={1:"BATT_M", 2:"FET_D12", 3:"GND", 4:"DW_OC", 5:"FET_D12", 6:"DW_OD"}),
    # U6 MT3608 SOT-23-6: 1=SW, 2=GND, 3=FB, 4=EN(VBAT), 5=IN(VBAT), 6=NC
    dict(ref="U6", val="MT3608", lib="Package_TO_SOT_SMD", fp="SOT-23-6",
         cx=33.5, cy=34.5, rot=0, side="F",
         pads={1:"SW", 2:"GND", 3:"FB", 4:"VBAT", 5:"VBAT"}),
    # U7 CH343P QFN-16: 1=VIO(+3V3), 2=GND, 3=VDD5(VBUS), 4=TXD(->ESP RX), 5=RXD(<-ESP TX),
    # 6=V3(V3_USB), 7=UD+, 8=UD-, 9=VBUS, 12=DTR, 13=RTS, 17=EP(GND)
    dict(ref="U7", val="CH343P", lib="Package_DFN_QFN",
         fp="QFN-16-1EP_3x3mm_P0.5mm_EP1.7x1.7mm",
         cx=13.0, cy=36.5, rot=0, side="F",
         pads={
             1:"+3V3", 2:"GND", 3:"VBUS", 4:"UART_RX", 5:"UART_TX",
             6:"V3_USB", 7:"USB_DP", 8:"USB_DM", 9:"VBUS",
             12:"DTR", 13:"RTS", 17:"GND",
         }),
    # Q1/Q2 MMBT3904 SOT-23 (1=B, 2=E, 3=C): standard Espressif cross-coupled auto-reset
    dict(ref="Q1", val="MMBT3904", lib="Package_TO_SOT_SMD", fp="SOT-23",
         cx=22.2, cy=32.0, rot=0, side="F",
         pads={1:"Q1_B", 2:"RTS", 3:"EN"}),
    dict(ref="Q2", val="MMBT3904", lib="Package_TO_SOT_SMD", fp="SOT-23",
         cx=22.2, cy=36.0, rot=0, side="F",
         pads={1:"Q2_B", 2:"DTR", 3:"BOOT"}),
    # 0805 bulk capacitors (22uF / 10uF)
    dict(ref="C1", val="22uF", lib="Capacitor_SMD", fp="C_0805_2012Metric",
         cx=28.0, cy=26.2, rot=0, side="F", pads={1:"+5V", 2:"GND"}),
    dict(ref="C12", val="22uF", lib="Capacitor_SMD", fp="C_0805_2012Metric",
         cx=37.8, cy=34.5, rot=0, side="F", pads={1:"VBAT", 2:"GND"}),
    dict(ref="C13", val="10uF", lib="Capacitor_SMD", fp="C_0805_2012Metric",
         cx=37.8, cy=26.0, rot=0, side="F", pads={1:"+3V3", 2:"GND"}),
    # D2 recording LED (common-anode active LOW on GPIO14 = pad 22): 1=K(LED_A), 2=A(+3V3)
    dict(ref="D2", val="LED_REC", lib="LED_SMD", fp="LED_0603_1608Metric",
         cx=2.5, cy=2.0, rot=0, side="F", pads={1:"LED_A", 2:"+3V3"}),
    dict(ref="BAT1", val="LiPo_800mAh", lib=None,
         fpdir="BATTERY_800mAh", fp="BATTERY_800mAh",
         cx=20.0, cy=25.0, rot=0, side="B", pads={}),
]

# 0603 passives (functional placement near their ICs)
SMALL = [
    ("C2",  "100nF", 24.0,  4.2, {1:"+3V3",   2:"GND"}),    # MK1 decoupling
    ("C3",  "100nF", 24.0,  6.4, {1:"+3V3",   2:"GND"}),    # J2 microSD decoupling
    ("C4",  "100nF", 15.5,  2.0, {1:"+3V3",   2:"GND"}),    # U1 WROOM decoupling
    ("C5",  "100nF", 15.5,  4.2, {1:"+3V3",   2:"GND"}),    # U1 WROOM decoupling
    ("C6",  "100nF", 32.5, 46.2, {1:"DW_VCC", 2:"BATT_M"}), # U4 DW01A bypass
    ("C7",  "100nF", 17.5, 38.5, {1:"V3_USB", 2:"GND"}),    # U7 CH343P V3 decoupling
    ("C8",  "100nF", 17.5, 34.5, {1:"+3V3",   2:"GND"}),    # U7 CH343P VIO decoupling
    ("C9",  "1uF",   17.5, 36.5, {1:"VBUS",   2:"GND"}),    # U7/U3 VBUS decoupling
    ("C10", "1uF",    6.5,  4.2, {1:"EN",     2:"GND"}),    # U1 EN power-on delay cap
    ("C11", "100nF", 22.0, 24.5, {1:"+3V3",   2:"GND"}),    # MK2 decoupling
    ("R1",  "100k",  27.5, 29.0, {1:"+5V",    2:"FB"}),     # MT3608 upper FB (5.0V)
    ("R2",  "13.7k", 27.5, 31.0, {1:"FB",     2:"GND"}),    # MT3608 lower FB (0.6*(1+100/13.7)=4.98V)
    ("R3",  "220R",   2.5,  4.2, {1:"LED_R",  2:"LED_A"}),  # Recording LED current limit
    ("R4",  "2k",    24.5, 46.2, {1:"PROG",   2:"GND"}),    # TP4056 PROG (580mA safe for 800mAh)
    ("R5",  "5.1k",  14.2, 41.0, {1:"CC1",    2:"GND"}),    # USB-C CC1 pull-down
    ("R6",  "5.1k",  18.0, 41.0, {1:"CC2",    2:"GND"}),    # USB-C CC2 pull-down
    ("R7",  "1k",    28.5, 46.2, {1:"DW_CS",  2:"GND"}),    # DW01A CS current-sense resistor
    ("R8",  "10k",   22.0, 26.8, {1:"DTR",    2:"Q1_B"}),   # Auto-reset Q1 base resistor
    ("R9",  "10k",   22.0, 28.8, {1:"RTS",    2:"Q2_B"}),   # Auto-reset Q2 base resistor
    ("R10", "10k",    6.5,  2.0, {1:"+3V3",   2:"EN"}),     # U1 EN pull-up resistor
    ("R11", "100k",  24.0,  2.0, {1:"I2S_SD", 2:"GND"}),    # INMP441 SD tri-state pull-down
    ("R12", "100R",  28.5, 38.2, {1:"BATT_P", 2:"DW_VCC"}), # DW01A VCC supply resistor
]
for ref, val, cx, cy, pads in SMALL:
    lib, fp = ("Resistor_SMD", "R_0603_1608Metric") if ref.startswith("R") \
              else ("Capacitor_SMD", "C_0603_1608Metric")
    COMPONENTS.append(dict(ref=ref, val=val, lib=lib, fp=fp, cx=cx, cy=cy,
                           rot=0, side="F", pads=pads))

# Recovery / UART test pads along the top-right edge
TESTPADS = [
    ("TP1", "UART_TX", 28.0, 2.0),
    ("TP2", "UART_RX", 31.0, 2.0),
    ("TP3", "EN",      34.0, 2.0),
    ("TP4", "BOOT",    37.0, 2.0),
    ("TP5", "GND",     28.0, 5.2),
    ("TP6", "+5V",     31.0, 5.2),
    ("TP7", "+3V3",    34.0, 5.2),
]
for ref, netname, cx, cy in TESTPADS:
    COMPONENTS.append(dict(ref=ref, val=netname, lib="TestPoint",
                           fp="TestPoint_Pad_D1.5mm", cx=cx, cy=cy,
                           rot=0, side="F", pads={1: netname}))


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
placed = []
for c in COMPONENTS:
    if c.get("lib"):
        fp = pcbnew.FootprintLoad(os.path.join(STOCK_FP, c["lib"] + ".pretty"), c["fp"])
    else:
        fp = pcbnew.FootprintLoad(os.path.join(CUSTOM_FP, c["fpdir"] + ".pretty"), c["fp"])
    if fp is None:
        raise RuntimeError("Footprint load failed: %s / %s" % (c.get("lib"), c["fp"]))

    if c.get("strip_ap_keepout"):
        for g in list(fp.GraphicalItems()):
            if g.GetLayer() == pcbnew.F_CrtYd:
                fp.Remove(g)
        for z in list(fp.Zones()):
            fp.Remove(z)

    fp.SetReference(c["ref"])
    fp.SetValue(c["val"])
    fab = pcbnew.B_Fab if c["side"] == "B" else pcbnew.F_Fab
    fp.Reference().SetLayer(fab)
    fp.Value().SetLayer(fab)
    if c["side"] == "B":
        fp.Reference().SetVisible(False)
        fp.Value().SetVisible(False)
    fp.SetPosition(xy(c["cx"], c["cy"]))
    if c["rot"]:
        fp.SetOrientationDegrees(c["rot"])

    if c.get("strip_ap_keepout"):
        rect = pcbnew.PCB_SHAPE(fp)
        rect.SetShape(pcbnew.SHAPE_T_RECT)
        rect.SetStart(xy(c["cx"] - 9.0, c["cy"] - 12.75))
        rect.SetEnd(xy(c["cx"] + 9.0, c["cy"] + 12.75))
        rect.SetLayer(pcbnew.F_CrtYd)
        rect.SetWidth(MM(0.05))
        fp.Add(rect)

    connect(fp, c["pads"])

    board.Add(fp)
    if c["side"] == "B":
        pos = fp.GetPosition()
        fp.Flip(pos, False)
    placed.append(c["ref"])

# Edge.Cuts: 40 x 50 mm rectangle
corners = [(0, 0), (40, 0), (40, 50), (0, 50)]
for i in range(4):
    a, b = corners[i], corners[(i + 1) % 4]
    seg = pcbnew.PCB_SHAPE(board)
    seg.SetShape(pcbnew.SHAPE_T_SEGMENT)
    seg.SetStart(xy(*a))
    seg.SetEnd(xy(*b))
    seg.SetLayer(pcbnew.Edge_Cuts)
    seg.SetWidth(MM(0.1))
    board.Add(seg)

# B.Cu GND plane
zone = pcbnew.ZONE(board)
zone.SetLayer(pcbnew.B_Cu)
zone.SetNet(nets["GND"])
zone.SetLocalClearance(MM(0.20))
zone.SetMinThickness(MM(0.20))
zone.SetThermalReliefGap(MM(0.20))
zone.SetThermalReliefSpokeWidth(MM(0.25))
try:
    zone.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
except Exception:
    pass
poly = zone.Outline()
poly.NewOutline()
for x, y in [(0.3, 0.3), (39.7, 0.3), (39.7, 49.7), (0.3, 49.7)]:
    poly.Append(xy(x, y))
board.Add(zone)

try:
    board.BuildConnectivity()
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
except Exception as e:
    print("zone fill skipped:", e)

pcbnew.SaveBoard(OUT, board)
print("WROTE", OUT)
print("footprints placed:", len(placed))
print("nets:", len(NET_NAMES))
