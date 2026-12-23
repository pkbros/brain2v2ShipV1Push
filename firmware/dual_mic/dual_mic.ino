// Brain2 v2 — 48 kHz TDoA Spatial Sensing Firmware (DOIT ESP32-S3 N8R2 + 2x INMP441)
//
// Dual I2S Microphones on a single stereo I2S bus:
//   - Mic 1 (Front / World): L/R -> GND (Left channel, +Z axis)
//   - Mic 2 (Top / Owner):   L/R -> 3V3 (Right channel, +Y axis)
//
// Physical Geometry:
//   - Baseline distance d = 2.3 cm (0.023 m)
//   - Max acoustic travel time = 0.023 m / 343 m/s = 67.06 us
//   - Sample rate = 48,000 Hz (1 sample = 20.833 us)
//   - Max physical lag = +/- 3.22 samples (+/- 67.06 us)
//
// Real-time DSP (20 Hz output / 50 ms windows = 2400 samples):
//   1. 80 Hz single-pole IIR high-pass filter (removes DC & handling rumble)
//   2. RMS per channel + differential dB
//   3. Sub-sample Normalized Cross-Correlation with 3-point Parabolic Interpolation
//   4. TDoA Elevation Angle (phi) & Azimuth Proxy (theta)
//   5. 4-state Source Classifier (0=Silence/Noise, 1=Owner, 2=Front Partner, 3=Side Walker)
//
// Serial Output (115200 baud, 20 Hz CSV):
//   t_ms,rms_front,rms_top,diff_db,lag_us,corr_conf,elev_deg,azim_deg,source_class
//
// Board settings: ESP32S3 Dev Module, USB CDC On Boot "Disabled", Flash 8MB, PSRAM QSPI.

#include <Arduino.h>
#include "ESP_I2S.h"
#include <math.h>

// ---- Shared I2S bus pins ----
static const int I2S_SCK = 18;
static const int I2S_WS  = 17;
static const int I2S_SD  = 16;

static const int SAMPLE_RATE = 48000;
static const int WINDOW_SAMPLES = 2400; // 50 ms window at 48 kHz
static const float SAMPLE_PERIOD_US = 1000000.0f / 48000.0f; // 20.8333 us

// Physical constants
static const float BASELINE_DIST_M = 0.0279f;   // 2.79 cm (measured inside box)
static const float SPEED_OF_SOUND_MPS = 343.0f; // 343 m/s
static const float MAX_LAG_US = (BASELINE_DIST_M / SPEED_OF_SOUND_MPS) * 1000000.0f; // 81.34 us
static const int MAX_SEARCH_LAG = 8; // Search +/- 8 samples

// ---- RGB LED (common-anode on DOIT ESP32-S3: LOW = ON, HIGH = OFF) ----
static const int PIN_R = 14;
static const int PIN_G = 15;
static const int PIN_B = 9;

I2SClass i2s;

// Frame buffers for DSP (allocated statically in internal RAM)
static float buf_front[WINDOW_SAMPLES];
static float buf_top[WINDOW_SAMPLES];
static int sample_idx = 0;

// High-pass filter state (80 Hz cutoff at 48 kHz: alpha ~ 0.990)
static const float HP_ALPHA = 0.9896f;
static float hp_x_front = 0.0f, hp_y_front = 0.0f;
static float hp_x_top   = 0.0f, hp_y_top   = 0.0f;

static void setLed(bool r, bool g, bool b) {
  digitalWrite(PIN_R, r ? LOW : HIGH);
  digitalWrite(PIN_G, g ? LOW : HIGH);
  digitalWrite(PIN_B, b ? LOW : HIGH);
}

static void processWindow() {
  unsigned long now_ms = millis();

  // 1. Compute RMS energy and energy sums
  double sum_sq_f = 0.0;
  double sum_sq_t = 0.0;
  for (int i = 0; i < WINDOW_SAMPLES; i++) {
    sum_sq_f += (double)buf_front[i] * buf_front[i];
    sum_sq_t += (double)buf_top[i] * buf_top[i];
  }

  float rms_front = sqrtf((float)(sum_sq_f / WINDOW_SAMPLES));
  float rms_top   = sqrtf((float)(sum_sq_t / WINDOW_SAMPLES));
  float diff_db   = 20.0f * log10f((rms_top + 1e-6f) / (rms_front + 1e-6f));

  // 2. Normalized Cross-Correlation for lags k in [-8, +8]
  // k > 0 means Top mic hit first (x_front[n + k] aligns with x_top[n])
  static const int NUM_LAGS = 2 * MAX_SEARCH_LAG + 1;
  float r_lag[NUM_LAGS];
  int k_peak = 0;
  float max_r = -1e20f;

  for (int k = -MAX_SEARCH_LAG; k <= MAX_SEARCH_LAG; k++) {
    double sum_cross = 0.0;
    // Correlate over safe overlap range
    for (int n = MAX_SEARCH_LAG; n < WINDOW_SAMPLES - MAX_SEARCH_LAG; n++) {
      sum_cross += (double)buf_front[n + k] * buf_top[n];
    }
    float r_val = (float)sum_cross;
    r_lag[k + MAX_SEARCH_LAG] = r_val;
    if (r_val > max_r) {
      max_r = r_val;
      k_peak = k;
    }
  }

  // Correlation confidence (normalized 0.00 to 1.00)
  float denom = sqrtf((float)(sum_sq_f * sum_sq_t)) + 1e-12f;
  float corr_conf = max_r / denom;
  if (corr_conf < 0.0f) corr_conf = 0.0f;
  if (corr_conf > 1.0f) corr_conf = 1.0f;

  // 3. Sub-Sample Parabolic Interpolation around k_peak
  float tau_samples = (float)k_peak;
  int idx = k_peak + MAX_SEARCH_LAG;
  if (idx > 0 && idx < (NUM_LAGS - 1)) {
    float y0 = r_lag[idx - 1];
    float y1 = r_lag[idx];
    float y2 = r_lag[idx + 1];
    float divisor = y0 - 2.0f * y1 + y2;
    if (fabsf(divisor) > 1e-9f) {
      float delta = 0.5f * (y0 - y2) / divisor;
      if (delta >= -0.5f && delta <= 0.5f) {
        tau_samples += delta;
      }
    }
  }

  // Convert to time delay in microseconds
  float lag_us = tau_samples * SAMPLE_PERIOD_US;
  if (lag_us > MAX_LAG_US)  lag_us = MAX_LAG_US;
  if (lag_us < -MAX_LAG_US) lag_us = -MAX_LAG_US;

  // 4. Estimate 3D Elevation Angle phi (-90 to +90 deg)
  float ratio = lag_us / MAX_LAG_US;
  if (ratio > 1.0f)  ratio = 1.0f;
  if (ratio < -1.0f) ratio = -1.0f;
  float elev_deg = asinf(ratio) * (180.0f / 3.14159265f);

  // 5. Source Classification & Azimuth Proxy theta
  int source_class = 0; // 0=Silence/Noise, 1=Owner, 2=Partner Front, 3=Partner Side
  float azim_deg = 0.0f;

  bool is_active = (rms_front >= 0.0035f || rms_top >= 0.0035f) && (corr_conf >= 0.30f);

  if (!is_active) {
    source_class = 0;
    azim_deg = 0.0f;
    setLed(false, false, false);
  } else {
    // Check OWNER first: Top mic hit first (high elevation) AND top is louder (mouth proximity)
    if (elev_deg >= 32.0f && diff_db >= 2.0f) {
      source_class = 1; // OWNER
      azim_deg = 0.0f;
      setLed(false, true, false); // GREEN ON
    }
    // Check PARTNER_FRONT: sound arrives from front/below, Front mic louder
    else if (elev_deg <= 25.0f && diff_db <= -1.2f) {
      source_class = 2; // PARTNER_FRONT
      azim_deg = 0.0f;
      setLed(false, false, true); // BLUE ON
    }
    // Check PARTNER_SIDE: near horizontal plane, near-zero lag, balanced loudness
    else if (fabsf(elev_deg) <= 25.0f && fabsf(diff_db) <= 1.8f && fabsf(lag_us) <= 25.0f) {
      source_class = 3; // PARTNER_SIDE
      azim_deg = 70.0f; // Side proxy
      setLed(true, true, false); // AMBER / YELLOW ON (Red + Green)
    }
    else {
      // Ambiguous / Diffuse speech or transition
      source_class = 0;
      azim_deg = 0.0f;
      setLed(false, false, false);
    }
  }

  // 6. CSV Serial Output (20 Hz)
  // Format: t_ms,rms_front,rms_top,diff_db,lag_us,corr_conf,elev_deg,azim_deg,source_class
  Serial.print(now_ms);
  Serial.print(',');
  Serial.print(rms_front, 6);
  Serial.print(',');
  Serial.print(rms_top, 6);
  Serial.print(',');
  Serial.print(diff_db, 2);
  Serial.print(',');
  Serial.print(lag_us, 2);
  Serial.print(',');
  Serial.print(corr_conf, 3);
  Serial.print(',');
  Serial.print(elev_deg, 1);
  Serial.print(',');
  Serial.print(azim_deg, 1);
  Serial.print(',');
  Serial.println(source_class);
}

static void feedStereoSample(int32_t s_front_raw, int32_t s_top_raw) {
  // Convert 24-bit left-justified in 32-bit slot to normalized float [-1.0, +1.0]
  float in_front = (float)(s_front_raw >> 8) / 8388608.0f;
  float in_top   = (float)(s_top_raw >> 8) / 8388608.0f;

  // 80 Hz 1-pole high-pass filter: y[n] = x[n] - x[n-1] + alpha * y[n-1]
  hp_y_front = (in_front - hp_x_front) + HP_ALPHA * hp_y_front;
  hp_x_front = in_front;

  hp_y_top = (in_top - hp_x_top) + HP_ALPHA * hp_y_top;
  hp_x_top = in_top;

  buf_front[sample_idx] = hp_y_front;
  buf_top[sample_idx]   = hp_y_top;

  sample_idx++;
  if (sample_idx >= WINDOW_SAMPLES) {
    processWindow();
    sample_idx = 0;
  }
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }

  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  setLed(false, false, false);

  Serial.println("# brain2v2 dual_mic 48kHz TDoA — 3D Spatial Sensing");
  Serial.println("# Baseline d=2.3cm, MaxLag=67.06us (+/-3.22 samples @ 48kHz)");
  Serial.println("# CSV: t_ms,rms_front,rms_top,diff_db,lag_us,corr_conf,elev_deg,azim_deg,source_class");

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, SAMPLE_RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_STEREO, I2S_STD_SLOT_BOTH)) {
    Serial.println("# ERROR: I2S 48kHz stereo init failed — check SCK->18, WS->17, SD->16.");
    while (1) {
      setLed(true, false, false); delay(500); setLed(false, false, false); delay(500);
      Serial.println("# halted: i2s 48kHz init");
    }
  }

  // Ambient self-test: 2 s of room tone to verify both microphones are responding
  int32_t test_buf[256];
  double sum_f = 0, sum_t = 0;
  long cnt = 0;
  unsigned long t1 = millis();
  while (millis() - t1 < 2000) {
    size_t n = i2s.readBytes((char *)test_buf, sizeof(test_buf)) / 4;
    for (size_t i = 0; i + 1 < n; i += 2) {
      double sf = (test_buf[i] >> 8) / 8388608.0;
      double st = (test_buf[i + 1] >> 8) / 8388608.0;
      sum_f += sf * sf;
      sum_t += st * st;
      cnt++;
    }
  }

  double amb_front = cnt > 0 ? sqrt(sum_f / cnt) : 0;
  double amb_top   = cnt > 0 ? sqrt(sum_t / cnt) : 0;

  Serial.print("# ambient_front=");
  Serial.print(amb_front, 6);
  if (amb_front < 0.0001) {
    Serial.println(" SILENT! Check Front mic (L/R->GND, SD->16, WS->17, SCK->18, VDD->3V3).");
  } else {
    Serial.println(" ok");
  }

  Serial.print("# ambient_top=");
  Serial.print(amb_top, 6);
  if (amb_top < 0.0001) {
    Serial.println(" SILENT! Check Top mic (L/R->3V3, SD->16, WS->17, SCK->18, VDD->3V3).");
  } else {
    Serial.println(" ok");
  }

  if (amb_front >= 0.0001 && amb_top >= 0.0001) {
    Serial.println("# ok: BOTH mics alive! Streaming 48kHz TDoA at 20 Hz");
    // Double green blink confirmation
    for (int k = 0; k < 2; k++) {
      setLed(false, true, false); delay(100); setLed(false, false, false); delay(100);
    }
  } else {
    Serial.println("# WARNING: At least one mic appears disconnected/silent.");
  }
}

void loop() {
  int32_t raw_buf[256];
  size_t n = i2s.readBytes((char *)raw_buf, sizeof(raw_buf)) / 4;
  for (size_t i = 0; i + 1 < n; i += 2) {
    feedStereoSample(raw_buf[i], raw_buf[i + 1]);
  }
}
