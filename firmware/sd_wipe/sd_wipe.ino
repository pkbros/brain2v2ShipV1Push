#include <Arduino.h>
#include <SPI.h>
#include <SD.h>

static const int SD_SCK  = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS   = 10;
static const int PIN_G   = 15;
static const int PIN_R   = 14;
SPIClass sdSPI(FSPI);

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2000) { delay(10); }
  pinMode(PIN_G, OUTPUT); digitalWrite(PIN_G, HIGH);
  pinMode(PIN_R, OUTPUT); digitalWrite(PIN_R, HIGH);

  pinMode(SD_CS, OUTPUT);
  digitalWrite(SD_CS, HIGH);
  delay(250);
  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  sdSPI.beginTransaction(SPISettings(400000, MSBFIRST, SPI_MODE0));
  for (int i = 0; i < 10; i++) sdSPI.transfer(0xFF);
  sdSPI.endTransaction();
  delay(50);

  bool ok = false;
  for (int i = 0; i < 5 && !ok; i++) {
    ok = SD.begin(SD_CS, sdSPI, 4000000);
    if (!ok) { SD.end(); delay(300); }
  }
  if (!ok) {
    Serial.println("# ERROR: SD mount failed!");
    digitalWrite(PIN_R, LOW);
    return;
  }

  Serial.println("# SD mounted. Wiping all old REC_* and CHUNK_* files...");
  int deleted = 0;
  for (int pass = 0; pass < 3; pass++) {
    File root = SD.open("/");
    if (!root) break;
    while (true) {
      String path = root.getNextFileName();
      if (path.length() == 0) break;
      const char *p = path.c_str();
      const char *n = (p[0] == '/') ? (p + 1) : p;
      if (strncmp(n, "REC_", 4) == 0 || strncmp(n, "CHUNK_", 6) == 0) {
        char full[64];
        snprintf(full, sizeof(full), "/%s", n);
        if (SD.remove(full)) {
          deleted++;
          Serial.printf("# deleted %s\n", full);
        }
      }
    }
    root.close();
  }
  Serial.printf("# SD WIPE COMPLETE! Deleted %d files. Card is 100%% clean.\n", deleted);
  digitalWrite(PIN_G, LOW); // Solid green LED = SD wipe complete!
}

void loop() {
  delay(1000);
}
