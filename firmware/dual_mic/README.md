# 48 kHz TDoA Dual-Mic Spatial Sensing System (DOIT ESP32-S3 N8R2 + 2x INMP441)

> **SUPERSEDED — DO NOT USE AS A DESIGN REFERENCE.** This early sketch pairs
> TDoA with "Acoustic Baffle Differential Loudness". **Loudness is banned as
> owner evidence** (it tags the loudest person, not the owner) and is not in
> the current firmware. The claim that the device "deterministically
> separates" owner/partner is also withdrawn: the current build is a measured
> *witness* (92.3 % hand-labelled / 95.0 % pooled) with a known blind side.
> Current design: `firmware/dual_mic_rec_v4/DESIGN.md`.

> **Goal**: Turn the pendant into a true 3D spatial acoustic sensor using **48 kHz Time Difference of Arrival (TDoA)** combined with **Acoustic Baffle Differential Loudness** to deterministically separate:
> 1. **Owner speaking** (Above / Mouth proximity)
> 2. **Conversation partner in front** (Front horizontal plane)
> 3. **Side-by-side companion walking together** (Grazing angle $\tau \approx 0\ \mu\text{s}$, $\Delta\text{dB} \approx 0\text{ dB}$)

---

## 1. Physical Geometry & Acoustic Physics

```text
                     [ OWNER'S MOUTH ]
                             │
                      ~15 cm │ Sound travels down (+Y)
                             ▼
                    ┌─────────────────┐
                    │  Top Mic (+Y)   │  ◄── Hit FIRST (t = 0 µs)
                    ├─────────────────┤
                    │   Pendant Box   │  ◄── Sound travels d = 2.3 cm (~67 µs)
                    ├─────────────────┤
    [ Front Mic ] ──┤  Front Mic (+Z) │  ◄── Hit SECOND (t = +67 µs)
    (Acoustic Port) └─────────────────┘
           ▲
           │
           │  Sound from Front Partner travels in along +Z axis
           │  (Hits Front Mic FIRST, Top Mic SECOND: lag < 0 µs)
```

### Acoustic Physics Constants
- **Baseline Port Distance ($d$)**: **$2.3\text{ cm}$ ($0.023\text{ m}$)** center-to-center between Mic 1 and Mic 2 port holes.
- **Speed of Sound ($c$)**: $343.0\text{ m/s}$ ($0.0343\text{ cm/\mu s}$).
- **Maximum Acoustic Flight Time ($\Delta t_{\max}$)**:
  $$\Delta t_{\max} = \frac{0.023\text{ m}}{343\text{ m/s}} \approx \mathbf{67.06\ \mu\text{s}}$$
- **Sample Rate**: **$48,000\text{ Hz}$** ($T_s = 20.8333\ \mu\text{s}$ per sample).
- **Physical Sample Lag Range**:
  $$\text{Max Sample Delay} = \frac{67.06\ \mu\text{s}}{20.8333\ \mu\text{s}} = \mathbf{\pm 3.22\text{ samples}}$$

### Spatial Separation Matrix

| Acoustic Source | Relative Position | Arrival Lag ($\tau$) | Elevation ($\phi$) | Loudness ($\Delta\text{dB}$) | LED Color |
|---|---|---|---|---|---|
| **Owner** | Straight Above ($+Y$, ~15 cm) | **$+45$ to $+67\ \mu\text{s}$** | **$+40^\circ \text{ to } +90^\circ$** | **$\ge +2.5\text{ dB}$** | **GREEN** |
| **Front Partner** | In Front ($+Z$, 1 m) | **$-30$ to $-67\ \mu\text{s}$** | **$-10^\circ \text{ to } +20^\circ$** | **$\le -1.2\text{ dB}$** | **BLUE** |
| **Side Walker** | Walking Side-by-Side ($\pm X$, 0.8 m) | **$\vert{}\tau\vert{} \le 20\ \mu\text{s}$** | **$\approx 0^\circ$** | **$\vert{}\Delta\text{dB}\vert{} \le 1.8\text{ dB}$** | **AMBER** |
| **Ambient / Silence** | Room Tone / Diffuse Noise | Random / Uncorrelated | $\approx 0^\circ$ | $\approx 0\text{ dB}$ | **OFF** |

---

## 2. Wiring Scheme (Shared I2S Bus)

Both INMP441 microphones connect to the exact same I2S clock and data pins on the ESP32-S3:

| INMP441 Pin | Mic 1 (Front / World) | Mic 2 (Top / Owner) | ESP32-S3 Pin | Notes |
|---|---|---|---|---|
| **VDD** | VDD | VDD | **3V3** | **3.3V ONLY! Never connect to 5V.** |
| **GND** | GND | GND | **GND** | Shared ground |
| **SD**  | SD  | SD  | **GPIO16** | Shared serial data line |
| **WS**  | WS  | WS  | **GPIO17** | Shared word select / LRCLK |
| **SCK** | SCK | SCK | **GPIO18** | Shared bit clock / BCLK |
| **L/R** | **GND** | — | **GND** | **Left Channel** (Front face / +Z axis) |
| **L/R** | — | **3V3** | **3V3** | **Right Channel** (Top face / +Y axis) |

### Status LED (Common-Anode on DOIT Board)
- **Red**: GPIO14 (LOW = ON)
- **Green**: GPIO15 (LOW = ON) — *Owner detected*
- **Blue**: GPIO9 (LOW = ON) — *Front Partner detected*
- **Amber (Red + Green)**: *Side-by-side Walker detected*

```mermaid
flowchart LR
  subgraph M1["Mic 1 (Front / World)"]
    M1_VDD["VDD"]
    M1_GND["GND"]
    M1_SD["SD"]
    M1_WS["WS"]
    M1_SCK["SCK"]
    M1_LR["L R"]
  end

  subgraph M2["Mic 2 (Top / Owner)"]
    M2_VDD["VDD"]
    M2_GND["GND"]
    M2_SD["SD"]
    M2_WS["WS"]
    M2_SCK["SCK"]
    M2_LR["L R"]
  end

  subgraph ESP["DOIT ESP32-S3 N8R2"]
    P3V3["3V3 Rail"]
    PGND["GND Rail"]
    P16["GPIO16 (SD)"]
    P17["GPIO17 (WS)"]
    P18["GPIO18 (SCK)"]
  end

  M1_VDD --- P3V3
  M2_VDD --- P3V3
  M1_GND --- PGND
  M2_GND --- PGND
  M1_SD --- P16
  M2_SD --- P16
  M1_WS --- P17
  M2_WS --- P17
  M1_SCK --- P18
  M2_SCK --- P18
  M1_LR --- PGND
  M2_LR --- P3V3
```

---

## 3. Upload Settings (Arduino IDE)

Open `firmware/dual_mic/dual_mic.ino` in Arduino IDE.

Configure under **Tools**:
- **Board**: `ESP32S3 Dev Module`
- **USB CDC On Boot**: **Disabled** *(CRITICAL: DOIT board routes CH343 COM3 to UART0)*
- **Flash Size**: `8MB`
- **PSRAM**: `QSPI` (or Disabled)
- **Port**: `COM3`

Click **Upload**.

---

## 4. Real-Time 3D Web Visualizer

We provide a real-time **Three.js 3D dashboard** displaying the pendant enclosure to scale, live 3D sound vectors, microsecond TDoA gauges, and speaker badges:

```powershell
.venv\Scripts\python.exe tools\visualize_3d_mic.py --port COM3
```

It automatically opens `http://localhost:8080` in your browser.

> **Testing without hardware?** Run with the simulation flag:
> ```powershell
> .venv\Scripts\python.exe tools\visualize_3d_mic.py --sim
> ```

### What You See in the 3D Scene:
1. **Pendant Box at Origin**: Front mic port on $+Z$ face, Top mic port on $+Y$ face, with the $2.3\text{ cm}$ baseline line.
2. **Dynamic 3D Ray & Pulsing Sphere**: Moves smoothly toward the detected sound source in 3D space:
   - **Green Ray pointing up**: Owner speaking from above.
   - **Blue Ray pointing forward**: Partner speaking in front.
   - **Amber Ray pointing sideways**: Side-by-side companion speaking.
3. **Live Telemetry HUD**: Shows continuous `lag_us` ($-67\ \mu\text{s}$ to $+67\ \mu\text{s}$), $\Delta\text{dB}$, $\phi$ elevation, and correlation confidence.

---

## 5. The 3-Position Live Spatial Test Protocol

Close the 3D visualizer or Serial Monitor before running the guided logger:

```powershell
.venv\Scripts\python.exe tools\log_serial.py --port COM3 --mount dual_mic --guide dual_mic
```

Perform the 3 positions:
1. **SILENCE (10s)**: Sit still, lips closed (establishes ambient floor).
2. **POSITION 1 — OWNER (20s)**: Count `1 to 20` aloud facing the top mic (~15 cm). 
   - *Expected: Green LED on, $\tau \approx +55\ \mu\text{s}$, $\Delta\text{dB} \ge +4\text{ dB}$*.
3. **SILENCE (5s)**: Lips closed.
4. **POSITION 2 — FRONT PARTNER (20s)**: Partner speaks from 1 m directly in front (or play speech from phone 1 m in front).
   - *Expected: Blue LED on, $\tau < 0\ \mu\text{s}$, $\Delta\text{dB} \le -1.5\text{ dB}$*.
5. **SILENCE (5s)**: Lips closed.
6. **POSITION 3 — SIDE WALKER (10s)**: Partner speaks while standing side-by-side with you (or walk in place).
   - *Expected: Amber LED on, $\tau \approx 0\ \mu\text{s}$, $\Delta\text{dB} \approx 0\text{ dB}$*.

---

## 6. Automated Scoring & Acceptance Criteria

Run the scorer:

```powershell
.venv\Scripts\python.exe tools\score_dual_mic.py --latest
```

### Pass / Fail Criteria
- **Loudness Separation Gap**: $\Delta\text{dB}_{\text{owner}} - \Delta\text{dB}_{\text{partner}} \ge \mathbf{6.0\text{ dB}}$
- **TDoA Timing Separation Gap**: $\tau_{\text{owner}} - \tau_{\text{partner}} \ge \mathbf{40.0\ \mu\text{s}}$
- **Owner Classification Recall**: $\ge \mathbf{80\%}$
- **Partner / Walker False Positives**: $\le \mathbf{10\%}$

---

## 7. How to Report Back

Paste:
1. The boot self-test lines (`ambient_front` and `ambient_top`).
2. The summary scorecard table from:
   ```powershell
   .venv\Scripts\python.exe tools\score_dual_mic.py --latest
   ```
