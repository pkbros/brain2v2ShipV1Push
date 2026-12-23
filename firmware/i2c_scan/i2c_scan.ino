// Brain2 v2 — I2C scanner (DOIT ESP32-S3 N8R2)
// Tries pin pairs (8,9) then (5,6): isolates dead-GPIO vs dead-module.
// Upload this INSTEAD of mpu_only, open Serial Monitor at 115200,
// and tell me exactly what it prints.

#include <Wire.h>

static const int PAIRS[][2] = {{8, 9}, {5, 6}};
static const int NPAIRS = 2;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# i2c_scan: trying SDA/SCL pairs (8,9) then (5,6) @100kHz");
  delay(500);
}

void scan_pair(int sda, int scl) {
  // Pass 1: normal 100 kHz (module's own pull-ups expected).
  Wire.begin(sda, scl);
  Wire.setClock(100000);
  delay(200);
  Serial.print("# pair SDA=");
  Serial.print(sda);
  Serial.print(" SCL=");
  Serial.println(scl);
  int found = scan_bus();
  // Pass 2: ESP internal pull-ups + slow 50 kHz. If THIS finds the chip,
  // the module's onboard pull-ups died in soldering (limping, replace soon).
  if (found == 0) {
    pinMode(sda, INPUT_PULLUP);
    pinMode(scl, INPUT_PULLUP);
    Wire.setClock(50000);
    delay(200);
    Serial.println("# retry: internal pull-ups + 50kHz ...");
    found = scan_bus();
    if (found > 0) Serial.println("# => module pull-ups damaged; chip alive but limping");
  }
  if (found == 0) Serial.println("# nothing on this pair");
  Wire.end();
  pinMode(sda, INPUT);
  pinMode(scl, INPUT);
}

int scan_bus() {
  int found = 0;
  for (int addr = 0x03; addr <= 0x77; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print("# FOUND 0x");
      if (addr < 0x10) Serial.print('0');
      Serial.println(addr, HEX);
      found++;
    }
  }
  return found;
}

void loop() {
  for (int i = 0; i < NPAIRS; i++) scan_pair(PAIRS[i][0], PAIRS[i][1]);
  Serial.println("# --- rescan all pairs in 3 s (move SDA/SCL to 5/6 if 8/9 is dead) ---");
  delay(3000);
}
