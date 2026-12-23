// Brain2 v2 — GPIO triage (DOIT ESP32-S3 N8R2)
// Toggles each candidate I2C pin HIGH/LOW in turn. Meter DC volts on the pin:
// alive pin swings ~3.3V <-> ~0V with the printout; dead pin sits flat.
// No libraries. Upload, open Serial Monitor at 115200, probe each pin.

#include <Arduino.h>

static const int PINS[] = {4, 5, 6, 7, 8, 9};
static const int NPINS = 6;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# gpio_test — each pin goes HIGH 1s, LOW 1s, in turn.");
  for (int i = 0; i < NPINS; i++) pinMode(PINS[i], OUTPUT);
}

void loop() {
  for (int i = 0; i < NPINS; i++) {
    digitalWrite(PINS[i], HIGH);
    Serial.print("# PIN ");
    Serial.print(PINS[i]);
    Serial.println(" HIGH (expect ~3.3V)");
    delay(1000);
    digitalWrite(PINS[i], LOW);
    Serial.print("# PIN ");
    Serial.print(PINS[i]);
    Serial.println(" LOW (expect ~0V)");
    delay(1000);
  }
  Serial.println("# --- cycle repeats ---");
}
