// =============================================================================
// Brain2 ShipV1: pendant_v1 — Wi-Fi continuous 60 s chunk recorder
// Target: DOIT ESP32-S3 N8R2 + 2x INMP441 (shared I2S) + MicroSD (SPI)
// =============================================================================
//
// DESIGN (agreed 2026-10-31):
//
// 1. Dumb recorder. The pendant makes NO semantic decisions: no voice gate, no
//    session detection, no TDoA, no CSV. It records continuously and lets the
//    server's VAD decide what was speech. Every decision that needs intelligence
//    lives on the server where it can change without reflashing hardware.
//
// 2. Exactly 60 seconds per file, gapless. CHUNK_BYTES = 60 * 192000 = 11,520,000.
//    The SD writer owns the cut and counts bytes, so the split is byte-exact and
//    no frame is lost at the join. Core 1 NEVER blocks - if the audio loop stalls
//    for even 3 ms the I2S DMA overruns and real audio is dropped.
//
// 3. Each finished chunk is uploaded to the phone over Wi-Fi while the next one
//    records. The POST body is written to the socket in 32 KB pieces and the
//    writer is serviced between pieces, so recording never starves.
//
// 4. Every chunk knows the real time of day: the filename carries the phone's
//    epoch milliseconds. The clock is fetched from the phone at boot and
//    re-synced on every upload response, so crystal drift never accumulates.
//
// 5. Every restart is a clean test environment: the SD card is wiped at boot
//    after the phone confirms reachability. 2 quick green blinks = ready.
//
// Why not BLE: raw 48 kHz stereo is 192,000 B/s. BLE delivers ~30-80 KB/s, so
// continuous capture cannot fit. Wi-Fi gives 1-2 MB/s (~19% duty cycle for
// real-time forwarding). Bluetooth Classic/A2DP only manages this by using
// lossy compression at 25-40 KB/s - which would destroy the inter-channel
// cross-spectrum that ARGON's frozen model depends on (bands up to 14 kHz).
// =============================================================================

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include <WiFi.h>
#include <WiFiClient.h>
#include <ESP_I2S.h>
#include <Preferences.h>
#include <math.h>
#include <ctype.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/stream_buffer.h>
#include <esp32-hal-psram.h>
#include <esp_system.h>
#include "secrets.h"

// ---------------------------------------------------------------- hardware
static const int I2S_SCK = 18;
static const int I2S_WS  = 17;
static const int I2S_SD  = 16;
static const int RATE    = 48000;
I2SClass i2s;

static const int SD_SCK  = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS   = 10;
SPIClass sdSPI(FSPI);

static const int PIN_BTN = 7;
static const int PIN_R   = 14;
static const int PIN_G   = 15;
static const int PIN_B   = 9;

// ---------------------------------------------------------------- audio chain
// Identical to the frozen training signal chain: 80 Hz HPF + +18 dB soft limit.
// Must NOT change, or the ARGON bundle no longer matches its training data.
static const int WIN_SAMPLES = 2400;                  // 50 ms @ 48 kHz
static const int WIN_BYTES   = WIN_SAMPLES * 2 * sizeof(int16_t);  // 9600 B stereo
static int16_t wavBuf[WIN_SAMPLES * 2];
static int     wavBufIdx = 0;
static const float HP_ALPHA = 0.9896f;
static float hp_xf = 0, hp_yf = 0, hp_xt = 0, hp_yt = 0;
static const float WAV_GAIN = 8.0f;

static inline int16_t wavSample(float hp_val) {
  float v = hp_val * WAV_GAIN;
  if (v > 0.90f)  v = 0.90f + 0.10f * tanhf((v - 0.90f) * 10.0f);
  if (v < -0.90f) v = -0.90f - 0.10f * tanhf((-v - 0.90f) * 10.0f);
  return (int16_t)(v * 32767.0f);
}

// ---------------------------------------------------------------- chunk policy
static const size_t BYTES_PER_SEC   = RATE * 2 * 2;        // 192,000
static const size_t CHUNK_SECONDS   = 60;
static const size_t CHUNK_BYTES     = CHUNK_SECONDS * BYTES_PER_SEC;  // 11,520,000
static const size_t PCM_RING_BYTES  = 1024 * 1024;         // 5.46 s of slack
static const size_t PCM_TRIGGER     = 16384;
static const size_t IO_CHUNK        = 16384;

static StaticStreamBuffer_t pcmSB;
static uint8_t *pcmStore = nullptr;
static StreamBufferHandle_t pcmRing = nullptr;

// ---------------------------------------------------------------- wav header
struct WavHeader {
  char riff[4]      = {'R','I','F','F'};
  uint32_t flen     = 0;
  char wave[4]      = {'W','A','V','E'};
  char fmt[4]       = {'f','m','t',' '};
  uint32_t fmtlen   = 16;
  uint16_t fmttag   = 1;
  uint16_t ch       = 2;
  uint32_t rate     = RATE;
  uint32_t bytesec  = RATE * 2 * 2;
  uint16_t align    = 4;
  uint16_t bits     = 16;
  char data[4]      = {'d','a','t','a'};
  uint32_t datalen  = 0;
};

// ---------------------------------------------------------------- clock
// epoch = clockOffsetMs + millis(). Zero until the phone tells us the time.
static volatile int64_t clockOffsetMs = 0;
static inline bool  clockKnown() { return clockOffsetMs != 0; }
static inline int64_t wallNowMs() { return clockKnown() ? clockOffsetMs + (int64_t)millis() : 0; }

// ---------------------------------------------------------------- writer state
static File     wav;
static char     wavName[96] = {0};
static uint32_t wavDataLen  = 0;
static bool     wavOpen     = false;
static uint32_t chunkSeq    = 0;
Preferences prefs;

// ---------------------------------------------------------------- wifi / upload
static volatile bool wifiUp = false;
static IPAddress phoneIp;
static WiFiClient upClient;
static File       upFile;
static char       upPath[96] = {0};
static size_t     upSize = 0, upSent = 0, upLastLogSent = 0;
enum UpState : uint8_t { UP_IDLE = 0, UP_SENDING = 1 };
static UpState    upState = UP_IDLE;
static unsigned long upLastTryMs = 0;
static unsigned long upBackoffMs = 1000;
static unsigned long upOkCount = 0, upFailCount = 0;
static uint8_t upBuf[32768];
// A file that repeatedly fails *after* the phone accepted the connection could
// otherwise block every chunk behind it forever, because the uploader always
// picks the lowest sequence number. Track the head file and quarantine it so
// the queue keeps draining; the audio itself is never deleted.
static char       upStuckPath[96] = {0};
static uint8_t    upStuckCount = 0;
#define UP_MAX_FILE_FAILURES 6

// Audio actually lost because the ring buffer overflowed. Must stay 0: a chunk
// can still be a perfect 11,520,000 bytes and contain holes, so this counter is
// the only honest proof that no frames were dropped.
static volatile uint32_t ringDropBytes = 0;

static void ledOff() {
  digitalWrite(PIN_R, HIGH);
  digitalWrite(PIN_G, HIGH);
  digitalWrite(PIN_B, HIGH);
}
static void led(uint8_t pin, bool on) { digitalWrite(pin, on ? LOW : HIGH); }

static void blinkReady() {
  for (int i = 0; i < 2; i++) {
    led(PIN_G, true);  delay(120);
    led(PIN_G, false); delay(120);
  }
}

// =============================================================================
// SD
// =============================================================================
static bool mountSdCard() {
  pinMode(SD_CS, OUTPUT);
  digitalWrite(SD_CS, HIGH);
  delay(250);
  sdSPI.end();
  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  sdSPI.beginTransaction(SPISettings(400000, MSBFIRST, SPI_MODE0));
  for (int i = 0; i < 10; i++) sdSPI.transfer(0xFF);
  sdSPI.endTransaction();
  delay(50);
  for (int attempt = 0; attempt < 5; attempt++) {
    if (SD.begin(SD_CS, sdSPI, 20000000)) return true;
    if (SD.begin(SD_CS, sdSPI, 4000000)) return true;
    SD.end();
    digitalWrite(SD_CS, HIGH);
    delay(300);
  }
  return false;
}

static bool isRecName(const char *n) {
  return n[0] == 'R' && n[1] == 'E' && n[2] == 'C' && n[3] == '_';
}

static bool isStuckName(const char *n) {
  return strncmp(n, "STUCK_", 6) == 0;
}

static bool endsWith(const char *n, const char *ext) {
  size_t ln = strlen(n), le = strlen(ext);
  return ln > le && strcmp(n + ln - le, ext) == 0;
}

// Wipe every recording (REC_* and STUCK_*). Triggered manually via 5-second
// button hold or serial PURGE. Never called automatically at boot so unshipped
// recordings survive power cycles and resets.
static int wipeAllRecordings() {
  File root = SD.open("/");
  if (!root) return -1;
  int removed = 0;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *p = path.c_str();
    const char *n = (p[0] == '/') ? (p + 1) : p;
    if (!isRecName(n) && !isStuckName(n)) continue;
    char full[96];
    snprintf(full, sizeof(full), "/%s", n);
    if (SD.remove(full)) removed++;
  }
  root.close();
  return removed;
}

// Inspect any existing REC_*.wav files at boot: remove 0-sample (<=44 B) stubs
// and patch the RIFF/data lengths on any WAV that was interrupted by an
// unexpected reset before closeChunk() could patch its header.
static int repairUnclosedWavsAtBoot(int *outRepaired, int *outStubsRemoved) {
  *outRepaired = 0;
  *outStubsRemoved = 0;
  static char paths[64][96];
  File root = SD.open("/");
  if (!root) return 0;
  int pending = 0;
  int pathCount = 0;
  while (pathCount < 64) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *p = path.c_str();
    const char *n = (p[0] == '/') ? (p + 1) : p;
    if (!isRecName(n) || !endsWith(n, ".wav")) continue;
    snprintf(paths[pathCount], sizeof(paths[0]), "/%s", n);
    pathCount++;
  }
  root.close();

  for (int i = 0; i < pathCount; i++) {
    File f = SD.open(paths[i], "r+");
    if (!f) continue;
    uint32_t sz = f.size();
    if (sz <= sizeof(WavHeader)) {
      f.close();
      SD.remove(paths[i]);
      (*outStubsRemoved)++;
      continue;
    }
    uint32_t flen = 0, dlen = 0;
    f.seek(4);  f.read((uint8_t*)&flen, 4);
    f.seek(40); f.read((uint8_t*)&dlen, 4);
    uint32_t wantFlen = sz - 8;
    uint32_t wantDlen = sz - sizeof(WavHeader);
    if (flen != wantFlen || dlen != wantDlen) {
      f.seek(4);  f.write((uint8_t*)&wantFlen, 4);
      f.seek(40); f.write((uint8_t*)&wantDlen, 4);
      f.flush();
      (*outRepaired)++;
    }
    f.close();
    pending++;
  }
  return pending;
}

static const char* resetReasonName(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:  return "POWERON";
    case ESP_RST_SW:       return "SW_RESET";
    case ESP_RST_PANIC:    return "PANIC";
    case ESP_RST_INT_WDT:  return "INT_WDT";
    case ESP_RST_TASK_WDT: return "TASK_WDT";
    case ESP_RST_WDT:      return "OTHER_WDT";
    case ESP_RST_DEEPSLEEP:return "DEEPSLEEP";
    case ESP_RST_BROWNOUT: return "BROWNOUT";
    case ESP_RST_SDIO:     return "SDIO";
    default:               return "UNKNOWN";
  }
}

// =============================================================================
// WIFI + CLOCK
// =============================================================================
static bool connectWifi(unsigned long timeoutMs) {
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);          // keep latency low for uploads
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < timeoutMs) {
    delay(100);
  }
  if (WiFi.status() != WL_CONNECTED) return false;
  phoneIp = WiFi.gatewayIP();    // the phone is the hotspot
  wifiUp = true;
  Serial.printf("# Wi-Fi up: ip=%s phone=%s rssi=%d\n",
                WiFi.localIP().toString().c_str(),
                phoneIp.toString().c_str(), WiFi.RSSI());
  return true;
}

// Ask the phone for its current wall clock. Returns 0 on failure.
// Short timeouts: this blocks the SD writer while it runs.
static int64_t fetchPhoneEpochMs() {
  WiFiClient c;
  if (!c.connect(phoneIp, PHONE_PORT, 1000)) return 0;
  c.setTimeout(2);
  c.printf("GET /hello HTTP/1.1\r\nHost: %s:%d\r\nConnection: close\r\n\r\n",
           phoneIp.toString().c_str(), PHONE_PORT);
  unsigned long t0 = millis();
  String body;
  while (millis() - t0 < 1500) {
    while (c.available()) body += (char)c.read();
    if (!c.connected() && !c.available()) break;
    delay(5);
  }
  c.stop();
  parseResearchState(body);
  int k = body.indexOf("epoch_ms");
  if (k < 0) return 0;
  int colon = body.indexOf(':', k);
  if (colon < 0) return 0;
  int64_t v = 0;
  for (int i = colon + 1; i < (int)body.length(); i++) {
    char ch = body[i];
    if (ch >= '0' && ch <= '9') v = v * 10 + (ch - '0');
    else if (v > 0) break;
    else if (ch != ' ') break;
  }
  return (v > 1700000000000LL) ? v : 0;
}

static bool researchActive = false;
static char researchSubject[32] = "sub_01";
static char researchMode[12] = "test";
static volatile bool forceRotateChunk = false;
static volatile bool recordingPaused = false;
static volatile bool pauseStateChanged = false;
static volatile bool wipeCardRequested = false;
static int lastPhoneCmdSeq = -1;

static void blinkPaused() {
  for (int i = 0; i < 2; i++) {
    led(PIN_R, true);  delay(120);
    led(PIN_R, false); delay(120);
  }
}

static void blinkWipeDone() {
  for (int i = 0; i < 5; i++) {
    led(PIN_R, true);  delay(180);
    led(PIN_R, false); delay(180);
  }
}

static void sendPhoneLog(const char* msg) {
  if (WiFi.status() != WL_CONNECTED || !phoneIp[0]) return;
  WiFiClient lc;
  if (!lc.connect(phoneIp, PHONE_PORT, 300)) return;
  size_t len = strlen(msg);
  lc.printf("POST /pendant-log HTTP/1.1\r\nHost: %s:%d\r\nContent-Type: text/plain\r\nContent-Length: %u\r\nConnection: close\r\n\r\n",
            phoneIp.toString().c_str(), PHONE_PORT, (unsigned)len);
  lc.write((const uint8_t*)msg, len);
  lc.stop();
}

static void parseResearchState(const String& body) {
  int sqk = body.indexOf("\"cmd_seq\"");
  if (sqk >= 0) {
    int colon = body.indexOf(':', sqk);
    if (colon >= 0) {
      int seqVal = body.substring(colon + 1).toInt();
      if (seqVal < lastPhoneCmdSeq) {
        return;  // ignore stale/out-of-order state payload
      }
      if (seqVal > lastPhoneCmdSeq) {
        lastPhoneCmdSeq = seqVal;
        int pk = body.indexOf("\"paused\"");
        if (pk >= 0) {
          int pcolon = body.indexOf(':', pk);
          if (pcolon >= 0) {
            String ptail = body.substring(pcolon + 1, min((int)body.length(), pcolon + 12));
            ptail.trim();
            bool wantPause = ptail.startsWith("true");
            if (wantPause != recordingPaused) {
              recordingPaused = wantPause;
              pauseStateChanged = true;
            }
          }
        }
      }
    }
  }
  bool newActive = researchActive;
  int rk = body.indexOf("\"research\"");
  if (rk >= 0) {
    int colon = body.indexOf(':', rk);
    if (colon >= 0) {
      String tail = body.substring(colon + 1, min((int)body.length(), colon + 12));
      tail.trim();
      newActive = tail.startsWith("true");
    }
  }
  char newSub[32]; strncpy(newSub, researchSubject, sizeof(newSub)); newSub[31] = 0;
  int sk = body.indexOf("\"subject\"");
  if (sk >= 0) {
    int q1 = body.indexOf('"', body.indexOf(':', sk) + 1);
    int q2 = (q1 >= 0) ? body.indexOf('"', q1 + 1) : -1;
    if (q1 >= 0 && q2 > q1) {
      String s = body.substring(q1 + 1, q2);
      s.toCharArray(newSub, sizeof(newSub));
    }
  }
  char newMode[12]; strncpy(newMode, researchMode, sizeof(newMode)); newMode[11] = 0;
  int mk = body.indexOf("\"mode\"");
  if (mk >= 0) {
    int q1 = body.indexOf('"', body.indexOf(':', mk) + 1);
    int q2 = (q1 >= 0) ? body.indexOf('"', q1 + 1) : -1;
    if (q1 >= 0 && q2 > q1) {
      String m = body.substring(q1 + 1, q2);
      m.toCharArray(newMode, sizeof(newMode));
    }
  }
  if (newActive != researchActive || strcmp(newSub, researchSubject) != 0 || strcmp(newMode, researchMode) != 0) {
    researchActive = newActive;
    strncpy(researchSubject, newSub, sizeof(researchSubject));
    strncpy(researchMode, newMode, sizeof(researchMode));
    if (wavOpen) {
      forceRotateChunk = true;
    }
    char logBuf[96];
    snprintf(logBuf, sizeof(logBuf), "research=%d subject=%s mode=%s", (int)researchActive, researchSubject, researchMode);
    Serial.printf("# %s\n", logBuf);
    sendPhoneLog(logBuf);
  }
}

static void applyClock(int64_t phoneMs) {
  if (phoneMs <= 1700000000000LL) return;
  clockOffsetMs = phoneMs - (int64_t)millis();
}

// =============================================================================
// CHUNK WRITER (Core 0) - owns the 60 s cut
// =============================================================================
static void wavPatchAndClose() {
  if (!wav) return;
  uint32_t flen = 36 + wavDataLen;
  wav.seek(4);  wav.write((uint8_t*)&flen, 4);
  wav.seek(40); wav.write((uint8_t*)&wavDataLen, 4);
  wav.flush();
  wav.close();
}

static bool openNextChunk() {
  chunkSeq = prefs.getUInt("seq", 0) + 1;
  prefs.putUInt("seq", chunkSeq);

  int64_t ts = wallNowMs();                    // 0 when the clock is unknown yet
  if (researchActive) {
    snprintf(wavName, sizeof(wavName), "/REC_%05lu_%lld_%s_%s.wav",
             (unsigned long)chunkSeq, (long long)ts, researchSubject, researchMode);
  } else {
    snprintf(wavName, sizeof(wavName), "/REC_%05lu_%lld.wav",
             (unsigned long)chunkSeq, (long long)ts);
  }

  wav = SD.open(wavName, FILE_WRITE);
  if (!wav) return false;
  char openBuf[96];
  snprintf(openBuf, sizeof(openBuf), "rec open %s", wavName);
  sendPhoneLog(openBuf);
  WavHeader h;
  wav.write((uint8_t*)&h, sizeof(h));
  wav.close();

  wav = SD.open(wavName, "r+");
  if (!wav) return false;
  wav.seek(wav.size());
  wavDataLen = 0;
  wavOpen = true;
  Serial.printf("# chunk open  %s\n", wavName);
  return true;
}

static void closeChunk() {
  if (!wavOpen) return;
  wavOpen = false;
  if (wavDataLen == 0) {
    if (wav) wav.close();
    SD.remove(wavName);
    Serial.printf("# chunk discarded (0 audio bytes): %s\n", wavName);
    ringDropBytes = 0;
    return;
  }
  wavPatchAndClose();
  if (ringDropBytes) {
    Serial.printf("# chunk done  %s  %.1f s  %lu B  ** DROPPED %lu B of audio **\n",
                  wavName, wavDataLen / (double)BYTES_PER_SEC,
                  (unsigned long)wavDataLen, (unsigned long)ringDropBytes);
  } else {
    Serial.printf("# chunk done  %s  %.1f s  %lu B  (0 B dropped)\n",
                  wavName, wavDataLen / (double)BYTES_PER_SEC, (unsigned long)wavDataLen);
  }
  ringDropBytes = 0;
  upLastTryMs = 0;   // make the uploader look immediately
  upBackoffMs = 1000;
}

// =============================================================================
// UPLOADER - incremental, never blocks the writer for long
// =============================================================================
static bool findOldestClosedWav(char *out, size_t maxLen) {
  int bestSeq = 9999999;
  char best[96] = {0};
  File root = SD.open("/");
  if (!root) return false;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *p = path.c_str();
    const char *n = (p[0] == '/') ? (p + 1) : p;
    if (!isRecName(n) || !endsWith(n, ".wav")) continue;
    char full[96];
    snprintf(full, sizeof(full), "/%s", n);
    if (wavOpen && strcmp(full, wavName) == 0) continue;   // never ship the live file
    int seq = atoi(n + 4);
    if (seq > 0 && seq < bestSeq) {
      bestSeq = seq;
      snprintf(best, sizeof(best), "%s", full);
    }
  }
  root.close();
  if (!best[0]) return false;
  snprintf(out, maxLen, "%s", best);
  return true;
}

// Only call this for failures that happened AFTER a successful connect. A
// plain "phone unreachable" is a network problem and must not condemn a
// perfectly good recording.
static void noteUploadFailure() {
  if (!upPath[0]) return;
  if (strcmp(upStuckPath, upPath) != 0) {
    snprintf(upStuckPath, sizeof(upStuckPath), "%s", upPath);
    upStuckCount = 0;
  }
  if (++upStuckCount >= UP_MAX_FILE_FAILURES) {
    char bad[96];
    snprintf(bad, sizeof(bad), "/STUCK_%s", (upPath[0] == '/') ? (upPath + 1) : upPath);
    SD.rename(upPath, bad);
    Serial.printf("# QUARANTINED %s after %u attempts -> %s (audio kept on card)\n",
                  upPath, (unsigned)upStuckCount, bad);
    upStuckCount = 0;
    upStuckPath[0] = 0;
  }
}

static void abortUpload(bool removeFile, const char *why, bool countAsFileError = false) {
  Serial.printf("# upload ABORT (%s) at %u/%u B of %s\n",
                why, (unsigned)upSent, (unsigned)upSize, upPath);
  if (upClient) upClient.stop();
  if (upFile) upFile.close();
  if (removeFile && upPath[0]) SD.remove(upPath);
  if (countAsFileError) noteUploadFailure();
  upState = UP_IDLE;
  upPath[0] = 0;
  upSent = upSize = 0;
}

// One bounded step. Returns quickly so the caller can service the ring buffer.
static void uploadStep() {
  if (!wifiUp || WiFi.status() != WL_CONNECTED) { wifiUp = false; return; }

  if (upState == UP_IDLE) {
    if (millis() - upLastTryMs < upBackoffMs) return;
    upLastTryMs = millis();
    if (!findOldestClosedWav(upPath, sizeof(upPath))) return;

    upFile = SD.open(upPath, FILE_READ);
    if (!upFile) return;
    upSize = upFile.size();
    if (upSize <= sizeof(WavHeader)) {          // empty stub, discard
      upFile.close();
      SD.remove(upPath);
      upPath[0] = 0;
      return;
    }
    const char *name = (upPath[0] == '/') ? (upPath + 1) : upPath;
    // Short timeout: this blocks the SD writer, so a dead phone must never be
    // able to stall recording for seconds at a time.
    if (!upClient.connect(phoneIp, PHONE_PORT, 1200)) {
      upFile.close();
      upFile = File();
      upFailCount++;
      if (upFailCount == 1 || upFailCount % 10 == 0) {
        Serial.printf("# phone unreachable at %s:%d (fails=%lu, retry in %lu ms)\n",
                      phoneIp.toString().c_str(), PHONE_PORT,
                      (unsigned long)upFailCount, (unsigned long)upBackoffMs);
      }
      upPath[0] = 0;
      upBackoffMs = upBackoffMs * 2;
      if (upBackoffMs > 30000UL) upBackoffMs = 30000UL;
      return;
    }
    upBackoffMs = 1000;
    upClient.setNoDelay(true);
    upClient.setTimeout(10);
    upClient.printf("POST /upload HTTP/1.1\r\n"
                    "Host: %s:%d\r\n"
                    "X-Filename: %s\r\n"
                    "Content-Type: audio/wav\r\n"
                    "Content-Length: %u\r\n"
                    "Connection: close\r\n\r\n",
                    phoneIp.toString().c_str(), PHONE_PORT, name, (unsigned)upSize);
    upSent = 0;
    upLastLogSent = 0;
    upState = UP_SENDING;
    Serial.printf("# upload start %s (%u B) -> %s:%d\n",
                  upPath, (unsigned)upSize, phoneIp.toString().c_str(), PHONE_PORT);
    led(PIN_B, true);
    return;
  }

  if (upState == UP_SENDING) {
    if (!upClient.connected()) { abortUpload(false, "socket closed"); led(PIN_B, false); return; }
    // Check if the phone pushed an in-flight state update (Apply subject / Pause / Resume)
    // onto the open upload socket so we react in <50ms without waiting for the 11.5 MB upload!
    while (upClient.available() && upSent < upSize) {
      String cmdLine = upClient.readStringUntil('\n');
      parseResearchState(cmdLine);
    }
    size_t want = upSize - upSent;
    if (want > sizeof(upBuf)) want = sizeof(upBuf);
    size_t n = upFile.read(upBuf, want);
    if (n == 0) { abortUpload(false, "SD read failed", true); led(PIN_B, false); return; }
    size_t wrote = upClient.write(upBuf, n);
    if (wrote != n) {
      abortUpload(false, "socket write short", false);
      led(PIN_B, false);
      return;
    }
    upSent += n;

    // Progress heartbeat so a stalled transfer is visible instead of silent.
    if (upSent - upLastLogSent >= (2u * 1024u * 1024u) || upSent >= upSize) {
      upLastLogSent = upSent;
      Serial.printf("# sending %s %u/%u B (%u%%)\n", upPath,
                    (unsigned)upSent, (unsigned)upSize,
                    (unsigned)((uint64_t)upSent * 100 / upSize));
    }

    if (upSent >= upSize) {
      // Read the status line + body (the phone replies with epoch_ms).
      String resp;
      unsigned long t0 = millis();
      while (millis() - t0 < 4000) {
        while (upClient.available()) resp += (char)upClient.read();
        if (!upClient.connected() && !upClient.available()) break;
        delay(2);
      }
      // Use indexOf so any in-flight JSON state line pushed just before HTTP/1.1 200
      // does not cause a false rejection.
      bool ok = (resp.indexOf("HTTP/1.1 200") >= 0) || (resp.indexOf("HTTP/1.0 200") >= 0);

      // Re-sync the clock from the reply so drift never accumulates.
      parseResearchState(resp);
      int k = resp.indexOf("epoch_ms");
      if (k >= 0) {
        int colon = resp.indexOf(':', k);
        int64_t v = 0;
        for (int i = colon + 1; i >= 0 && i < (int)resp.length(); i++) {
          char ch = resp[i];
          if (ch >= '0' && ch <= '9') v = v * 10 + (ch - '0');
          else if (v > 0) break;
          else if (ch != ' ') break;
        }
        applyClock(v);
      }

      if (ok) {
        upFile.close();
        SD.remove(upPath);          // delete only after the phone confirmed
        upOkCount++;
        Serial.printf("# shipped %s (%u B) ok=%lu fail=%lu\n",
                      upPath, (unsigned)upSize, (unsigned long)upOkCount, (unsigned long)upFailCount);
        char shipBuf[96];
        snprintf(shipBuf, sizeof(shipBuf), "shipped %s (%u B)", upPath, (unsigned)upSize);
        sendPhoneLog(shipBuf);
        upClient.stop();
        upState = UP_IDLE;
        upPath[0] = 0;
        upSent = upSize = 0;
        upBackoffMs = 1000;
      } else {
        upFailCount++;
        Serial.printf("# upload rejected for %s (reply: %.40s)\n", upPath, resp.c_str());
        abortUpload(false, "rejected");
        upBackoffMs = upBackoffMs * 2;
        if (upBackoffMs > 30000UL) upBackoffMs = 30000UL;
      }
      led(PIN_B, false);
    }
  }
}

// =============================================================================
// CORE 0 TASK: drain ring -> SD, cut at 60 s, ship when idle
// =============================================================================
static void writerTask(void *arg) {
  (void)arg;
  uint8_t *buf = (uint8_t*)malloc(IO_CHUNK);
  if (!buf) { vTaskDelete(NULL); return; }
  unsigned long lastWifiTry = 0, lastClockTry = 0;

  for (;;) {
    if (wipeCardRequested) {
      wipeCardRequested = false;
      if (upClient) upClient.stop();
      if (upFile) upFile.close();
      upState = UP_IDLE;
      upPath[0] = 0;
      upSent = upSize = 0;
      led(PIN_B, false);
      if (wavOpen) {
        if (wav) wav.close();
        wavOpen = false;
        wavDataLen = 0;
      }
      xStreamBufferReset(pcmRing);
      ringDropBytes = 0;
      int wiped = wipeAllRecordings();
      chunkSeq = 0;
      prefs.putUInt("seq", 0);
      upStuckCount = 0;
      upStuckPath[0] = 0;
      blinkWipeDone();
      char wipeMsg[96];
      snprintf(wipeMsg, sizeof(wipeMsg), "SD WIPED CLEAN (5s hold): removed %d file(s), seq=0", wiped);
      Serial.printf("# %s\n", wipeMsg);
      sendPhoneLog(wipeMsg);
      continue;
    }

    if (pauseStateChanged) {
      pauseStateChanged = false;
      if (recordingPaused) {
        // Drain any remaining bytes in ring before closing the WAV cleanly
        while (xStreamBufferBytesAvailable(pcmRing) > 0 && wavOpen && wav) {
          size_t n = xStreamBufferReceive(pcmRing, buf, IO_CHUNK, 0);
          if (n) wavDataLen += wav.write(buf, n);
        }
        if (wavOpen) closeChunk();
        blinkPaused();
        Serial.println("# PAUSED (recording stopped, draining upload queue)");
        sendPhoneLog("PAUSED (recording stopped, draining queue)");
      } else {
        // Fetch latest /hello before opening the new chunk so any subject change is applied
        if (wifiUp && upState == UP_IDLE) {
          int64_t t = fetchPhoneEpochMs();
          if (t > 0) applyClock(t);
        }
        forceRotateChunk = false;
        blinkReady();
        Serial.println("# RESUMED (2 green blinks)");
        sendPhoneLog("RESUMED recording");
      }
    }

    if (recordingPaused) {
      xStreamBufferReset(pcmRing);
      if (wifiUp) {
        // While paused, no SD write contention exists -> burst upload at full speed!
        for (int b = 0; b < 8; b++) {
          uploadStep();
          if (upState == UP_IDLE || wipeCardRequested) break;
        }
        static unsigned long lastPauseHelloMs = 0;
        if (upState == UP_IDLE && millis() - lastPauseHelloMs >= 2000) {
          lastPauseHelloMs = millis();
          int64_t t = fetchPhoneEpochMs();
          if (t > 0) applyClock(t);
        }
      }
      vTaskDelay(10 / portTICK_PERIOD_MS);
      continue;
    }

    if (!wavOpen && xStreamBufferBytesAvailable(pcmRing) > 0) {
      if (!openNextChunk()) { vTaskDelay(200 / portTICK_PERIOD_MS); continue; }
    }

    size_t ask = IO_CHUNK;
    if (wavOpen) {
      size_t remaining = CHUNK_BYTES - wavDataLen;
      if (remaining == 0) { closeChunk(); continue; }
      if (ask > remaining) ask = remaining;   // never overshoot the 60 s boundary
    }
    size_t n = xStreamBufferReceive(pcmRing, buf, ask, pdMS_TO_TICKS(5));
    if (n && wavOpen && wav) {
      wavDataLen += wav.write(buf, n);
    }

    if (wavOpen && (wavDataLen >= CHUNK_BYTES || forceRotateChunk)) {
      forceRotateChunk = false;
      closeChunk();
    }

    // Network housekeeping runs ONLY on this (Core 0) task and only when the
    // recorder is well ahead. Any blocking call here must cost far less than the
    // 5.46 s the ring buffer can absorb.
    // Report Wi-Fi transitions unconditionally: a silently dropped link is
    // otherwise indistinguishable from "the phone never answered".
    static int lastWifiStatus = -1;
    int wifiStatus = (int)WiFi.status();
    if (wifiStatus != lastWifiStatus) {
      lastWifiStatus = wifiStatus;
      Serial.printf("# wifi status %d ip=%s rssi=%d\n", wifiStatus,
                    WiFi.localIP().toString().c_str(), WiFi.RSSI());
    }

    if (xStreamBufferBytesAvailable(pcmRing) < (PCM_RING_BYTES / 8)) {
      if (!wifiUp && millis() - lastWifiTry > 30000UL) {
        lastWifiTry = millis();
        connectWifi(3000);
      }
      if (wifiUp && !clockKnown() && millis() - lastClockTry > 5000UL) {
        lastClockTry = millis();
        int64_t ms = fetchPhoneEpochMs();
        if (ms) {
          applyClock(ms);
          Serial.printf("# clock from phone (retry): %lld\n", (long long)ms);
        }
      }
      if (wifiUp && xStreamBufferBytesAvailable(pcmRing) < (PCM_RING_BYTES / 4)) {
        // Burst up to 4 x 32KB (128KB) per iteration while ring buffer stays < 25% full
        for (int b = 0; b < 4 && xStreamBufferBytesAvailable(pcmRing) < (PCM_RING_BYTES / 4); b++) {
          uploadStep();
          if (upState == UP_IDLE || pauseStateChanged || forceRotateChunk) break;
        }
        static unsigned long lastHelloMs = 0;
        if (upState == UP_IDLE && millis() - lastHelloMs >= 3000) {
          lastHelloMs = millis();
          int64_t t = fetchPhoneEpochMs();
          if (t > 0) applyClock(t);
        }
      }
    }
  }
}

// =============================================================================
// CORE 1: capture only. Must never block.
// =============================================================================
static void feedSample(int32_t raw_front, int32_t raw_top) {
  if (recordingPaused) return;
  float in_f = (float)(raw_front >> 8) / 8388608.0f;
  float in_t = (float)(raw_top  >> 8) / 8388608.0f;

  hp_yf = (in_f - hp_xf) + HP_ALPHA * hp_yf; hp_xf = in_f;
  hp_yt = (in_t - hp_xt) + HP_ALPHA * hp_yt; hp_xt = in_t;

  wavBuf[wavBufIdx++] = wavSample(hp_yf);
  wavBuf[wavBufIdx++] = wavSample(hp_yt);

  if (wavBufIdx >= WIN_SAMPLES * 2) {
    size_t wrote = xStreamBufferSend(pcmRing, (const uint8_t*)wavBuf, WIN_BYTES, 0);
    if (wrote < WIN_BYTES) ringDropBytes += (uint32_t)(WIN_BYTES - wrote);
    wavBufIdx = 0;
  }
}

// ---------------------------------------------------------------- serial console
static char serialCmd[32];
static uint8_t serialCmdLen = 0;

static void serialList() {
  File root = SD.open("/");
  if (!root) return;
  int count = 0; uint64_t total = 0;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *p = path.c_str();
    const char *n = (p[0] == '/') ? (p + 1) : p;
    if (!isRecName(n) && !isStuckName(n)) continue;
    char full[96];
    snprintf(full, sizeof(full), "/%s", n);
    File f = SD.open(full, FILE_READ);
    if (!f) continue;
    uint32_t sz = f.size();
    f.close();
    count++; total += sz;
    bool isOpen = (wavOpen && strcmp(full, wavName) == 0);
    Serial.printf("# %s %lu B (%.2f s)%s\n", full, (unsigned long)sz,
                  sz / (double)BYTES_PER_SEC, isOpen ? "  <- RECORDING" : "");
  }
  root.close();
  Serial.printf("# %d file(s), %lu B, free=%lu B\n", count, (unsigned long)total,
                (unsigned long)(SD.totalBytes() - SD.usedBytes()));
}

static void handleCmd(char *cmd) {
  for (char *q = cmd; *q; ++q) *q = (char)toupper((unsigned char)*q);
  if (!strcmp(cmd, "LS"))        serialList();
  else if (!strcmp(cmd, "PURGE")) Serial.printf("# PURGE: removed %d\n", wipeAllRecordings());
  else if (!strcmp(cmd, "CLOCK")) Serial.printf("# epoch=%lld known=%d\n",
                                                (long long)wallNowMs(), (int)clockKnown());
  else if (!strcmp(cmd, "NET")) {
    Serial.printf("# wifiUp=%d status=%d ip=%s phone=%s rssi=%d\n",
                  (int)wifiUp, (int)WiFi.status(),
                  WiFi.localIP().toString().c_str(), phoneIp.toString().c_str(), WiFi.RSSI());
    Serial.printf("# upState=%d ok=%lu fail=%lu backoff=%lu ringAvail=%u\n",
                  (int)upState, (unsigned long)upOkCount, (unsigned long)upFailCount,
                  (unsigned long)upBackoffMs, (unsigned)xStreamBufferBytesAvailable(pcmRing));
  }
  else if (!strcmp(cmd, "HELP"))  Serial.println("# LS | PURGE | CLOCK | NET | HELP");
  else if (cmd[0])                Serial.printf("# unknown '%s'\n", cmd);
}

static void pollSerial() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\r') continue;
    if (ch == '\n') {
      serialCmd[serialCmdLen] = 0;
      if (serialCmdLen) handleCmd(serialCmd);
      serialCmdLen = 0;
    } else if (serialCmdLen < sizeof(serialCmd) - 1) {
      serialCmd[serialCmdLen++] = ch;
    }
  }
}

// =============================================================================
// SETUP
// =============================================================================
static int32_t carryWord = 0;
static bool    haveCarry = false;

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 2000) { delay(10); }
  Serial.println("\n# Brain2 ShipV1 pendant_v1 (Wi-Fi, 60 s gapless chunks)");

  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  ledOff();

  // A transient SD glitch must never brick the pendant until someone physically
  // power-cycles it. Retry forever with a slow red blink instead of halting.
  int mountTries = 0;
  while (!mountSdCard()) {
    mountTries++;
    if (mountTries == 1 || mountTries % 10 == 0) {
      Serial.printf("# SD mount failed (attempt %d), retrying...\n", mountTries);
    }
    led(PIN_R, true);  delay(150);
    led(PIN_R, false); delay(350);
  }
  if (mountTries) Serial.printf("# SD recovered after %d retries\n", mountTries);
  Serial.printf("# SD mounted, free=%lu B\n",
                (unsigned long)(SD.totalBytes() - SD.usedBytes()));

  esp_reset_reason_t rstReason = esp_reset_reason();
  int repaired = 0, stubsRemoved = 0;
  int pendingFiles = repairUnclosedWavsAtBoot(&repaired, &stubsRemoved);

  prefs.begin("brain2", false);
  chunkSeq = prefs.getUInt("seq", 0);
  Serial.printf("# boot reset=%s(%d) seq=%lu pending=%d repaired=%d stubs_removed=%d (hold BTN 5s to wipe)\n",
                resetReasonName(rstReason), (int)rstReason, (unsigned long)chunkSeq,
                pendingFiles, repaired, stubsRemoved);

  // Clock before recording, so the very first chunk carries real time of day.
  if (connectWifi(20000)) {
    char bootMsg[96];
    snprintf(bootMsg, sizeof(bootMsg), "BOOT reset=%s seq=%lu pending=%d repaired=%d",
             resetReasonName(rstReason), (unsigned long)chunkSeq, pendingFiles, repaired);
    sendPhoneLog(bootMsg);
    int64_t ms = fetchPhoneEpochMs();
    if (ms) { applyClock(ms); Serial.printf("# clock from phone: %lld\n", (long long)ms); }
    else    Serial.println("# clock fetch failed, will retry while recording");
  } else {
    Serial.println("# Wi-Fi connect failed, recording anyway (timestamps unknown)");
  }

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_STEREO, I2S_STD_SLOT_BOTH)) {
    Serial.println("# HALT: I2S init failed");
    while (1) { led(PIN_R, true); delay(500); led(PIN_R, false); delay(500); }
  }

  size_t pcmBytes = PCM_RING_BYTES;
  if (psramFound()) pcmStore = (uint8_t*)ps_malloc(pcmBytes + 1);
  if (!pcmStore) { pcmBytes = 128 * 1024; pcmStore = (uint8_t*)malloc(pcmBytes + 1); }
  pcmRing = xStreamBufferCreateStatic(pcmBytes, PCM_TRIGGER, pcmStore, &pcmSB);

  xTaskCreatePinnedToCore(writerTask, "wrt", 12288, nullptr, 1, nullptr, 0);

  Serial.printf("# recording: %u B per file (exactly %u s)\n",
                (unsigned)CHUNK_BYTES, (unsigned)CHUNK_SECONDS);
  blinkReady();
  Serial.println("# READY (2 green blinks) - speak freely, chunks ship automatically");
}

void loop() {
  int32_t raw[256];
  size_t n = i2s.readBytes((char*)raw, sizeof(raw)) / 4;

  size_t i = 0;
  if (haveCarry) {
    if (n > 0) { feedSample(carryWord, raw[0]); i = 1; }
    haveCarry = false;
  }
  for (; i + 1 < n; i += 2) feedSample(raw[i], raw[i + 1]);
  if (i < n) { carryWord = raw[i]; haveCarry = true; }

  // NOTE: no network calls here. This runs on Core 1 and any blocking call would
  // stall I2S capture. WiFi reconnect, clock sync and uploads all live in the
  // Core 0 writer task.

  // Physical button (PIN_BTN, active LOW):
  //   - short press (< 5 s, triggered on release) toggles Pause / Resume
  //   - long hold (>= 5 s) wipes the SD card clean and blinks 5 red indications
  static bool btnDebouncedLow = false;
  static bool btnRawLast = false;
  static unsigned long btnRawChangeMs = 0;
  static unsigned long btnPressStartMs = 0;
  static bool btnWipeFired = false;

  bool rawLow = (digitalRead(PIN_BTN) == LOW);
  if (rawLow != btnRawLast) {
    btnRawLast = rawLow;
    btnRawChangeMs = millis();
  }
  if ((millis() - btnRawChangeMs) > 50 && rawLow != btnDebouncedLow) {
    btnDebouncedLow = rawLow;
    if (btnDebouncedLow) {
      btnPressStartMs = millis();
      btnWipeFired = false;
    } else {
      if (!btnWipeFired) {
        recordingPaused = !recordingPaused;
        pauseStateChanged = true;
      }
    }
  }
  if (btnDebouncedLow && !btnWipeFired && (millis() - btnPressStartMs) >= 5000UL) {
    btnWipeFired = true;
    wipeCardRequested = true;
  }

  pollSerial();
}
