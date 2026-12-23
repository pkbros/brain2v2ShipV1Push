# Brain2 v2 pendant PCB — builder pack

Everything needed to **fabricate and assemble** the board, or to **modify and re-export** it.
Board: **40 × 50 mm, 2-layer, 53 footprints, 38 nets, fully routed, DRC 0 violations / 0 unconnected.**

---

## 1. What is in this pack

| Folder | Contents | Who needs it |
|---|---|---|
| `01_Fabrication/` | Gerbers (`.gtl .gbl .gts .gbs .gto .gbo .gtp .gbp .gm1`), drill `brain2_pendant.drl`, job file, `pos_front.csv`, `pos_back.csv` | PCB fab + SMT assembly |
| `01_Fabrication/gerbers_upload.zip` | The exact ZIP to upload to a fab house (files at ZIP root) | PCB fab |
| `02_KiCad/` | `brain2_pendant.kicad_pcb`, `.kicad_pro`, `.kicad_prl`, `footprints/`, `3dmodels/` | Anyone who edits the design |
| `03_Docs/` | `PIN_MAP.md`, `NETLIST_DIFF.md`, `README_KICAD.md`, `PCB_BOM.md` | Builder / bring-up |
| `04_Preview/` | `component_map.png` (labelled map of all 53 parts), `board_top.svg`, `board_3d_preview.pdf` | Assembly reference |
| `05_Scripts/` | `build_pcb.py`, `route_pcb.py`, `make_labels.py`, `make_component_map.py`, `solve_placement.py` | Regenerating the board |
| `06_3D/` | `brain2_pendant.step`, `brain2_pendant_full.wrl` | Enclosure design |

**Minimal hand-off** (fab + assembly only): `01_Fabrication/`, `04_Preview/component_map.png`, `03_Docs/PCB_BOM.md`, `03_Docs/PIN_MAP.md`.

---

## 2. Ordering the bare PCB

1. Upload `01_Fabrication/gerbers_upload.zip` to the fab house. It parses as **2 layers, 40 × 50 mm**.
2. Settings used for the quote:
   - FR-4, 2 layers, 1.6 mm, 1 oz copper, green mask, white silkscreen
   - **Surface finish: ENIG** (recommended — 0.5 mm-pitch QFN and 0.4 mm-pitch LGA pads)
   - Tented vias, no gold fingers, **no castellated holes**, no impedance control
   - 100 % flying-probe test
3. **Verify in the fab's drill/preview view** that the two **0.65 mm NPTH acoustic holes** at board `(20, 4)` and `(20, 46)` are present and **open** (not tented, not plated, not plugged). The bare INMP441 bottom ports sit directly over them.
4. A stencil (top + bottom, 0.1 mm) is worth ordering if you reflow by hand.

---

## 3. Assembly notes

- **Mics (MK1, MK2) are on the BOTTOM (B.Cu) side**, rotated so their acoustic port faces the board. They are bare **INMP441 LGA-9** (4.72 × 3.76 × 1.00 mm) — not breakout modules.
  - MK1 at `(20, 4)`: L/R strapped to **+3V3** (left channel)
  - MK2 at `(20, 46)`: L/R strapped to **GND** (right channel)
- **microSD socket (J2)** is rotated 90° — the card mouth faces the **right edge** of the board.
- **U7 CH343P** is a QFN-16 on 0.5 mm pitch; **U6 MT3608** is SOT-23-6. Use the stencil.
- Full part list: `03_Docs/PCB_BOM.md`. Placement: `01_Fabrication/pos_front.csv` (top) and `01_Fabrication/pos_back.csv` (bottom).
- Read `04_Preview/component_map.png` first — it labels all 53 parts by function.

---

## 4. Bring-up order

1. Power only: USB-C in, measure **VBUS → +5V (boost) → +3V3 (LDO)** with no battery.
2. Battery path: TP4056 charge current set by `R4 = 2 kΩ`; protection is DW01A + FS8205A.
3. Master switch `JP1` connects `BATT_P` to `VBAT` (boost/load).
4. Pause button: `SW1` on top side, `J4` header in parallel, both on `BTN` → GPIO7.
5. USB-UART: `U7` CH343P with Q1/Q2 auto-reset into `EN` / `BOOT`; recovery pads `TP1–TP7`.
6. I2S mics: `SCK = GPIO18`, `WS = GPIO17`, `SD = GPIO16`.
7. microSD: `CS/MOSI/SCK/MISO = GPIO10/11/12/13`, 3.3 V logic.

Pin truth table (GPIO ↔ module pad ↔ net): `03_Docs/PIN_MAP.md`.

---

## 5. Editing / regenerating

Open `02_KiCad/brain2_pendant.kicad_pcb` in KiCad 10 and press **Alt+3** for the 3D view.
The footprints reference 3D models via `${KIPRJMOD}/3dmodels/...`, so **keep `02_KiCad/` intact** (move the folder, don't just copy the `.kicad_pcb` out of it).

To regenerate from scripts (`05_Scripts/`, run with Python 3.11):

```
python -B build_pcb.py          # writes brain2_pendant.kicad_pcb (53 footprints, 38 nets)
python -B route_pcb.py          # hybrid A* router: 38 nets, 0/0
make_labels.py / make_component_map.py
kicad-cli pcb drc --severity-all --output drc_report.txt brain2_pendant.kicad_pcb
```

Expected result: `Found 0 violations`, `Found 0 unconnected items`.

**Text-only hand-off:** `05_Scripts/make_design_md.py` regenerates
`BRAIN2_PENDANT_DESIGN.md` — the whole board as one self-contained markdown file
(specs, placement, complete netlist, pin maps, BOM). That is the file to send to
a person or an AI when a ZIP cannot be shared.

---

## 6. Known caveats

- **No KiCad schematic exists.** The board is generated directly from a verified netlist. `NETLIST_DIFF.md` documents the electrical equivalence with the working perfboard and the firmware pin map.
- **3D STEP export** contains stock models only (KiCad cannot embed the custom VRML), so `brain2_pendant.step` is fine for enclosure fit but will not show the mics/battery as detailed solids. Use `brain2_pendant_full.wrl` for a fully populated view.
- The board is electrically v2 hardware, not a drop-in replacement for the current pendant: firmware TDoA thresholds need re-fitting for the new mic geometry (DX = 0, DY = 42 mm).
