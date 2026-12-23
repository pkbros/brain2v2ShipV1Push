// Brain2 v2 — SD isolation test (DOIT ESP32-S3 N8R2 + SPI SD module)
// Tries mounting at 4 MHz, 1 MHz, then 400 kHz and reports everything:
// card type, size, and root listing. Use the output to debug "no SD".
// Wiring: VCC->5V (USB in), GND->GND, SCK->GPIO12, MISO->GPIO13,
//   MOSI->GPIO11, CS->GPIO10. Card must be FAT16/FAT32 (not exFAT).

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>

static const int SD_SCK = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS = 10;
SPIClass sdSPI(FSPI);

static const uint32_t SPEEDS[] = {4000000, 1000000, 400000};

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# brain2v2 sd_test — mount attempts + card info");
  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);

  bool ok = false;
  for (int i = 0; i < 3 && !ok; i++) {
    Serial.print("# trying ");
    Serial.print(SPEEDS[i]);
    Serial.println(" Hz ...");
    if (SD.begin(SD_CS, sdSPI, SPEEDS[i])) {
      ok = true;
      Serial.print("# MOUNTED at ");
      Serial.print(SPEEDS[i]);
      Serial.println(" Hz");
    } else {
      Serial.println("# failed");
      SD.end();
      delay(300);
    }
  }
  if (!ok) {
    Serial.println("# RESULT: no mount at any speed.");
    Serial.println("# Suspects in order: (1) 5V pin reads 0V with USB in?");
    Serial.println("# (2) SCK/MISO/MOSI order or DI/DO mapping (DI->MOSI/11, DO->MISO/13)?");
    Serial.println("# (3) card exFAT instead of FAT32? (4) dead jumper — wiggle-test each.");
    Serial.println("# Paste ALL lines above plus: 5V-pin volts, card filesystem, module pin labels.");
    while (1) { delay(2000); Serial.println("# halted: no SD at any speed"); }
  }

  uint8_t type = SD.cardType();
  Serial.print("# card type: ");
  Serial.println(type == CARD_MMC ? "MMC" : type == CARD_SD ? "SDSC"
                   : type == CARD_SDHC ? "SDHC" : "UNKNOWN");
  Serial.print("# card size MB: ");
  Serial.println((unsigned long)(SD.cardSize() / (1024 * 1024)));
  Serial.println("# root listing:");
  File root = SD.open("/");
  for (File f = root.openNextFile(); f; f = root.openNextFile()) {
    Serial.print("#   ");
    Serial.print(f.name());
    Serial.print("  ");
    Serial.print(f.size());
    Serial.println(f.isDirectory() ? " bytes [DIR]" : " bytes");
    f.close();
  }
  root.close();
  Serial.println("# RESULT: SD fully working — problem is elsewhere (re-upload pendant_rec).");
}

void loop() {
  delay(5000);
  Serial.println("# alive (re-run: press RESET after rewiring)");
}
