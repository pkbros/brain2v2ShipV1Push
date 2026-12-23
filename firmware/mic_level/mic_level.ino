// Brain2 v2 — close-talk mic level test (DOIT ESP32-S3 N8R2 + INMP441)
// Streams loudness (100 ms RMS, linear) at 10 Hz: CSV t_ms,rms.
// Purpose: measure the owner-vs-partner loudness GAP at collar height.
// Owner mouth ~15 cm vs others 1 m+ should read several times louder.
// Same logger + 15 s protocol as the vibration tests.
//
// Wiring: VDD->3V3 (never 5V), GND->GND, SD->GPIO16, WS->GPIO17,
//         SCK->GPIO18, L/R->GND (left slot).
// Library: none beyond the ESP32 core (uses bundled ESP_I2S, core 3.x).

#include <Arduino.h>
#include "ESP_I2S.h"

static const int I2S_SCK = 18;
static const int I2S_WS = 17;
static const int I2S_SD = 16;

static const int RATE = 16000;
static const int WIN_SAMPLES = 1600; // 100 ms windows at 16 kHz

I2SClass i2s;

static double block_sum = 0;
static int block_n = 0;

void emit_window() {
  double rms = sqrt(block_sum / block_n);
  Serial.print(millis());
  Serial.print(',');
  Serial.println(rms, 6);
  block_sum = 0;
  block_n = 0;
}

void feed(int32_t *buf, int n) {
  for (int i = 0; i < n; i++) {
    // INMP441: 24-bit sample left-justified in the 32-bit frame.
    double s = (buf[i] >> 8) / 8388608.0;
    block_sum += s * s;
    if (++block_n >= WIN_SAMPLES) emit_window();
  }
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }

  Serial.println("# brain2v2 mic_level — CSV: t_ms,rms (linear loudness, 100 ms windows)");

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("# ERROR: I2S init failed — recheck SCK->18, WS->17, SD->16.");
    while (1) { delay(1000); Serial.println("# halted: i2s init"); }
  }

  // Ambient self-test: 2 s of room tone. Dead/miswired mic reads ~0.000000.
  int32_t buf[256];
  double sum = 0;
  long cnt = 0;
  unsigned long t1 = millis();
  while (millis() - t1 < 2000) {
    size_t n = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
    for (size_t i = 0; i < n; i++) {
      double s = (buf[i] >> 8) / 8388608.0;
      sum += s * s;
      cnt++;
    }
  }
  double amb = sqrt(sum / cnt);
  Serial.print("# ambient=");
  Serial.print(amb, 6);
  if (amb < 0.0001) {
    Serial.println(" SILENT — check SD->GPIO16, WS->17, SCK->18, L/R->GND, VDD->3V3 (never 5V).");
  } else {
    Serial.println(" ok (mic alive — snap fingers near it to see rms jump)");
  }
  Serial.println("# ok: streaming at 10 lines/s. Same logger as before.");
}

void loop() {
  int32_t buf[256];
  size_t n = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
  if (n > 0) feed(buf, (int)n);
}
