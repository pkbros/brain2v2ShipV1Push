// Brain2 v2 — piezo collar test (DOIT ESP32-S3 N8R2)
// Reads a 27mm piezo disc (e.g. Murata 7BB-27-4L0) through a bias circuit on
// GPIO4 and streams raw ADC at 1 kHz. No libraries: Arduino esp32 core only.
//
// Circuit (see README diagram):
//   piezo RED -> 100nF cap -> 10k resistor -> GPIO4
//   GPIO4 -> 1M resistor -> 3V3,  GPIO4 -> 1M resistor -> GND  (mid-rail bias)
//   piezo BLACK -> GND

#include <Arduino.h>

static const int PIEZO_PIN = 4; // ADC1_CH3, safe pin (no strapping, no USB)

// 1 kHz sampling: Nyquist 500 Hz covers the 85-400 Hz voice band.
// Keeps 115200 baud comfortable (~10 chars x 1000 lines/s).
static const unsigned long SAMPLE_PERIOD_US = 1000;
unsigned long lastSample = 0;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }

  Serial.println("# brain2v2 piezo_test — CSV: t_ms,adc (12-bit 0-4095, silence rests ~2048)");
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db); // full 0-3.3V range

  // Bias self-test: untouched divider rests at mid-rail (~1.65V = ~2048).
  long sum = 0;
  for (int i = 0; i < 200; i++) { sum += analogRead(PIEZO_PIN); delay(2); }
  long bias = sum / 200;
  Serial.print("# bias=");
  Serial.print(bias);
  if (bias > 1500 && bias < 2600) {
    Serial.println(" ok (mid-rail — circuit correct, speak to see numbers jump)");
  } else {
    Serial.println(" WRONG — check: 2x 1M divider to 3V3/GND, 100nF+10k in series from piezo RED, piezo BLACK->GND. See README.");
  }
}

void loop() {
  unsigned long nowUs = micros();
  if (nowUs - lastSample < SAMPLE_PERIOD_US) return;
  lastSample = nowUs;

  int v = analogRead(PIEZO_PIN);
  Serial.print(millis());
  Serial.print(',');
  Serial.println(v);
}
