// Brain2 v2 — SPI loopback test (DOIT ESP32-S3 N8R2, no SD module needed)
// Jumper MOSI(GPIO11) directly to MISO(GPIO13). SCK on GPIO12.
// The sketch sends patterns and checks the echo: PASS proves the ESP SPI
// peripheral + your wires + breadboard rows are all good, so any remaining
// SD failure is the module or the card — not the ESP side.

#include <Arduino.h>
#include <SPI.h>

static const int SD_SCK = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
SPIClass sdSPI(FSPI);

static const uint8_t PATTERNS[] = {0xAA, 0x55, 0xFF, 0x00, 0xA5, 0x96, 0x0F, 0xF0};

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# brain2v2 spi_loopback — jumper MOSI(11) to MISO(13), SCK on 12");
  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, -1);
  sdSPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));

  int pass = 0, total = 0;
  for (int r = 0; r < 3; r++) {
    for (int i = 0; i < 8; i++) {
      total++;
      uint8_t got = sdSPI.transfer(PATTERNS[i]);
      bool ok = (got == PATTERNS[i]);
      if (ok) pass++;
      Serial.print(ok ? "# PASS " : "# FAIL ");
      Serial.print(PATTERNS[i], HEX);
      Serial.print(" -> ");
      Serial.println(got, HEX);
    }
  }
  sdSPI.endTransaction();
  if (pass == total) {
    Serial.println("# RESULT: LOOPBACK PASS — ESP + wires + breadboard are good. SD fault is module/card side.");
  } else {
    Serial.print("# RESULT: LOOPBACK FAIL (");
    Serial.print(pass);
    Serial.print("/");
    Serial.print(total);
    Serial.println(") — ESP SPI, wires, or breadboard rows faulty. Reseat/replace jumpers, try other rows.");
  }
}

void loop() {
  delay(5000);
  Serial.println("# press RESET to re-run after rewiring");
}
