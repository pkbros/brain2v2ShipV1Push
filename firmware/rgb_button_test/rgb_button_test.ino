// Brain2 v2 — RGB + button smoke test (DOIT ESP32-S3 N8R2)
// Common-anode RGB: shared + on 3V3, color legs sink via GPIO (LOW = on).
// Red->GPIO14, Green->GPIO15, Blue->GPIO9. Button: GPIO7 -> GND (INPUT_PULLUP).
// Behavior: cycles R, G, B (500 ms each); while the button is HELD, all
// three light at once (white). Serial prints every state change.
// No libraries. Upload, open Serial Monitor at 115200.

#include <Arduino.h>

static const int PIN_R = 14;
static const int PIN_G = 15;
static const int PIN_B = 9;
static const int PIN_BTN = 7;

static void allOff() {
  digitalWrite(PIN_R, HIGH);
  digitalWrite(PIN_G, HIGH);
  digitalWrite(PIN_B, HIGH);
}

static bool pressed() {
  // Debounced: LOW twice, ~20 ms apart, counts as a real press.
  if (digitalRead(PIN_BTN) != LOW) return false;
  delay(20);
  return digitalRead(PIN_BTN) == LOW;
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  pinMode(PIN_BTN, INPUT_PULLUP);
  allOff(); // never leave a color pin floating
  Serial.println("# rgb_button_test — cycling R/G/B, hold button for white.");
}

void loop() {
  const int pins[3] = {PIN_R, PIN_G, PIN_B};
  const char *names[3] = {"RED", "GREEN", "BLUE"};
  for (int i = 0; i < 3; i++) {
    allOff();
    digitalWrite(pins[i], LOW);
    Serial.print("# ");
    Serial.println(names[i]);
    // 500 ms window, sampled every 25 ms so a press reacts fast.
    for (int t = 0; t < 20; t++) {
      if (pressed()) {
        digitalWrite(PIN_R, LOW);
        digitalWrite(PIN_G, LOW);
        digitalWrite(PIN_B, LOW);
        Serial.println("# BUTTON HELD — all on (white)");
        while (digitalRead(PIN_BTN) == LOW) { delay(25); } // wait release
        Serial.println("# released — resuming cycle");
        break;
      }
      delay(25);
    }
  }
}
