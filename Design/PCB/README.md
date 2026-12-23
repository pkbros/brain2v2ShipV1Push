# Brain2 pendant — KiCad PCB (all PCB/KiCad files are in THIS folder)

Open `brain2_pendant.kicad_pcb` in KiCad → **Alt+3** for 3D view.

**Status: 40 × 50 mm, 2-layer, 53 footprints, 38 nets, fully routed, DRC 0 violations / 0 unconnected.**

## Sharing this board with someone else

- **Share with a person or an AI as one file → `BRAIN2_PENDANT_DESIGN.md`.**
  Self-contained dossier: specs, full component placement, the complete netlist
  (every pad), pin maps, BOM, assembly and bring-up order. Generated from the
  board file by `make_design_md.py`, so it cannot drift from the design.
- **Share for fabrication/assembly → `brain2_pendant_BUILDER_PACK.zip`.** It
  contains the Gerbers + drill + pick-and-place, the editable KiCad project, the
  custom footprints/3D models, BOM, pin map, previews and the generator scripts.
  See `README_FOR_BUILDER.md` inside that ZIP.

## Start here — what is what

- **`preview/component_map.png`** ← **open this first.** Colour-coded map of
  every component with a full legend (what each part is). Dashed = back side.
- `PIN_MAP.md` — authoritative pin map (GPIO ↔ module pad ↔ net ↔ port),
  power-switch port, pause-button port, acoustic holes.
- `NETLIST_DIFF.md` — PCB netlist vs the working perfboard + firmware.
- `README_KICAD.md` — full build details, 3D-model scale note, next steps.

## Files

| File | Purpose |
|---|---|
| `brain2_pendant.kicad_pcb` | Board: 53 footprints, 38 nets, 40×50 mm, fully routed, DRC 0/0 |
| `brain2_pendant.kicad_pro` | Project settings (DRC rules) |
| `drc_report.txt` | DRC output — 0 violations, 0 unconnected |
| `preview/component_map.png/svg` | **Labelled component map + legend** |
| `preview/front_labeled.png`, `back_labeled.png` | Silkscreen-labelled 2D renders |
| `board_3d_preview.pdf` | Rendered 3D views of the assembled board |
| `brain2_pendant_full.wrl` | Full board as VRML mesh (all models embedded) |
| `brain2_pendant.step` | STEP board (stock models only) |
| `fab/` | Gerbers, drill, pick-and-place, job file |
| `fab/jlc/` | Clean JLCPCB-ready subset + README |
| `brain2_pendant_gerbers_full.zip` | Fab upload ZIP (all layers + drill + pos) |
| `brain2_pendant_gerbers_jlc.zip` | Smaller fab upload ZIP (essential layers) |
| `BRAIN2_PENDANT_DESIGN.md` | **Whole design as one text file** — placement, netlist, pin maps, BOM (share this with a person or an AI) |
| `brain2_pendant_BUILDER_PACK.zip` | **Everything, packaged for hand-off** |
| `footprints/`, `3dmodels/` | Custom footprints/models (INMP441, battery, ports, inductor) |
| `build_pcb.py`, `route_pcb.py`, `solve_placement.py`, `make_labels.py`, `make_component_map.py` | Reproducible generators (run with `D:\APPS\bin\python.exe -B <script>`) |

## Build order (from this folder)
1. `solve_placement.py` → prints CENTRES
2. `build_pcb.py` → writes the `.kicad_pcb` (paste CENTRES if placement changed)
3. `route_pcb.py` → routes all nets (hybrid A* + pre-routes)
4. `make_labels.py` → adds silkscreen labels (what each part is)
5. `make_component_map.py` → regenerates the labelled map
6. `kicad-cli pcb drc` → verify 0 violations, then export Gerbers/pos/3D

**Keep the custom 3D models in `3dmodels/`** — the footprints reference them via
`${KIPRJMOD}/3dmodels/...`, which resolves to this folder. If you move the
project, move the whole folder.

Parent folder `../` holds the historical design docs (PCB_SINGLE_BOARD.md,
PCB_BOM.md, TRACKER_DESIGN.md, COMP_DIMS.MD, old HTML concepts) and screenshots.
