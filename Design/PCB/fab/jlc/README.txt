JLCPCB-ready board files — Brain2 v2 pendant (40 x 50 mm, 2-layer)
====================================================================

Board:   brain2_pendant.kicad_pcb (40 mm wide x 50 mm tall)
Layers:  2 (F.Cu, B.Cu), GND plane on B.Cu

Upload these files to JLCPCB:
  brain2_pendant-F_Cu.gtl          top copper
  brain2_pendant-B_Cu.gbl          bottom copper
  brain2_pendant-F_Mask.gts        top solder mask
  brain2_pendant-B_Mask.gbs        bottom solder mask
  brain2_pendant-F_Silkscreen.gto  top silkscreen
  brain2_pendant-B_Silkscreen.gbo  bottom silkscreen
  brain2_pendant-F_Paste.gtp       top paste (assembly)
  brain2_pendant-B_Paste.gbp       bottom paste (assembly)
  brain2_pendant-Edge_Cuts.gm1     board outline
  brain2_pendant.drl               drill file
  pos_front.csv / pos_back.csv     pick-and-place (SMD assembly)

Notes
-----
- The Li-Po battery cell (BAT1) is NOT a PCB part. It is a mechanical-only
  placeholder, excluded from the pick-and-place files and with no copper in
  the Gerbers. Do NOT try to order/assemble it. It is attached by hand to
  the JST-PH receptacle (J3, on the back), which IS in pos_back.csv.
- JP1 (power-switch port) and J4 (pause-button port) are 2-pin through-hole
  headers for enclosure wiring. They are deliberately EXCLUDED from the SMT
  pick-and-place files (hand-solder after assembly); their pads/drills ARE in
  the Gerbers and drill file. Neither has a part to order from JLCPCB.
- Board is fully routed: KiCad DRC reports 0 violations and 0 unconnected
  items. All 53 components are placed and every net is connected.
- Authoritative pin map: Design/PIN_MAP.md (pause button = GPIO7, not GPIO4).
- Default fab stackup is fine: 1.6 mm FR-4, 1 oz copper, green solder mask,
  HASL or ENIG. Board is 40x50 mm so it is within JLCPCB's standard size.
