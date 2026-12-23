// Brain2 v2 — dual-stream owner gate test (DOIT ESP32-S3 N8R2)
// MPU6500/6050 on MASTOID (jaw motion) + INMP441 air mic, ONE clock.
// Streams two line types sharing firmware millis():
//   accel: t_ms,ax,ay,az            (~250 Hz, raw-reg read, STOP variant)
//   mic:   t_ms,rms                  (100 ms RMS windows @10 Hz)
// The logger already parses both into one synchronized file; analysis
// correlates jaw-envelope x mic-envelope per marked segment.
// Libraries: none beyond the ESP32 core (Wire + bundled ESP_I2S).
//
// Wiring — MPU: VCC->3V3 (never 5V), GND->GND, SDA->GPIO5, SCL->GPIO6,
//   AD0->GND. XDA/XCL/INT empty. (GPIO8/9 died on this board — 5/6 spares.)
// Wiring — mic: VDD->3V3, GND->GND, SD->GPIO16, WS->GPIO17, SCK->GPIO18,
//   L/R->GND.

#include <Arduino.h>
#include <Wire.h>
#include "ESP_I2S.h"

// ---- MPU (I2C) ----
static const int I2C_SDA = 5;
static const int I2C_SCL = 6;
static const int MPU_ADDR = 0x68;

static bool regWrite(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission(true) == 0;
}

static bool regRead(uint8_t reg, uint8_t *buf, int n) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  if (Wire.endTransmission(true) != 0) return false;
  delayMicroseconds(100);
  if (Wire.requestFrom(MPU_ADDR, n) != n) return false;
  for (int i = 0; i < n; i++) buf[i] = (uint8_t)Wire.read();
  return true;
}

static int16_t be16(const uint8_t *p) { return (int16_t)(((int)p[0] << 8) | p[1]); }

// ---- mic (I2S) ----
static const int I2S_SCK = 18;
static const int I2S_WS = 17;
static const int I2S_SD = 16;
I2SClass i2s;
static double mic_sum = 0;
static int mic_n = 0;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# brain2v2 dual_tag — accel lines t_ms,ax,ay,az + mic lines t_ms,rms (shared clock)");

  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  delay(500);
  uint8_t who = 0;
  if (!regRead(0x75, &who, 1)) {
    Serial.println("# ERROR: MPU unreadable — reseat SDA->5, SCL->6, AD0->GND.");
    while (1) { delay(1000); Serial.println("# halted: no MPU"); }
  }
  Serial.print("# MPU WHO_AM_I=0x");
  Serial.println(who, HEX);
  regWrite(0x6B, 0x00);
  delay(100);
  regWrite(0x1C, 0x10); // 8G
  regWrite(0x1B, 0x08); // 500 dps
  regWrite(0x1A, 0x00); // widest DLPF

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, 16000, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("# ERROR: I2S init failed — recheck SD->16, WS->17, SCK->18, L/R->GND.");
    while (1) { delay(1000); Serial.println("# halted: i2s init"); }
  }
  Wire.setClock(400000);
  Serial.println("# ok: dual streaming. Same logger + --guide jaw.");
}

void loop() {
  // One mic chunk (~4 ms) then one accel sample: locks both near ~250 Hz.
  int32_t buf[64];
  size_t n = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
  for (size_t i = 0; i < n; i++) {
    double s = (buf[i] >> 8) / 8388608.0;
    mic_sum += s * s;
    mic_n++;
  }
  if (mic_n >= 1600) { // 100 ms window
    Serial.print(millis());
    Serial.print(',');
    Serial.println(sqrt(mic_sum / mic_n), 6);
    mic_sum = 0;
    mic_n = 0;
  }

  uint8_t b[6];
  if (regRead(0x3B, b, 6)) {
    float ax = be16(b + 0) / 4096.0 * 9.80665;
    float ay = be16(b + 2) / 4096.0 * 9.80665;
    float az = be16(b + 4) / 4096.0 * 9.80665;
    Serial.print(millis());
    Serial.print(',');
    Serial.print(ax, 3); Serial.print(',');
    Serial.print(ay, 3); Serial.print(',');
    Serial.println(az, 3);
  }
}
