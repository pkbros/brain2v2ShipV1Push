# Pendant 3-Deck Stack — Architecture (Rev D)

> Mechanics after `akcodes-py/ai_pendant_3d_view` (friend's 3D design). Pins from OUR docs (`../firmware/pendant_rec/`, DevKitC-1 image).
> Interactive build: open `pendant_stack.html` (3D iso + per-deck 2D front/back + wire stepper). Nothing outside `Design/` touched.

## 1. What we took from the friend's design

- 3-deck sandwich, **ESP32 in the middle**, signals up / power up from below.
- Deck 1 = mic + SD + LED + button + power switch, all facing a front cover with matching holes + mic pinhole.
- 8.4 mm standoffs, layer-explosion 0–75 mm, per-layer isolation (all copied into our viewer).
- Power-switch idea: a latching switch that **breaks the positive rail between charger and boost** (theirs: slide; viewer: push-push — we spec latching push-push).
- Refined mic dims **14×11×3.5 mm** (theirs, more precise than our hand-scale 15×15×10 — layout uses theirs; confirm against your module).

## 2. Pin reconciliation — theirs vs ours (READ THIS)

Their `electrical_connections.md` targets a classic ESP32 pinout. Our firmware + S3 board need different pins. **Our column is what you solder.**

```mermaid
flowchart TB
  BAT["800mAh cell"] --> CHG["TP4056 B+/B-"]
  CHG -->|OUT+| SW["Deck-1 power switch"]
  SW -->|loop back| BST["XL6009 IN+"]
  CHG -->|OUT- direct| BST
  BST -->|5V bus up| ESP["ESP32-S3 5V pin"]
  BST -->|5V bus up| SDC["SD VCC"]
  ESP -->|3V3| MIC["Mic VDD"]
```

| Signal | Friend's doc | **Our build** | Why different |
|---|---|---|---|
| I2S SD / WS / SCK | GPIO 32 / 15 / 14 | **GPIO 16 / 17 / 18** | `pendant_rec.ino` firmware pins |
| SPI CS / SCK / MOSI / MISO | GPIO 5 / 18 / 23 / 19 | **GPIO 10 / 12 / 11 / 13** | `pendant_rec.ino` firmware pins |
| Button | GPIO 0 | **GPIO 4** | GPIO0 is the S3 BOOT strap — using it as a button breaks boot. GPIO4 is free. |
| LED (+220Ω) | GPIO 2 | **GPIO 7** | Keeps our documented reserve pin; functionally identical |
| Boost | MT3608 | **XL6009 (blue pot)** | The part you actually own; same role, set 5.00V |
| Charger | TP4056 generic | **TP4056 Type-C, B/B + OUT/OUT** | Your exact board |
| Power switch | slide / push-push | **latching push-push (TO-BUY)** | Same loop position: TP OUT+ → switch → boost IN+ |
| Mic module | 14×11×3.5 mm | **14×11×3.5 mm (adopted)** | Their measurement beats our hand-scale guess |

## 3. Deck map (uniform 20×32 holes ≈ 5.1×8.1 cm portrait, USB south, no rotation)

| Deck | Carries | Pins per module |
|---|---|---|
| **Deck 1 (front)** | SD adapter (6: VCC GND SCK MISO MOSI CS) · mic (6: VDD GND SD WS SCK L/R) · LED (2) · button (2) · switch (2, TO-BUY) | 18 on-board wires + 13 west headers down + 2-row switch feed east |
| **Deck 2 (middle)** | ESP32-S3 (44 = 2×22 header) | 15 on-board wires + 13 west headers up + 2 west power headers down + 2 insulated switch pass-holes (never soldered here) |
| **Deck 3 (power)** | XL6009 (4) · TP4056 (4 + USB-C) · cell (2, taped under) | 7 on-board wires + 2 west headers up + switch-loop feed east |

Vertical soldered headers total: **15** (13 west Deck1↔Deck2: 3V3/GND/I2S×3/SPI×4/BTN/LED/5Vpass/GNDpass · 2 west Deck2↔Deck3: 5V/GND).
Switch loop: Deck-1 terminals → east feed holes (col 20, rows Z–AA) → insulated pair straight through Deck-2 holes → Deck-3 feed → TP OUT+ out / boost IN+ back.

## 4. Power path (with switch)

Cell → TP4056 B+/B− → TP OUT+ → UP to Deck-1 switch T1 → switch → T2 → DOWN to Deck-3 → XL6009 IN+ ··· TP OUT− → XL6009 IN− direct ··· XL6009 OUT+ (5.00V) → 5V bus UP Deck3→Deck2→Deck1 → ESP 5V pin + SD VCC ··· ESP 3V3 → mic VDD only.

## 5. To buy / cut

- **3× brown dot boards 45×35** (one 20×32 deck + spare per stock), or cut Deck 1 first and prove it before buying rest.
- **Latching push-push switch** (~8×8 mm, 2 tabs) — until it arrives, join the two FEED holes with a wire link (documented in Deck-1 caption).
- **M3 brass standoffs 8.4 mm** + screws; 2×22 female headers for the ESP (socketed, not soldered direct); insulated silicone wire.
- Covers (cardboard per friend's repo) come after the stack records.

## 6. Build order

Deck 3 power (boost→5.00V first, cell LAST) → Deck 2 ESP (USB bench test, Stage A) → Deck 1 controls → stack with headers (continuity per riser) → Stage B/C → covers.

## 7. Rev D1 — 3D viewer fixes (headless-screenshot debug loop)

- View auto-fits its bounds (recomputed on explode/isolate), so the stack is always centered and fully visible.
- Drag-to-rotate (full 360° azimuth) + ±15° buttons + reset + angle readout; verified finite viewBox at 8 angles × explode 0/75.
- Labels staggered with leader lines, drawn above all geometry; hover any block for its pin list.
- Debug method that stays: `chrome --headless --screenshot` → Read PNG → fix → repeat. Real bug caught this way: part heights passed as color strings (NaN bounds).
