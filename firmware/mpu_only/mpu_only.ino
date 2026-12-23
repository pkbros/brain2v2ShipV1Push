// Brain2 v2 — MPU-only collarbone test (DOIT ESP32-S3 N8R2)
// Raw-register driver: talks to MPU6050 AND the MPU6500/9250 chips that are
// commonly sold on "GY-521" boards (they report WHO_AM_I=0x70/0x71, which the
// Adafruit driver rejects). Also avoids repeated-start reads, which fail on
// esp32 core 3.x with these clones — every read uses a full STOP instead.
// Needs NO sensor libraries: Arduino esp32 core + Wire only.

#include <Arduino.h>
#include <Wire.h>

// DOIT ESP32-S3 N8R2 wiring: VCC->3V3 (never 5V), GND->GND,
// SDA->GPIO5, SCL->GPIO6, AD0->GND. XDA/XCL/INT left empty.
// (GPIO8/9 died on this board during soldering — 5/6 are the spares.)
static const int I2C_SDA = 5;
static const int I2C_SCL = 6;
static const int MPU_ADDR = 0x68; // AD0 tied to GND

// Stream ~500 samples/sec: plenty to see voice buzz, smooth in Serial Plotter.
static const unsigned long SAMPLE_PERIOD_US = 2000;
unsigned long lastSample = 0;

// Write one byte to a register (STOP variant — this chip+core combo
// NACKs repeated-start reads, proven in Phase 0a diagnostics).
static bool regWrite(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission(true) == 0;
}

// Read n bytes from a register (STOP variant).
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

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }

  Serial.println("# brain2v2 mpu_only (raw regs) — CSV: t_ms,ax,ay,az,gx,gy,gz (m/s^2, rad/s)");
  Serial.println("# lay sensor flat: one accel axis should read ~9.8 (gravity)");

  Wire.begin(I2C_SDA, I2C_SCL);
  Wire.setClock(100000);
  delay(500);

  // Handshake with retries: long/extension wiring + breadboard capacitance
  // can NACK the first transactions after power-up. Fatal only if persistent.
  uint8_t who = 0;
  bool seen = false;
  for (int i = 1; i <= 8; i++) {
    if (regRead(0x75, &who, 1)) { seen = true; break; }
    Serial.print("# whoami try ");
    Serial.print(i);
    Serial.println(" NACK, retrying ...");
    delay(200);
  }
  if (!seen) {
    // Last resort: is it answering at 0x69 instead (AD0 floating, not GND)?
    Wire.beginTransmission(0x69);
    if (Wire.endTransmission(true) == 0) {
      Serial.println("# ERROR: sensor answers at 0x69, not 0x68 — AD0 is NOT tied to GND. Re-tie AD0->GND and re-upload.");
    } else {
      Serial.println("# ERROR: WHO_AM_I unreadable at 0x68 AND 0x69 — broken SDA/SCL joint, short, or no power. Check: VCC~3.3V at module, SDA->GPIO5, SCL->GPIO6, AD0->GND, no SDA-SCL bridge.");
    }
    while (1) { delay(1000); Serial.println("# halted: no register read"); }
  }
  Serial.print("# WHO_AM_I=0x");
  Serial.println(who, HEX);
  if (who == 0x68) Serial.println("# chip: MPU6050/6000");
  else if (who == 0x70) Serial.println("# chip: MPU6500 (often sold as 6050 — normal, handled)");
  else if (who == 0x71) Serial.println("# chip: MPU9250 (handled)");
  else {
    Serial.println("# ERROR: unknown chip id — paste this line in chat.");
    while (1) { delay(1000); Serial.println("# halted: unknown chip"); }
  }

  regWrite(0x6B, 0x00); // PWR_MGMT_1: wake (clear sleep)
  delay(100);
  regWrite(0x1C, 0x10); // ACCEL_CONFIG: 8G full scale
  regWrite(0x1B, 0x08); // GYRO_CONFIG: 500 dps full scale
  regWrite(0x1A, 0x00); // CONFIG: widest DLPF, keeps 85-400 Hz voice buzz

  uint8_t pwr = 0;
  regRead(0x6B, &pwr, 1);
  Serial.print("# PWR_MGMT_1=0x");
  Serial.println(pwr, HEX);
  Serial.println("# ok: streaming. Open Serial Plotter (115200) to SEE voice fuzz.");
  Wire.setClock(400000);
}

void loop() {
  unsigned long nowUs = micros();
  if (nowUs - lastSample < SAMPLE_PERIOD_US) return;
  lastSample = nowUs;

  uint8_t b[14];
  if (!regRead(0x3B, b, 14)) { Serial.println("# read miss"); return; }

  // 8G: 4096 LSB/g. 500 dps: 65.5 LSB per deg/s.
  float ax = be16(b + 0) / 4096.0 * 9.80665;
  float ay = be16(b + 2) / 4096.0 * 9.80665;
  float az = be16(b + 4) / 4096.0 * 9.80665;
  float gx = be16(b + 8) / 65.5 * 0.0174533;
  float gy = be16(b + 10) / 65.5 * 0.0174533;
  float gz = be16(b + 12) / 65.5 * 0.0174533;

  Serial.print(millis());
  Serial.print(',');
  Serial.print(ax, 3); Serial.print(',');
  Serial.print(ay, 3); Serial.print(',');
  Serial.print(az, 3); Serial.print(',');
  Serial.print(gx, 3); Serial.print(',');
  Serial.print(gy, 3); Serial.print(',');
  Serial.println(gz, 3);
}
