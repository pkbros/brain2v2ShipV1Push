# Pendant v3a — Two Decks + Wall Power Bay (Rev E)

> v1 was ~66 mm tall: too much for a necklace. v3a keeps 2 perfboard decks and moves battery, boost, charger and controls into the shell walls, trading height for width.
> Interactive build: open `pendant_v3.html` (three.js, vendored in `vendor/` — works offline). `three.min.js` + `OrbitControls.js` are r147 UMD builds, no modules, no network.

## 1. Stack (Y = up, units mm, origin at stack center)

```mermaid
flowchart TB
  FC["Front cover 2"] --> SDC["SD adapter 10 (tallest)"]
  SDC --> DB["Deck B perfboard 1.6 — mic + SD + LED"]
  DB --> GAP["Inter-deck gap 2"]
  GAP --> ESPC["ESP32-S3 body 10"]
  ESPC --> HDR["Socket headers 6 (or 1 mm wire links)"]
  HDR --> DA["Deck A perfboard 1.6 — ESP only"]
  DA --> BC["Back cover 2"]
```

| Variant | Total |
|---|---|
| Socket headers (ESP swappable) | **35.2 mm** |
| Wire links (toggle in viewer) | **30.2 mm** |

Uniform decks 20×32 holes (50.8 × 81.3 mm), portrait, USB south. Shell 68 × 100 outer, 2 mm walls.

## 2. Wall assignments (verified by AABB test, 36 pairs, 0 overlaps)

| Where | Part | Clearance note |
|---|---|---|
| +X bay (13.2 wide) | Boost 11×23×45 (smaller unit assumed, ~4 mm under the XL6009) | 2.2 mm total side clearance — measure on arrival |
| +X bay | 800 mAh cell 5×25×37, foam-taped | 3 mm Z-gap to boost; nothing hot adjacent |
| -Z end wall | TP4056 30×18×4, USB-C faces the bottom cutout | Moved off the left wall: it collided with the SD adapter (caught by test) |
| -Z end wall | Power switch 8×8×7 (TO-BUY latching, X 4..12) | Until it arrives, join its two wires with a link |
| -Z end wall | Voice button 7×7×7, GPIO4 (X 17.5..24.5) | GPIO0 stays untouched (S3 BOOT strap) |
| -X wall | Free wiring channel | Keep power/signal runs here, twisted pairs |

## 3. Pins (unchanged from Rev D — same firmware)

I2S 16/17/18 · SPI 12/13/11/10 · mic VDD = 3V3 only · SD VCC = 5V bus · button GPIO4 · LED GPIO7+220R · boost OUT = 5.00 V set before anything connects · cell to B+/B− LAST.

## 4. To buy / confirm

- Smaller boost module (~11 mm tall assumed — update dims on arrival, the viewer reads them from one table).
- Latching push-push switch ~8×8 mm.
- Third brown board only if a deck gets butchered — v3a needs two 20×32 decks (three 45×35 stocks cover it with spare).
- Decide headers vs wire links after the first bench power-up (toggle in the viewer shows both heights).

## 5. Build order

Deck A + ESP on USB bench power → Stage A/B/C proven → Deck B + SD → wall power (boost→5.00 V first, cell LAST) → stack → end-wall controls → covers.

## 6. Rev E1 — rotation-proof labels

Fixed offsets made tags drift from their parts on rotate. Now: every tag sits outward from the view center along its own radial (valid at any angle), with a leader line back to its anchor; a vertical pass guarantees 24 px separation; buried tags dim via raycast (throttled). Unit-tested in Node across 8 simulated rotations + coincident anchors: in-bounds, separated, outward, deterministic.

## 7. Rev E2 — tags stay bright (occlusion fix)

Tags looked faded because the dimming check counted the translucent covers as blockers. Rule now: ghosts (covers 0.28, ghosted walls 0.2) never occlude, and a part never occludes itself (decorative meshes carry their parent's pname). Opaque walls still dim correctly. Type bumped to 11 px. Unit-tested: cover-in-front stays bright, wall-in-front still dims.

## 8. Rev E3 — light on the GPU (no more 60 fps treadmill)

Two changes, same picture: (1) perfboard holes are a printed canvas texture on the board's top face, not 1,280 instanced cylinders — the hole-grid toggle just swaps the face material; (2) render-on-demand — `controls.update()` still ticks for smooth damping, but GL frames, label rebuilds and HUD only run while something actually changed (orbit, explode, toggles, resize). Idle tab = zero frames. Verified: all suites green (geometry, labels, occlusion).
