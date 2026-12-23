# Dual-Mic 48 kHz TDoA Owner-Tagging SD Recorder (`dual_mic_rec`)

> **SUPERSEDED 2026-10-20 — DO NOT FLASH. Use `firmware/dual_mic_rec_v4/`.**
> This v3 build searched only ±83 µs and clipped there (71 % of owner frames
> were pinned at the clip), used the wrong documented geometry (27.9 mm
> baseline; the measured ports give 32.6 mm), and shipped thresholds
> (44 µs / 0.28) that do not transfer across sessions. The numbers below are
> kept as history; the authoritative geometry and algorithm live in
> `firmware/dual_mic_rec_v4/DESIGN.md`.

> **Firmware**: `firmware/dual_mic_rec/dual_mic_rec.ino`  
> **Hardware**: DOIT ESP32-S3 N8R2 + 2x INMP441 + MicroSD Card SPI + Button + RGB LED  
> **Key Metric**: **Pure Time Difference of Arrival (TDoA)** arrival lag ($\tau$), **NEVER loudness**.

---

## 1. Physical Geometry & Acoustic Physics

The two microphones are mounted inside the pendant enclosure on orthogonal faces at the same depth plane ($Z$):

```text
                     [ OWNER'S MOUTH ]
                            │
                     ~15 cm │ Sound travels down (+Y)
                            ▼
                    ┌─────────────────┐
                    │  Top Mic (+Y)   │  ◄── Hit FIRST (t = 0 µs)
                    │  (Port on top)  │      Top face, centered, 5mm behind top edge
                    ├─────────────────┤
                    │   Pendant Box   │  ◄── Baseline d = 27.9 mm (Δt_max = 81.3 µs)
                    ├─────────────────┤
    [ Front Mic ] ──┤  Front Mic (+Z) │  ◄── Hit SECOND (t = +50 to +81 µs)
    (Acoustic Port) └─────────────────┘      Front face, 26mm down, 10mm left, 5mm recessed
```

### Exact Physical Measurements:
* **Front Mic**: Mounted on front face, **26 mm** below the top edge, **10 mm** to the left of vertical center, recessed **5 mm** inward.
* **Top Mic**: Mounted on top face, centered horizontally, **5 mm** behind the top edge.
* **Depth Plane ($Z$)**: Both acoustic ports sit at the **exact same internal depth plane** ($\Delta Z = 0\text{ mm}$).
* **3D Coordinate Offsets**:
  $$\Delta X = 10.0\text{ mm}, \quad \Delta Y = 26.0\text{ mm}, \quad \Delta Z = 0.0\text{ mm}$$
* **Direct Baseline Distance ($d$)**:
  $$d = \sqrt{\Delta X^2 + \Delta Y^2 + \Delta Z^2} = \sqrt{10^2 + 26^2 + 0^2} = \sqrt{776} \approx \mathbf{27.86\text{ mm}}\ (0.0279\text{ m})$$
* **Maximum Acoustic Flight Time ($\Delta t_{\max}$)**:
  $$\Delta t_{\max} = \frac{0.0279\text{ m}}{343\text{ m/s}} \approx \mathbf{81.3\ \mu\text{s}}$$
* **Sample Period ($48\text{ kHz}$)**: $T_s = \frac{1}{48000} = 20.833\ \mu\text{s}$.
* **Max Search Window in Samples**:
  $$\text{Delay Samples} = \frac{81.3\ \mu\text{s}}{20.833\ \mu\text{s}} \approx \mathbf{\pm 3.90\text{ samples}}$$
  (Cross-correlation searches lags $k \in [-8, +8]$ samples [17 lags total] with 3-point parabolic sub-sample interpolation, preventing boundary clipping).

### Where to Change Geometry Constants:
If you adjust your 3D print or change hole positions, open `firmware/dual_mic_rec/dual_mic_rec.ino` and update lines 58-60:
```cpp
static const float DX_MM = 10.0f;  // Front mic offset from vertical center (mm)
static const float DY_MM = 26.0f;  // Vertical distance between mic holes (mm)
static const float DZ_MM = 0.0f;   // Depth difference (0.0 if same plane)
```
The firmware automatically recalculates `BASELINE_M`, `MAX_LAG_US`, and elevation angles.

---

## 2. Classification Logic: Why TDoA Only & The +X Axis Geometry

Loudness-based attribution was tested and decisively killed 4 independent times in this project (see `TRACKER.md`):
1. **Pendant Mic Test**: Owner was $-1.4\text{ dB}$ quieter than conversation partner.
2. **Median Overlap**: Owner and partner RMS medians were identical across 36 labeled segments.
3. **Acoustic Noise**: Fan hum and ambient sound occupy the identical energy band as quiet speech.
4. **Distance Modulation**: Head turns and walking modulate volume unpredictably.

### The +X Horizontal Offset & The $\tau \ge +42.0\ \mu\text{s}$ Threshold:
Because the Front mic is $10\text{ mm}$ to the left ($\Delta X = 10\text{ mm}$), the array baseline is tilted $21^\circ$ off vertical.
* A companion standing or walking horizontally on your **right side** ($+X$ axis) reaches the Top mic before the Front mic by up to:
  $$\tau_{\text{right\_partner}} = \frac{0.010\text{ m}}{343\text{ m/s}} \times 10^6 = +\mathbf{29.15\ \mu\text{s}}$$
* When the **Owner speaks** from mouth proximity (~15 cm above), the vertical $26\text{ mm}$ component dominates, producing **$+55\ \mu\text{s}$ to $+81.3\ \mu\text{s}$** of delay.
* Therefore, the owner threshold is set to **$\tau \ge +\mathbf{42.0\ \mu\text{s}}$**, which safely rejects right-side horizontal companions while capturing owner speech.

### Advanced DSP Enhancements in Firmware:
1. **2nd-Order Biquad Butterworth Bandpass (300 Hz – 3500 Hz @ 48 kHz)**:
   - High-pass 300 Hz eliminates body rustle, handling rumble, and flat $100\text{--}250\text{ Hz}$ vowel fundamentals.
   - Low-pass 3500 Hz completely eliminates spatial aliasing (array aliasing limit $f_{\text{alias}} = c / 2d = 6.15\text{ kHz}$), preventing sibilant grating lobes and peak hopping.
   - The resulting correlation curve is smooth, monotonic, and unimodal.
2. **Dual 25 ms Sub-Window Transient Selection**:
   - Each $50\text{ ms}$ block is split into two $25\text{ ms}$ sub-windows ($1200\text{ samples}$). Cross-correlation is run on the higher-energy sub-window to capture the direct acoustic wave before room reflections arrive.
3. **Coherence-Gated Binary Attribution + Temporal Hangover**:
   - **GREEN LED**: **OWNER** ($\tau \ge +42.0\ \mu\text{s}$ AND correlation confidence $\ge 0.25$ AND speech active).
   - **BLUE LED**: **OTHER / WORLD** ($\tau < +42.0\ \mu\text{s}$ AND correlation confidence $\ge 0.25$ AND speech active).
   - **OFF**: Silence or uncorrelated ambient room noise (uncorrelated noise never triggers Blue).
   - **3-Frame (150 ms) Hangover**: Bridges unvoiced stops between syllables, eliminating strobe-like flickering.
4. **Auto-Start at Boot & Power-Cut Recovery**:
   - Automatically begins recording on boot (`openRec()` in `setup()`).
   - Dual-flush in `safeCheckpoint()` every 10s (rewrites WAV header length and flushes CSV).
   - Reopens file every 60s for FAT directory table commit to flash. Loss on hard power cut is $\le 10\text{ s}$.

---

## 3. Wiring Scheme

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

  subgraph SD["MicroSD Module (SPI)"]
    SD_VCC["VCC"]
    SD_GND["GND"]
    SD_CS["CS"]
    SD_MOSI["MOSI"]
    SD_SCK["SCK"]
    SD_MISO["MISO"]
  end

  subgraph ESP["DOIT ESP32-S3 N8R2"]
    P3V3["3V3 Rail"]
    P5V["5V-OUT / VBUS"]
    PGND["GND Rail"]
    P16["GPIO16 (I2S SD)"]
    P17["GPIO17 (I2S WS)"]
    P18["GPIO18 (I2S SCK)"]
    P10["GPIO10 (SPI CS)"]
    P11["GPIO11 (SPI MOSI)"]
    P12["GPIO12 (SPI SCK)"]
    P13["GPIO13 (SPI MISO)"]
    P7["GPIO7 (Button)"]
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

  SD_VCC --- P5V
  SD_GND --- PGND
  SD_CS --- P10
  SD_MOSI --- P11
  SD_SCK --- P12
  SD_MISO --- P13
```

### Pin Allocation Table:

| Component | Pin Function | ESP32-S3 Pin | Notes |
|---|---|---|---|
| **Mic 1 (Front)** | VDD / GND | **3V3 / GND** | **3.3V ONLY! Never connect to 5V.** |
| | SD / WS / SCK | **GPIO16 / 17 / 18** | Shared I2S bus |
| | **L/R** | **GND** | Configures Mic 1 as **Left Channel** |
| **Mic 2 (Top)** | VDD / GND | **3V3 / GND** | Shared power rails |
| | SD / WS / SCK | **GPIO16 / 17 / 18** | Shared I2S bus |
| | **L/R** | **3V3** | Configures Mic 2 as **Right Channel** |
| **MicroSD SPI** | VCC / GND | **5V-OUT / GND** | Power from board 5V-OUT rail |
| | CS / MOSI / SCK / MISO | **GPIO10 / 11 / 12 / 13** | Proven FSPI bus pins |
| **Push Button** | Signal / GND | **GPIO7 / GND** | Internal pull-up active |
| **Onboard RGB** | Red / Green / Blue | **GPIO14 / 15 / 9** | Active LOW (DOIT board layout) |

---

## 4. Flashing Firmware (Arduino IDE)

1. Open `firmware/dual_mic_rec/dual_mic_rec.ino` in Arduino IDE.
2. Under **Tools**, set:
   * **Board**: `ESP32S3 Dev Module`
   * **USB CDC On Boot**: **Disabled** *(CRITICAL: CH343 UART0 bridge)*
   * **Flash Size**: `8MB`
   * **PSRAM**: `QSPI`
   * **Port**: `COM3`
3. Click **Upload**.
4. Open Serial Monitor at **115200 baud** to see initial boot diagnostics:
   ```text
   # brain2v2 dual_mic_rec — 48kHz TDoA owner-tagging recorder
   # baseline=27.9mm max_lag=81.3us (+-3.90 samples)
   # owner threshold: lag >= +25.0us, conf >= 0.30 (NO loudness)
   # ok: SD mounted
   # ambient_front=0.001234 ok
   # ambient_top=0.001198 ok
   # ok: BOTH mics alive
   # idle. press button = start recording (Green=Owner, Blue=Other)
   ```

---

## 5. Untethered Field Test Protocol

Since the pendant enclosure does not have a cutout for USB, testing is performed untethered using battery power and the SD card:

1. **Assemble**: Seat the electronics inside the pendant box and close the lid securely. Ensure the Top mic hole points directly up toward your neck/mouth and the Front mic hole points horizontally outward.
2. **Power Up & Wear**: Hang the pendant on your chest at normal wearing height ($\sim 15\text{ cm}$ below chin).
3. **Start Recording**: Press the button (GPIO7) once.
   - Recording starts. The LED emits an alive pulse and reacts to speech.
4. **Execute 4 Test Phases** (takes $\sim 90\text{ seconds}$):
   - **Phase 1: Silence (10s)**: Keep lips closed, sit or stand still.
   - **Phase 2: Owner Speech (25s)**: Look straight ahead, talk normally (count numbers, read sentences).
     - *Visual confirmation*: The LED should flash **GREEN** on your speech pulses.
   - **Phase 3: Front / External Speaker (25s)**: Have a partner or audio clip speak in front of you ($0.8\text{ to }1.5\text{ m}$ away).
     - *Visual confirmation*: The LED should flash **BLUE** on their speech pulses.
   - **Phase 4: Side-by-Side Companion (20s)**: Walk with a partner beside you while they talk.
     - *Visual confirmation*: The LED should flash **BLUE** (classified as Other).
5. **Stop Recording**: Press the button (GPIO7) once.
   - The LED will blink **RED 3 times** quickly, confirming the WAV header was committed and files closed safely.

---

## 6. How to Inspect & Score Your Recording

Remove the MicroSD card and plug it into your computer. Each recording session generates 3 files:
1. `REC_XXXX_<ms>.wav`: **48 kHz 16-bit Stereo PCM Audio**
   - **Left Channel**: Front Mic (captures external/world sound).
   - **Right Channel**: Top Mic (captures mouth proximity sound).
2. `REC_XXXX_<ms>.csv`: **20 Hz Telemetry Log**
   - Columns: `t_ms, rms_front, rms_top, diff_db, lag_us, corr_conf, elev_deg, owner`
3. `REC_XXXX_<ms>.json`: **Session Metadata**
   - Contains session duration, total frame counts, and final `owner_pct`.

### Step A: Audio Ear Verification
Open `REC_XXXX_<ms>.wav` in any audio player (e.g. VLC, Audacity) using **stereo headphones**:
* When **you (owner)** speak, sound is prominently clear on the **Right ear** (Top mic).
* When a **partner** speaks, sound is louder or equal in the **Left ear** (Front mic).
* You can immediately hear if the acoustic ports are sealed or obstructed.

### Step B: Automated Telemetry Scoring
Run the dual-mic scoring script on your CSV file:

```powershell
.venv\Scripts\python.exe tools\score_dual_mic.py E:\REC_0001_12345.csv
```
*(Replace `E:\` with your SD card drive letter or copy the file into `captures/` and run `python tools\score_dual_mic.py --latest`)*.

The script will display:
* Overall duration and speech activity percentage
* Owner tagged frames vs Other speech frames
* Measured TDoA arrival lag ($\tau$) for Owner vs Other
* Average elevation angle ($\phi$)
* Confirmation of matching stereo WAV file

---

## 7. What to Report Back

When reporting test results, share:
1. The **boot self-test lines** from Serial Monitor (to confirm both mics are healthy).
2. The **scoring output summary table** generated by `tools/score_dual_mic.py`.
3. Your **headphone listening observation** (did your voice sound clearly biased to the Top mic channel?).
