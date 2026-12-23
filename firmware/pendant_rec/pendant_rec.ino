// Brain2 v2 — pendant recorder (DOIT ESP32-S3 N8R2 + INMP441 + SPI SD module)
// Stage A: I2S mic 16 kHz/16-bit/mono -> WAV files on SD.
// Stage B: silence-gap chunking — close file after SILENCE_SEC of quiet,
//   open a new one on next sound (one file per conversation turn cluster).
// Stage C (flag-gated): WiFi POST each closed file to the laptop receiver.
// Libraries: none beyond the ESP32 core (ESP_I2S + SD + SPI + WiFi/HTTPClient).
//
// Wiring — mic: VDD->3V3 (never 5V), GND->GND, SD->GPIO16, WS->GPIO17,
//   SCK->GPIO18, L/R->GND.
// Wiring — SD module: VCC->5V (USB present on bench; regulator on module),
//   GND->GND, SCK->GPIO12, MISO->GPIO13, MOSI->GPIO11, CS->GPIO10.
// SD card: FAT32 (reformat if exFAT — ESP32 SD lib needs FAT).

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include "ESP_I2S.h"
#include <esp32-hal-psram.h> // ps_malloc / psramFound for the pre-buffer ring

// ---- mic (I2S) ----
static const int I2S_SCK = 18;
static const int I2S_WS = 17;
static const int I2S_SD = 16;
static const int RATE = 16000;
I2SClass i2s;

// ---- SD (SPI, explicit pins — no reliance on defaults) ----
static const int SD_SCK = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS = 10;
SPIClass sdSPI(FSPI);

// ---- chunking policy (Stage B): hysteresis + leaky-bucket close ----
// ENTER: RMS above HIGH for ENTER_WIN consecutive windows (rejects spikes).
// EXIT: quiet windows ACCUMULATE credit, loud windows drain it at 2x; close
//   at SILENCE_SEC of credit. An isolated spike delays closing by ~its own
//   length instead of resetting an all-or-nothing clock (the old stuck-open
//   failure). Short/blip files under MIN_FILE_SEC are deleted, never uploaded.
static const float SILENCE_SEC = 5.0;
static const float MAXFILE_SEC = 600.0;   // force-rotate at 10 min (bounds size)
static const int WIN_SAMPLES = 1600;      // 100 ms RMS windows (reference)
static const int ENTER_WIN = 3;           // ~300 ms of solid sound to open
static const float LOW_RATIO = 0.5;       // close-threshold as fraction of open
static const float MIN_FILE_SEC = 1.5;    // shorter files are discarded
static const unsigned long MIN_BYTES = (unsigned long)(16000 * 2 * 1.5);
static int aboveCount = 0;
// Leaky bucket: quiet windows ACCUMULATE credit, loud windows drain it at 2x.
// An isolated spike then only delays closing by ~its own length instead of
// resetting a 5 s all-or-nothing clock (the old "stuck open" failure).
static unsigned long quietAccumMs = 0;
static unsigned long lastVadMs = 0;

// ---- record chain (Stage A): biquad high-pass, then fixed gain ----
// HPF at 100 Hz kills rumble, handling thumps, and 50 Hz mains hum in one
// shot (voice fundamentals start ~85 Hz; nothing useful lives below 100 Hz
// for transcription). INMP441 and the S3 I2S block have no built-in filters,
// so this is the filter.
static const float REC_GAIN = 4.0; // lower to 2.0 if loud claps crackle
static float hpfB0, hpfB1, hpfB2, hpfA1, hpfA2; // computed in setup
static float hpfX1 = 0, hpfX2 = 0, hpfY1 = 0, hpfY2 = 0;
static unsigned long clipCount = 0;
static unsigned long writeErr = 0;

static void hpfInit() { // Butterworth (Q=0.7071) high-pass, fc=100 Hz @16 kHz
  const float fc = 100.0, fs = 16000.0, Q = 0.7071;
  float w0 = 2.0 * PI * fc / fs;
  float c = cosf(w0), s = sinf(w0), al = s / (2.0 * Q);
  float a0 = 1.0 + al;
  hpfB0 = (1.0 + c) / 2.0 / a0;
  hpfB1 = -(1.0 + c) / a0;
  hpfB2 = (1.0 + c) / 2.0 / a0;
  hpfA1 = -2.0 * c / a0;
  hpfA2 = (1.0 - al) / a0;
}

// One filtered sample (biquad state). Shared by calibration, detection,
// and recording so all three hear the same signal.
static double filtOne(double x) {
  double y = hpfB0 * x + hpfB1 * hpfX1 + hpfB2 * hpfX2
           - hpfA1 * hpfY1 - hpfA2 * hpfY2;
  hpfX2 = hpfX1;
  hpfX1 = x;
  hpfY2 = hpfY1;
  hpfY1 = y;
  return y;
}

// ---- pre-buffer (never lose the first words) ----
// Always records the last PREBUFFER_SEC into a PSRAM ring, even while idle.
// On file open, the ring drains oldest-first ahead of live audio, so the
// ~300 ms ENTER gate + reaction time cost nothing. 3 s x 16 kHz x 2 B = 96 KB,
// trivial for the N8R2's 2 MB PSRAM (Tools: PSRAM must be Enabled).
static const float PREBUFFER_SEC = 3.0;
static const size_t RING_N = (size_t)(16000 * 3.0);
static int16_t *preBuf = nullptr;
static size_t preIdx = 0, preCount = 0;

// ---- upload (Stage C) — set to 1 only after A+B verified ----
#define UPLOAD_ENABLED 1
#if UPLOAD_ENABLED
#include <WiFi.h>
#include <HTTPClient.h>
#include "secrets.h" // #define WIFI_SSID, WIFI_PASS, SERVER_URL ("http://<laptop-ip>:8000/upload")
#else
#include <WiFi.h> // only for WiFi.mode(WIFI_OFF): radio fully off in field
#endif

// ---- field controls: button pause + recording LED (privacy signal) ----
// Button GPIO7 -> GND (INPUT_PULLUP). Hold >1 s toggles paused (VAD halted,
// file closed, LED off). Red LED GPIO14, common-anode: LOW = on.
static const int PIN_BTN = 7;
static const int PIN_LED_R = 14;
static bool paused = false;
static unsigned long holdStartMs = 0;
static bool holdFired = false;

// ---- WAV writer ----
struct WavHeader {
  char riff[4] = {'R', 'I', 'F', 'F'};
  uint32_t flen = 0;
  char wave[4] = {'W', 'A', 'V', 'E'};
  char fmt[4] = {'f', 'm', 't', ' '};
  uint32_t fmtlen = 16;
  uint16_t fmttag = 1;
  uint16_t ch = 1;
  uint32_t rate = RATE;
  uint32_t bytesec = RATE * 2;
  uint16_t align = 2;
  uint16_t bits = 16;
  char data[4] = {'d', 'a', 't', 'a'};
  uint32_t datalen = 0;
};

File wav;
uint32_t wavDataLen = 0;
uint32_t wavStartMs = 0;
uint32_t lastFlushMs = 0;
uint32_t lastBeatMs = 0;
char wavName[32] = {0};
bool recOpen = false;
float silenceThresh = 0.002;
unsigned long quietSince = 0;

static int nextIndex() {
  int best = 0;
  File root = SD.open("/");
  if (!root) return 1;
  for (File f = root.openNextFile(); f; f = root.openNextFile()) {
    const char *n = f.name();
    if (n[0] == 'P' && n[1] == 'N' && n[2] == 'D' && n[3] == '_') {
      int v = atoi(n + 4);
      if (v > best) best = v;
    }
    f.close();
  }
  root.close();
  return best + 1;
}
static int fileSeq = 0;

#if UPLOAD_ENABLED
static char pendingUpload[32] = {0}; // one queued file; uploaded when idle
static unsigned long lastUploadAttemptMs = 0;
static const unsigned long UPLOAD_RETRY_MS = 30000; // refused/dead server: wait before retrying

static bool uploadFile(const char *path) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("# upload: wifi down, keeping file on SD");
    return false;
  }
  File f = SD.open(path, FILE_READ);
  if (!f) {
    Serial.println("# upload: cannot open file, dropping from queue");
    return true; // nothing to retry
  }
  HTTPClient http;
  http.setTimeout(10000); // never hang forever: fail loudly in 10 s instead
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "application/octet-stream");
  http.addHeader("X-Filename", path + 1); // strip leading '/'
  Serial.print("# upload begin ");
  Serial.print(path);
  Serial.print(" (");
  Serial.print((unsigned long)f.size());
  Serial.println(" bytes) ...");
  int code = http.sendRequest("POST", &f, f.size());
  Serial.print("# upload done ");
  Serial.print(path);
  Serial.print(" -> ");
  Serial.print(code);
  if (code < 0) {
    Serial.print(" (");
    Serial.print(http.errorToString(code));
    Serial.print(")");
  }
  Serial.println();
  http.end();
  f.close();
  { // drop the stale DMA burst accumulated during the blocking upload
    int32_t drain[64];
    i2s.readBytes((char *)drain, sizeof(drain));
  }
  if (code == 200) {
    SD.remove(path); // server owns it now
    return true;
  }
  Serial.println("# upload: kept on SD, will retry when idle");
  return false;
}
#endif

static void openRec() {
  // Name carries evidence: index (unique per card) + start ms since boot.
  // Duration derives from size (bytes/32000 = seconds). Wall clock mapping
  // arrives with the upload/server stage (sidecar file, later).
  snprintf(wavName, sizeof(wavName), "/PND_%04d_%lu.wav", fileSeq++, millis());
  wav = SD.open(wavName, FILE_WRITE);
  if (!wav) {
    Serial.println("# ERROR: cannot create file — SD full or write-protected?");
    while (1) { delay(1000); Serial.println("# halted: sd write"); }
  }
  WavHeader h;
  wav.write((uint8_t *)&h, sizeof(h));
  size_t dumped = 0;
  if (preBuf && preCount > 0) {
    // Drain ring oldest-first in 512 B blocks (single byte writes are slow).
    size_t start = (preCount < RING_N) ? 0 : preIdx;
    int16_t blk[256];
    size_t bi = 0;
    for (size_t k = 0; k < preCount; k++) {
      blk[bi++] = preBuf[(start + k) % RING_N];
      if (bi == 256) {
        wav.write((uint8_t *)blk, sizeof(blk));
        bi = 0;
      }
    }
    if (bi) wav.write((uint8_t *)blk, bi * 2);
    dumped = preCount;
  }
  wavDataLen = dumped * 2;
  wavStartMs = millis();
  lastFlushMs = wavStartMs;
  clipCount = 0;
  writeErr = 0;
  quietSince = millis();
  quietAccumMs = 0;
  recOpen = true;
  Serial.print("# rec open ");
  Serial.print(wavName);
  Serial.print(" (+");
  Serial.print(dumped / 16000);
  Serial.println("s prebuffered)");
}


static void closeRec() {
  if (!recOpen) return;
  recOpen = false;
  if (wavDataLen < MIN_BYTES) {
    // Blip file (noise spike, 0-byte): delete, never upload, never mention again.
    wav.close();
    SD.remove(wavName);
    Serial.print("# rec discarded ");
    Serial.print(wavName);
    Serial.print(" (only ");
    Serial.print(wavDataLen);
    Serial.println(" bytes)");
    return;
  }
  uint32_t flen = 36 + wavDataLen;
  wav.seek(4);
  wav.write((uint8_t *)&flen, 4);
  wav.seek(40);
  wav.write((uint8_t *)&wavDataLen, 4);
  wav.close();
  unsigned long durMs = millis() - wavStartMs;
  Serial.print("# rec closed ");
  Serial.print(wavName);
  Serial.print(" dur=");
  Serial.print(durMs / 1000);
  Serial.print("s data=");
  Serial.print(wavDataLen);
  Serial.print(" bytes clips=");
  Serial.print(clipCount);
  Serial.print(" werr=");
  Serial.println(writeErr);
#if UPLOAD_ENABLED
  // Queue for upload — sent when the mic is idle so recording never stalls.
  strncpy(pendingUpload, wavName, sizeof(pendingUpload) - 1);
  Serial.print("# queued for upload ");
  Serial.println(pendingUpload);
#endif
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# brain2v2 pendant_rec — INMP441 16kHz/16b/mono -> SD WAV");
  hpfInit();
  if (psramFound()) preBuf = (int16_t *)ps_malloc(RING_N * sizeof(int16_t));
  Serial.print("# prebuffer: ");
  if (preBuf) {
    Serial.print(PREBUFFER_SEC, 1);
    Serial.println("s ring in PSRAM ok (first words are safe)");
  } else {
    Serial.println("PSRAM unavailable — recording WITHOUT prebuffer (set Tools > PSRAM: Enabled, re-upload)");
  }

  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  if (!SD.begin(SD_CS, sdSPI, 4000000)) {
    Serial.println("# ERROR: SD mount failed — check SCK->12, MISO->13, MOSI->11, CS->10, VCC->5V-OUT pad, card FAT32.");
    while (1) { delay(1000); Serial.println("# halted: no SD"); }
  }
  Serial.println("# ok: SD mounted.");

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("# ERROR: I2S init failed — recheck SD->16, WS->17, SCK->18, L/R->GND.");
    while (1) { delay(1000); Serial.println("# halted: i2s init"); }
  }

#if UPLOAD_ENABLED
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("# wifi connecting");
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) {
    delay(500);
    Serial.print(".");
  }
  Serial.println(WiFi.status() == WL_CONNECTED ? " ok" : " FAILED (records to SD anyway)");
  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("# wifi rssi=");
    Serial.print(WiFi.RSSI());
    Serial.print(" ip=");
    Serial.println(WiFi.localIP());
  }
#endif

  // Ambient calibration: 2 s room tone through the SAME filter the detector
  // and recorder use, so the threshold means filtered-room energy. Detection
  // on raw rumble was holding files open in merely buzzy rooms.
  // Calibrate in the room you will record in.
  hpfX1 = hpfX2 = hpfY1 = hpfY2 = 0;
  int32_t cal[256];
  double sum = 0;
  long cnt = 0;
  unsigned long t1 = millis();
  while (millis() - t1 < 2000) {
    size_t n = i2s.readBytes((char *)cal, sizeof(cal)) / 4;
    for (size_t i = 0; i < n; i++) {
      double s = filtOne((cal[i] >> 16) / 32768.0);
      sum += s * s;
      cnt++;
    }
  }
  double floorRms = sqrt(sum / cnt);
  silenceThresh = min(max(floorRms * 3.0, 0.002), 0.5);
  Serial.print("# ambient floor=");
  Serial.print(floorRms, 6);
  Serial.print(" silence threshold=");
  Serial.println(silenceThresh, 6);

  fileSeq = nextIndex();
  lastVadMs = millis();
  lastBeatMs = millis();
#if !UPLOAD_ENABLED
  WiFi.mode(WIFI_OFF); // field: radio fully off, no connect attempts
#endif
  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_LED_R, OUTPUT);
  digitalWrite(PIN_LED_R, HIGH); // off (common-anode: LOW = on)
  Serial.println("# field controls: hold button >1s = pause/resume, red LED = REC.");
  Serial.println("# idle: silent, waiting for sound (no boot recording).");
}

void loop() {
  int32_t buf[256];
  size_t n = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
  unsigned long now = millis();
  if (n == 0) { lastVadMs = now; return; }

  double sum = 0;
  int16_t pcm[256];
  for (size_t i = 0; i < n; i++) {
    double raw = (buf[i] >> 16) / 32768.0;
    double y = filtOne(raw); // one path: detection AND recording hear this
    sum += y * y;
    double g = y * REC_GAIN;
    if (g > 1.0) { g = 1.0; clipCount++; }
    else if (g < -1.0) { g = -1.0; clipCount++; }
    pcm[i] = (int16_t)(g * 32767.0);
    if (preBuf) { // ring always runs, even while idle
      preBuf[preIdx] = pcm[i];
      if (++preIdx >= RING_N) preIdx = 0;
      if (preCount < RING_N) preCount++;
    }
  }
  if (recOpen) {
    if (wav.write((uint8_t *)pcm, n * 2) != n * 2) writeErr++;
    wavDataLen += n * 2;
    if (now - lastFlushMs > 5000) { // crash safety: file stays valid if power dies
      wav.flush();
      lastFlushMs = now;
    }
  }
  double rms = sqrt(sum / n);
  float lowThresh = silenceThresh * (float)LOW_RATIO;

  // Button: hold >1 s toggles paused (closes an open file first).
  if (digitalRead(PIN_BTN) == LOW) {
    if (holdStartMs == 0) holdStartMs = now;
    else if (!holdFired && now - holdStartMs > 1000) {
      holdFired = true;
      paused = !paused;
      if (paused && recOpen) closeRec();
      Serial.println(paused ? "# PAUSED — press-hold to resume" : "# RESUMED");
    }
  } else { holdStartMs = 0; holdFired = false; }

  if (!paused && !recOpen) {
    // ENTER needs ENTER_WIN consecutive loud windows: spikes don't open files.
    if (rms >= silenceThresh) {
      if (++aboveCount >= ENTER_WIN) { openRec(); aboveCount = 0; }
    } else aboveCount = 0;
  } else if (!paused && rms >= lowThresh) {
    quietSince = now; // hangover marker (kept for the log line)
    unsigned long dt = now - lastVadMs;
    quietAccumMs = (quietAccumMs > 2 * dt) ? quietAccumMs - 2 * dt : 0;
    if (now - wavStartMs > (unsigned long)(MAXFILE_SEC * 1000)) {
      closeRec(); // 10-min safety rotate (kept files are always >> MIN_BYTES)
      openRec();
    }
  } else {
    quietAccumMs += (now - lastVadMs);
    if (quietAccumMs > (unsigned long)(SILENCE_SEC * 1000)) {
      closeRec(); // enough accumulated quiet: conversation chunk done
    }
  }
  lastVadMs = now;
  digitalWrite(PIN_LED_R, (recOpen && !paused) ? LOW : HIGH); // red = REC

#if UPLOAD_ENABLED
  // Upload only while idle: recording never stalls for the network, and the
  // SD is never read (upload) and written (record) at the same time.
  // Failed servers back off (UPLOAD_RETRY_MS) instead of spamming retries.
  if (!recOpen && pendingUpload[0] && now - lastUploadAttemptMs > UPLOAD_RETRY_MS) {
    lastUploadAttemptMs = now;
    if (uploadFile(pendingUpload)) pendingUpload[0] = 0;
  }
#endif

  if (now - lastBeatMs > 5000) { // heartbeat: proves the loop is alive
    lastBeatMs = now;            // (silence = hang location is above this line)
    Serial.print("# stat ");
    if (recOpen) {
      Serial.print("REC ");
      Serial.print(wavName);
    } else if (paused) {
      Serial.print("PAUSED -");
    } else {
      Serial.print("idle -");
    }
    Serial.print(" rms=");
    Serial.print(rms, 6);
    Serial.print(" thr=");
    Serial.print(silenceThresh, 6);
    Serial.print(" quiet=");
    Serial.print(quietAccumMs / 1000);
    Serial.print("s bytes=");
    Serial.println(recOpen ? wavDataLen : 0);
  }
}
