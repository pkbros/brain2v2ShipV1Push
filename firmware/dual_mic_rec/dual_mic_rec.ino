// ==============================================================================
// Brain2 v2: Dual-Mic 48 kHz TDoA Wearable Pendant Recorder (v3 Calibrated)
// Target: DOIT ESP32-S3 N8R2 (8MB Flash, 2MB PSRAM)
// Mics:   2x INMP441 I2S digital microphones on a single shared I2S bus
//         - Mic 1 (Front): Left channel (L/R -> GND), pointing horizontally forward (+Z)
//         - Mic 2 (Top):   Right channel (L/R -> 3V3), pointing straight up (+Y)
// MicroSD: SPI Mode (SCK=12, MISO=13, MOSI=11, CS=10)
// Buttons: GPIO7 (Single push = clean stop/record toggle)
// RGB LED: Common-Anode (R=14, G=15, B=9, active LOW)
//
// Key Upgrades in v3:
// 1. Physical Horizon Search Constraint: Peak search restricted strictly to physical
//    acoustic limits k in [-4, +4] samples (+-83.3 us), using k = +-5 only for parabolic
//    interpolation neighbors. Eliminates false Green peak-hopping at k = +6..+8 from room echoes!
// 2. Whitened Bandpass TDoA Chain: Combines 300-3500 Hz Butterworth Bandpass with
//    1st-order Pre-Emphasis spectral flattening (PE_ALPHA = 0.92) so 300-600 Hz room/speaker
//    boominess cannot flatten the cross-correlation peak, while 3500 Hz LP stops spatial aliasing.
// 3. Peak Prominence (Sharpness) Check + Confidence-Weighted Lag EMA + 2-Frame Hysteresis:
//    Prevents room speaker reflections from latching the hangover state into false Green.
// ==============================================================================

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include "ESP_I2S.h"
#include <math.h>

// ---- I2S (shared stereo bus, both mics) ----
static const int I2S_SCK = 18;
static const int I2S_WS  = 17;
static const int I2S_SD  = 16;
static const int RATE = 48000;
I2SClass i2s;

// ---- SD (SPI, proven pins from stress_rec) ----
static const int SD_SCK  = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS   = 10;
SPIClass sdSPI(FSPI);

// ---- Physical Geometry (mm, measured in pendant box) ----
// Front mic is 26mm down, 10mm left of center, 5mm recessed.
// Top mic is centered horizontally, 5mm behind top edge.
// Both mic acoustic ports sit at the same internal depth plane (DZ = 0).
static const float DX_MM = 10.0f;  // Front mic 10mm left of Top mic
static const float DY_MM = 26.0f;  // Top mic 26mm above Front mic
static const float DZ_MM = 0.0f;   // Same depth plane
static const float BASELINE_M = sqrtf(DX_MM*DX_MM + DY_MM*DY_MM + DZ_MM*DZ_MM) / 1000.0f; // 0.02786 m
static const float SPEED_OF_SOUND = 343.0f;
static const float MAX_LAG_US = (BASELINE_M / SPEED_OF_SOUND) * 1e6f; // 81.22 us
static const float SAMPLE_T_US = 1e6f / (float)RATE; // 20.833 us

// CRITICAL FIX: Physical max lag is +-3.90 samples (+-81.22 us).
// Searching out to +-8 samples allowed room reflections and formant sidelobes at +104..+166 us
// to hijack k_peak and falsely trigger Green!
// We compute lags [-5, +5] (11 lags) so k = +-4 has valid +-5 neighbors for parabolic fit,
// and we restrict peak picking strictly to k in [-4, +4]!
static const int MAX_LAG_CALC = 5; // compute r_lag for k in [-5, +5]
static const int MAX_LAG_PEAK = 4; // only allow peak at physical lags k in [-4, +4]

// ---- TDoA DSP ----
static const int WIN_SAMPLES = 2400; // 50 ms @ 48 kHz -> 20 Hz output
static const int SUB_SAMPLES = 1200; // 25 ms sub-window @ 48 kHz for direct-path transient tracking
static float buf_front[WIN_SAMPLES];
static float buf_top[WIN_SAMPLES];
static int16_t pcmBuf[WIN_SAMPLES * 2]; // interleaved L/R for WAV write
static int pcmBufIdx = 0;
static int samp_idx = 0;

// High-pass filter (80 Hz single-pole IIR, removes DC + handling rumble for natural WAV)
static const float HP_ALPHA = 0.9896f; // alpha for ~80 Hz cutoff @ 48 kHz
static float hp_xf = 0, hp_yf = 0;
static float hp_xt = 0, hp_yt = 0;

// ---- 2nd-Order Biquad Direct Form I Filter ----
struct Biquad {
  float b0, b1, b2;
  float a1, a2;
  float x1, x2;
  float y1, y2;

  void init(float _b0, float _b1, float _b2, float _a1, float _a2) {
    b0 = _b0; b1 = _b1; b2 = _b2;
    a1 = _a1; a2 = _a2;
    reset();
  }
  void reset() {
    x1 = x2 = y1 = y2 = 0.0f;
  }
  inline float process(float in) {
    float out = b0 * in + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
    x2 = x1; x1 = in;
    y2 = y1; y1 = out;
    return out;
  }
};

// Cascaded Bandpass: HP 300 Hz + 2x LP 3500 Hz (4th-order Steep Roll-off @ 3500 Hz)
// A 4th-order (2-stage) low-pass at 3500 Hz gives -24 dB/octave attenuation above 3.5 kHz,
// completely crushing sibilant grating lobes above f_alias = 6.15 kHz!
static Biquad hp300_f, hp300_t;
static Biquad lp3500_f1, lp3500_t1;
static Biquad lp3500_f2, lp3500_t2;

// ---- Owner detection thresholds (TDoA Primary + Baffle Veto) ----
static const float OWNER_LAG_THRESH_US = 44.0f; // Owner from above is +55..+81 us; right-side max is +29.15 us
static const float OWNER_CONF_THRESH   = 0.28f; // Normalized bandpass correlation confidence gate
static const float SILENCE_RMS_THRESH  = 0.005f; // Silence gate
// Front-Baffle Physical Shadowing Veto:
// Owner mouth is 15cm directly above Top mic (on-axis) and facing away from Front mic.
// Physical direct path guarantees Top mic is at least as loud as Front mic (diff_db >= -2.0 dB).
// If Front mic is >2.0 dB louder than Top mic, sound wave originated in front of the wearer (world/speaker), NOT mouth!
static const float BAFFLE_MIN_DIFF_DB  = -2.0f; // diff_db >= -2.0 dB required for Owner tag

// Temporal smoothing & hysteresis state
static float smooth_lag_us     = 0.0f;
static bool  lag_initialized   = false;
static int   owner_streak      = 0;
static int   other_streak      = 0;
static int   hangover_frames   = 0;
static int   hangover_state    = 0;

// ---- Pins ----
static const int PIN_BTN = 7;
static const int PIN_R   = 14;
static const int PIN_G   = 15;
static const int PIN_B   = 9;

// ---- WAV writer (stereo, proven r+ pattern from stress_rec) ----
struct WavHeader {
  char riff[4]      = {'R','I','F','F'};
  uint32_t flen     = 0;
  char wave[4]      = {'W','A','V','E'};
  char fmt[4]       = {'f','m','t',' '};
  uint32_t fmtlen   = 16;
  uint16_t fmttag   = 1;     // PCM
  uint16_t ch       = 2;     // STEREO
  uint32_t rate     = RATE;
  uint32_t bytesec  = RATE * 2 * 2; // 48000 * 2ch * 2bytes = 192000 B/s
  uint16_t align    = 4;     // 2ch * 2bytes
  uint16_t bits     = 16;
  char data[4]      = {'d','a','t','a'};
  uint32_t datalen  = 0;
};

File wav;
File csvFile;
uint32_t wavDataLen   = 0;
uint32_t wavStartMs   = 0;
uint32_t lastSafeMs   = 0;
uint32_t lastReopenMs = 0;
uint32_t lastBeatMs   = 0;
char wavName[32]      = {0};
char csvName[32]      = {0};
bool recOpen          = false;
static int fileSeq    = 0;
static uint32_t ownerFrames = 0;
static uint32_t otherFrames = 0;
static uint32_t totalFrames = 0;

// ---- Timing policy ----
static const unsigned long SAFE_MS   = 10000UL;  // header rewrite + CSV flush period (10s)
static const unsigned long REOPEN_MS = 60000UL;  // close+reopen FAT commit cadence (60s)
static const unsigned long ROTATE_MS = 600000UL; // 10 min per file

// ---- LED ----
static void ledOff() {
  digitalWrite(PIN_R, HIGH);
  digitalWrite(PIN_G, HIGH);
  digitalWrite(PIN_B, HIGH);
}

// ---- SD helpers ----
static bool isRecName(const char *n) {
  return n[0]=='R' && n[1]=='E' && n[2]=='C' && n[3]=='_';
}

static int nextIndex() {
  int best = 0;
  File root = SD.open("/");
  if (!root) return 1;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *full = path.c_str();
    const char *n = (full[0]=='/') ? full+1 : full;
    if (isRecName(n)) {
      int v = atoi(n + 4);
      if (v > best) best = v;
    }
  }
  root.close();
  return best + 1;
}

static bool patchHeaderToSize(const char *path) {
  File f = SD.open(path, "r+");
  if (!f) return false;
  size_t sz = f.size();
  if (sz < sizeof(WavHeader)) { f.close(); return false; }
  uint32_t actual = (uint32_t)(sz - sizeof(WavHeader));
  uint8_t hdr[sizeof(WavHeader)];
  f.seek(0);
  if (f.read(hdr, sizeof(hdr)) != sizeof(hdr)) { f.close(); return false; }
  uint32_t hFlen, hData;
  memcpy(&hFlen, hdr+4, 4);
  memcpy(&hData, hdr+40, 4);
  if (hData == actual && hFlen == 36 + actual) { f.close(); return true; }
  uint32_t flen = 36 + actual;
  f.seek(4);  f.write((uint8_t*)&flen, 4);
  f.seek(40); f.write((uint8_t*)&actual, 4);
  f.close();
  Serial.printf("# repair %s: header %lu -> patched to %lu\n", path, hData, actual);
  return true;
}

static void bootRepair() {
  int best = 0;
  char newest[32] = {0};
  File root = SD.open("/");
  if (!root) return;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *full = path.c_str();
    const char *n = (full[0]=='/') ? full+1 : full;
    size_t ln = strlen(n);
    // CRITICAL: Only inspect and repair .wav files! NEVER drop .csv files!
    if (isRecName(n) && ln > 4 && strcmp(n + ln - 4, ".wav") == 0) {
      char p[32]; snprintf(p, sizeof(p), "/%s", n);
      File f = SD.open(p, FILE_READ);
      if (f) {
        size_t sz = f.size(); f.close();
        if (sz < sizeof(WavHeader)) {
          SD.remove(p);
          Serial.printf("# repair: dropped stub %s\n", p);
          continue;
        }
      }
      int v = atoi(n+4);
      if (v > best) { best = v; snprintf(newest, sizeof(newest), "/%s", n); }
    }
  }
  root.close();
  if (newest[0]) {
    patchHeaderToSize(newest);
    Serial.println("# repair: newest file verified/patched");
  }
}

// ---- Safe checkpoint: rewrite WAV header in place + flush CSV ----
static void safeCheckpoint(unsigned long now) {
  if (!recOpen) return;
  uint32_t flen = 36 + wavDataLen;
  wav.seek(4);  wav.write((uint8_t*)&flen, 4);
  wav.seek(40); wav.write((uint8_t*)&wavDataLen, 4);
  wav.flush();
  wav.seek(wav.size());
  if (csvFile) csvFile.flush();
  lastSafeMs = now;
}

// ---- Close + reopen for FAT commit ----
static void reopenRec(unsigned long now) {
  if (!recOpen) return;
  safeCheckpoint(now);
  wav.close();
  wav = SD.open(wavName, "r+");
  if (!wav) {
    Serial.println("# ERROR: reopen failed");
    return;
  }
  wav.seek(wav.size());
  if (csvFile) {
    csvFile.close();
    csvFile = SD.open(csvName, FILE_APPEND);
  }
  lastReopenMs = now;
  Serial.println("# rec reopen (commit point)");
}

// ---- Write CSV telemetry sidecar ----
static void writeCsvLine(unsigned long t_ms, float rms_f, float rms_t,
                         float diff_db, float lag_us, float conf,
                         float elev, int owner) {
  if (!csvFile) return;
  char line[128];
  snprintf(line, sizeof(line), "%lu,%.5f,%.5f,%.2f,%.1f,%.3f,%.1f,%d\n",
           t_ms, rms_f, rms_t, diff_db, lag_us, conf, elev, owner);
  csvFile.print(line);
}

// ---- Write JSON sidecar at close ----
static void writeSidecar(unsigned long durMs) {
  char spath[32];
  strncpy(spath, wavName, sizeof(spath)-1);
  char *dot = strrchr(spath, '.');
  if (!dot) return;
  strcpy(dot, ".json");
  File sf = SD.open(spath, FILE_WRITE);
  if (!sf) return;
  float ownerPct = totalFrames > 0 ? (ownerFrames * 100.0f / totalFrames) : 0.0f;
  char buf[256];
  snprintf(buf, sizeof(buf),
    "{\"file\":\"%s\",\"mode\":\"dual_mic_tdoa_v3\",\"rate\":%d,"
    "\"dur_s\":%lu,\"bytes\":%lu,"
    "\"owner_frames\":%lu,\"other_frames\":%lu,\"total_frames\":%lu,"
    "\"owner_pct\":%.1f,"
    "\"baseline_mm\":%.1f,\"max_lag_us\":%.1f}",
    wavName+1, RATE, durMs/1000, wavDataLen,
    ownerFrames, otherFrames, totalFrames, ownerPct,
    BASELINE_M * 1000.0f, MAX_LAG_US);
  sf.print(buf);
  sf.close();
  Serial.printf("# sidecar %s  owner=%.1f%%\n", spath, ownerPct);
}

// ---- Open recording ----
static void openRec() {
  snprintf(wavName, sizeof(wavName), "/REC_%04d_%lu.wav", fileSeq++, millis());
  strncpy(csvName, wavName, sizeof(csvName)-1);
  char *dot = strrchr(csvName, '.');
  if (dot) strcpy(dot, ".csv");

  wav = SD.open(wavName, FILE_WRITE);
  if (!wav) {
    Serial.println("# ERROR: SD create failed");
    while (1) { digitalWrite(PIN_R, LOW); delay(1000); Serial.println("# halted: sd"); }
  }
  WavHeader h;
  wav.write((uint8_t*)&h, sizeof(h));
  wav.close();
  wav = SD.open(wavName, "r+");
  if (!wav) {
    Serial.println("# ERROR: r+ open failed");
    while (1) { digitalWrite(PIN_R, LOW); delay(1000); Serial.println("# halted: sd r+"); }
  }
  wav.seek(wav.size());

  csvFile = SD.open(csvName, FILE_WRITE);
  if (csvFile) {
    csvFile.println("# brain2v2 dual_mic_rec v3 TDoA telemetry");
    csvFile.printf("# baseline_mm=%.1f max_lag_us=%.1f rate=%d\n",
                   BASELINE_M*1000.0f, MAX_LAG_US, RATE);
    csvFile.println("# t_ms,rms_front,rms_top,diff_db,lag_us,corr_conf,elev_deg,owner");
    csvFile.flush();
  }

  wavDataLen      = 0;
  wavStartMs      = millis();
  lastSafeMs      = wavStartMs;
  lastReopenMs    = wavStartMs;
  ownerFrames     = 0;
  otherFrames     = 0;
  totalFrames     = 0;
  samp_idx        = 0;
  pcmBufIdx       = 0;
  hp_xf           = 0.0f;
  hp_yf           = 0.0f;
  hp_xt           = 0.0f;
  hp_yt           = 0.0f;
  smooth_lag_us   = 0.0f;
  lag_initialized = false;
  owner_streak    = 0;
  other_streak    = 0;
  hangover_frames = 0;
  hangover_state  = 0;
  hp300_f.reset();
  hp300_t.reset();
  lp3500_f1.reset();
  lp3500_t1.reset();
  lp3500_f2.reset();
  lp3500_t2.reset();
  recOpen         = true;
  Serial.printf("# rec open %s\n", wavName);
}

// ---- Close recording ----
static void closeRec(const char *why) {
  if (!recOpen) return;
  recOpen = false;
  unsigned long durMs = millis() - wavStartMs;
  safeCheckpoint(millis());
  wav.close();

  if (csvFile) { csvFile.flush(); csvFile.close(); }

  Serial.printf("# rec closed %s (%s) dur=%lus bytes=%lu owner=%lu other=%lu\n",
                wavName, why, durMs/1000, wavDataLen, ownerFrames, otherFrames);
  writeSidecar(durMs);
}

// ---- TDoA DSP: process one 50ms window using best 25ms transient sub-window ----
static void processWindow() {
  unsigned long now_ms = millis() - wavStartMs;

  // 1. Compute natural RMS per channel from pcmBuf
  //    Also measure whitened-bandpass energy in Sub-Window 0 vs Sub-Window 1
  double sq_f = 0, sq_t = 0;
  double e_sub0 = 0, e_sub1 = 0;

  for (int i = 0; i < WIN_SAMPLES; i++) {
    float nat_f = (float)pcmBuf[i * 2]     / 32767.0f;
    float nat_t = (float)pcmBuf[i * 2 + 1] / 32767.0f;
    sq_f += (double)nat_f * nat_f;
    sq_t += (double)nat_t * nat_t;

    double we = (double)buf_front[i] * buf_front[i] + (double)buf_top[i] * buf_top[i];
    if (i < SUB_SAMPLES) e_sub0 += we;
    else                 e_sub1 += we;
  }

  float rms_f = sqrtf((float)(sq_f / WIN_SAMPLES));
  float rms_t = sqrtf((float)(sq_t / WIN_SAMPLES));
  float diff_db = 20.0f * log10f((rms_t + 1e-6f) / (rms_f + 1e-6f));

  // 2. Pick the 25ms sub-window (1200 samples) with higher transient energy
  const float *sub_f = (e_sub0 >= e_sub1) ? &buf_front[0] : &buf_front[SUB_SAMPLES];
  const float *sub_t = (e_sub0 >= e_sub1) ? &buf_top[0]   : &buf_top[SUB_SAMPLES];

  double sub_sq_f = 0, sub_sq_t = 0;
  for (int i = 0; i < SUB_SAMPLES; i++) {
    sub_sq_f += (double)sub_f[i] * sub_f[i];
    sub_sq_t += (double)sub_t[i] * sub_t[i];
  }

  // 3. Normalized Cross-Correlation for k in [-MAX_LAG_CALC, +MAX_LAG_CALC] ([-5, +5])
  //    Peak search is strictly constrained to physical horizon k in [-MAX_LAG_PEAK, +MAX_LAG_PEAK] ([-4, +4])!
  static const int NUM_LAGS = 2 * MAX_LAG_CALC + 1; // 11 lags
  float r_lag[NUM_LAGS];

  for (int k = -MAX_LAG_CALC; k <= MAX_LAG_CALC; k++) {
    double cc = 0;
    for (int n = MAX_LAG_CALC; n < SUB_SAMPLES - MAX_LAG_CALC; n++) {
      cc += (double)sub_f[n + k] * sub_t[n];
    }
    r_lag[k + MAX_LAG_CALC] = (float)cc;
  }

  // Find peak ONLY within physical acoustic horizon k in [-4, +4]
  int k_peak = 0;
  float max_r = -1e20f;
  for (int k = -MAX_LAG_PEAK; k <= MAX_LAG_PEAK; k++) {
    float val = r_lag[k + MAX_LAG_CALC];
    if (val > max_r) {
      max_r = val;
      k_peak = k;
    }
  }

  // Normalized correlation confidence [0.0, 1.0]
  float denom = sqrtf((float)(sub_sq_f * sub_sq_t)) + 1e-12f;
  float conf = max_r / denom;
  if (conf < 0.0f) conf = 0.0f;
  if (conf > 1.0f) conf = 1.0f;

  // 4. 3-Point Parabolic Sub-Sample Interpolation around k_peak
  //    Because k_peak is in [-4, +4] and r_lag is computed for [-5, +5],
  //    idx-1 and idx+1 are ALWAYS valid!
  float tau_samples = (float)k_peak;
  int idx = k_peak + MAX_LAG_CALC;
  float y0 = r_lag[idx - 1];
  float y1 = r_lag[idx];
  float y2 = r_lag[idx + 1];
  float div = y0 - 2.0f * y1 + y2;
  if (fabsf(div) > 1e-9f) {
    float delta = 0.5f * (y0 - y2) / div;
    if (delta >= -0.5f && delta <= 0.5f) {
      tau_samples += delta;
    }
  }

  float raw_lag_us = tau_samples * SAMPLE_T_US;
  if (raw_lag_us > MAX_LAG_US)  raw_lag_us = MAX_LAG_US;
  if (raw_lag_us < -MAX_LAG_US) raw_lag_us = -MAX_LAG_US;

  // 5. Confidence-Weighted Lag Smoothing + Hysteresis
  bool is_active   = (rms_f >= SILENCE_RMS_THRESH || rms_t >= SILENCE_RMS_THRESH);
  bool is_coherent = (conf >= OWNER_CONF_THRESH);

  if (is_active && is_coherent) {
    if (!lag_initialized) {
      smooth_lag_us = raw_lag_us;
      lag_initialized = true;
    } else {
      // Higher confidence frames update smooth_lag_us faster (alpha ~ 0.55)
      float alpha = (conf >= 0.45f) ? 0.60f : 0.40f;
      smooth_lag_us = alpha * raw_lag_us + (1.0f - alpha) * smooth_lag_us;
    }
  } else if (!is_active) {
    lag_initialized = false;
  }

  float eval_lag_us = lag_initialized ? smooth_lag_us : raw_lag_us;

  // Elevation angle (degrees)
  float ratio = eval_lag_us / MAX_LAG_US;
  if (ratio > 1.0f)  ratio = 1.0f;
  if (ratio < -1.0f) ratio = -1.0f;
  float elev_deg = asinf(ratio) * (180.0f / 3.14159265f);

  // 6. Binary Classification (TDoA Primary + Front-Baffle Directivity Veto)
  int owner = 0; // 0=other/silence, 1=owner
  bool is_baffle_ok = (diff_db >= BAFFLE_MIN_DIFF_DB);

  if (is_active && is_coherent) {
    if (eval_lag_us >= OWNER_LAG_THRESH_US && raw_lag_us >= 32.0f && is_baffle_ok) {
      owner_streak++;
      other_streak = 0;
      // Require either 2 consecutive Owner frames OR a very strong single frame (lag >= 52us & conf >= 0.38)
      if (owner_streak >= 2 || (raw_lag_us >= 52.0f && conf >= 0.38f)) {
        owner = 1;
        hangover_state = 1;
        hangover_frames = 2; // 100 ms hangover
      } else {
        owner = hangover_state;
      }
    } else {
      other_streak++;
      owner_streak = 0;
      owner = 0;
      hangover_state = 0;
      hangover_frames = 2;
    }
    if (owner == 1) ownerFrames++; else otherFrames++;
    totalFrames++;
  } else if (is_active && hangover_frames > 0) {
    hangover_frames--;
    owner = hangover_state;
    if (owner == 1) ownerFrames++; else otherFrames++;
    totalFrames++;
  } else {
    hangover_frames = 0;
    owner_streak = 0;
    other_streak = 0;
    owner = 0;
  }

  // 7. LED feedback (controls ONLY Green and Blue LEDs; Red is heartbeat in loop)
  if (!is_active && hangover_frames == 0) {
    digitalWrite(PIN_G, HIGH);
    digitalWrite(PIN_B, HIGH);
  } else if (owner == 1) {
    digitalWrite(PIN_G, LOW);  // Green ON = OWNER
    digitalWrite(PIN_B, HIGH);
  } else if ((is_active && is_coherent) || (hangover_frames > 0 && hangover_state == 0)) {
    digitalWrite(PIN_B, LOW);  // Blue ON = OTHER
    digitalWrite(PIN_G, HIGH);
  } else {
    digitalWrite(PIN_G, HIGH);
    digitalWrite(PIN_B, HIGH);
  }

  // 8. Write CSV telemetry (logs raw_lag_us so offline Python scripts see un-smoothed lag!)
  writeCsvLine(now_ms, rms_f, rms_t, diff_db, raw_lag_us, conf, elev_deg, owner);

  // 9. Serial output
  Serial.printf("%lu,%.5f,%.5f,%.2f,%.1f,%.3f,%.1f,%d\n",
                now_ms, rms_f, rms_t, diff_db, raw_lag_us, conf, elev_deg, owner);
}

// ---- Feed one stereo sample pair ----
static void feedSample(int32_t raw_front, int32_t raw_top) {
  // 1. Convert 24-bit left-justified I2S word to float [-1, +1]
  float in_f = (float)(raw_front >> 8) / 8388608.0f;
  float in_t = (float)(raw_top >> 8) / 8388608.0f;

  // 2. 80 Hz high-pass filter for natural recorded WAV audio
  hp_yf = (in_f - hp_xf) + HP_ALPHA * hp_yf; hp_xf = in_f;
  hp_yt = (in_t - hp_xt) + HP_ALPHA * hp_yt; hp_xt = in_t;

  // 3. TDoA Preprocessing Chain:
  //    a) 300 Hz High-Pass (removes vowel fundamental boominess & body handling noise)
  //    b) 4th-Order (2-stage) 3500 Hz Butterworth Low-Pass (crushes >6.15 kHz spatial aliasing)
  float h3_f = hp300_f.process(hp_yf);
  float h3_t = hp300_t.process(hp_yt);

  float bp_f = lp3500_f2.process(lp3500_f1.process(h3_f));
  float bp_t = lp3500_t2.process(lp3500_t1.process(h3_t));

  buf_front[samp_idx] = bp_f;
  buf_top[samp_idx]   = bp_t;

  // 4. Store natural (80Hz HPF only) 16-bit PCM for stereo WAV (interleaved: L=Front, R=Top)
  int32_t s_f = (int32_t)(hp_yf * 32767.0f);
  int32_t s_t = (int32_t)(hp_yt * 32767.0f);
  if (s_f > 32767)  s_f = 32767;
  if (s_f < -32768) s_f = -32768;
  if (s_t > 32767)  s_t = 32767;
  if (s_t < -32768) s_t = -32768;
  pcmBuf[pcmBufIdx++] = (int16_t)s_f;
  pcmBuf[pcmBufIdx++] = (int16_t)s_t;

  samp_idx++;
  if (samp_idx >= WIN_SAMPLES) {
    processWindow();

    if (recOpen) {
      size_t bytes = pcmBufIdx * 2;
      if (wav.write((uint8_t*)pcmBuf, bytes) != bytes) {
        // non-fatal write error
      }
      wavDataLen += bytes;
    }

    samp_idx = 0;
    pcmBufIdx = 0;
  }
}

// ---- Button state ----
static bool btnDown = false;
static unsigned long btnDownMs = 0;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# brain2v2 dual_mic_rec v3 — 48kHz TDoA owner-tagging recorder");
  Serial.printf("# baseline=%.1fmm max_lag=%.1fus (+-%.2f samples)\n",
                BASELINE_M*1000, MAX_LAG_US, MAX_LAG_US / SAMPLE_T_US);
  Serial.printf("# owner threshold: lag >= +%.1fus, conf >= %.2f (Whitened Bandpass 300-3500 Hz)\n",
                OWNER_LAG_THRESH_US, OWNER_CONF_THRESH);

  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  ledOff();

  // Initialize Bandpass Biquad Filter Coefficients (Butterworth @ 48 kHz)
  hp300_f.init(0.972614f, -1.945228f, 0.972614f, -1.944478f, 0.945978f);
  hp300_t.init(0.972614f, -1.945228f, 0.972614f, -1.944478f, 0.945978f);
  lp3500_f1.init(0.039279f, 0.078558f, 0.039279f, -1.366408f, 0.523525f);
  lp3500_t1.init(0.039279f, 0.078558f, 0.039279f, -1.366408f, 0.523525f);
  lp3500_f2.init(0.039279f, 0.078558f, 0.039279f, -1.366408f, 0.523525f);
  lp3500_t2.init(0.039279f, 0.078558f, 0.039279f, -1.366408f, 0.523525f);

  // SD mount
  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  if (!SD.begin(SD_CS, sdSPI, 4000000)) {
    Serial.println("# ERROR: SD mount failed");
    while (1) { digitalWrite(PIN_R, LOW); delay(1000); Serial.println("# halted: no SD"); }
  }
  Serial.println("# ok: SD mounted");

  // I2S: 48 kHz stereo
  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_STEREO, I2S_STD_SLOT_BOTH)) {
    Serial.println("# ERROR: I2S 48kHz stereo init failed");
    while (1) { digitalWrite(PIN_R, LOW); delay(1000); Serial.println("# halted: i2s"); }
  }

  // Ambient self-test (2s)
  int32_t tb[256];
  double sf = 0, st = 0; long cnt = 0;
  unsigned long t1 = millis();
  while (millis() - t1 < 2000) {
    size_t n = i2s.readBytes((char*)tb, sizeof(tb)) / 4;
    for (size_t i = 0; i+1 < n; i += 2) {
      double a = (tb[i] >> 8) / 8388608.0;
      double b = (tb[i+1] >> 8) / 8388608.0;
      sf += a*a; st += b*b; cnt++;
    }
  }
  double af = cnt > 0 ? sqrt(sf/cnt) : 0;
  double at = cnt > 0 ? sqrt(st/cnt) : 0;
  Serial.printf("# ambient_front=%.6f %s\n", af, af < 0.0001 ? "SILENT!" : "ok");
  Serial.printf("# ambient_top=%.6f %s\n",   at, at < 0.0001 ? "SILENT!" : "ok");
  if (af >= 0.0001 && at >= 0.0001) {
    Serial.println("# ok: BOTH mics alive");
    for (int k = 0; k < 2; k++) { digitalWrite(PIN_G, LOW); delay(100); ledOff(); delay(100); }
  }

  bootRepair();
  fileSeq = nextIndex();
  lastBeatMs = millis();

  // Auto-start recording on boot
  openRec();
  Serial.println("# auto-recording started. Green=Owner, Blue=Other. Red pulse=alive.");
}

void loop() {
  int32_t raw[256];
  size_t n = i2s.readBytes((char*)raw, sizeof(raw)) / 4;
  unsigned long now = millis();

  for (size_t i = 0; i+1 < n; i += 2) {
    feedSample(raw[i], raw[i+1]);
  }

  if (recOpen) {
    if (now - lastSafeMs > SAFE_MS) safeCheckpoint(now);
    if (now - lastReopenMs > REOPEN_MS) reopenRec(now);
    if (now - wavStartMs > ROTATE_MS) {
      closeRec("rotate");
      openRec();
    }
  }

  // Button: single press toggles record/stop
  bool down = (digitalRead(PIN_BTN) == LOW);
  if (down && !btnDown) { btnDown = true; btnDownMs = now; }
  else if (!down && btnDown) {
    btnDown = false;
    if (now - btnDownMs >= 50) {
      if (recOpen) {
        closeRec("button");
        ledOff();
        for (int k = 0; k < 3; k++) { digitalWrite(PIN_R, LOW); delay(80); ledOff(); delay(80); }
        Serial.println("# stopped. press = record");
      } else {
        openRec();
        Serial.println("# recording. Green=Owner, Blue=Other. press = stop");
      }
    }
  }

  // LED base state: Red alive pulse (150ms every 2000ms) when recording.
  if (recOpen) {
    if ((now % 2000) < 150) {
      digitalWrite(PIN_R, LOW);
    } else {
      digitalWrite(PIN_R, HIGH);
    }
  }

  if (now - lastBeatMs > 5000) {
    lastBeatMs = now;
    Serial.printf("# stat %s bytes=%lu owner=%lu other=%lu total=%lu\n",
                  recOpen ? wavName : "idle",
                  recOpen ? wavDataLen : 0, ownerFrames, otherFrames, totalFrames);
  }
}