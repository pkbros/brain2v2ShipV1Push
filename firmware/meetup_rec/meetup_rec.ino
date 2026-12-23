// Brain2 v2 — meetup field recorder (DOIT ESP32-S3 N8R2)
// Fork of pendant_rec (VAD chunking, prebuffer, WAV, upload-queue all kept).
// ADDS for the meetup: BLE wall-time sync (phone writes epoch hourly),
// double-press pause / hold force-record gestures, full LED state machine,
// mode-aware filenames (PND_ auto / FRC_ forced) + per-file sidecar JSON.
// UPLOAD stays flag-gated (default 0 = offline field build).
//
// Wiring: identical to pendant_rec (mic 16/17/18, SD 12/13/11/10, button 7,
// RGB common-anode: R14/G15/B9). BLE contract: see phone_app_spec.md.

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include "ESP_I2S.h"
#include <esp32-hal-psram.h> // ps_malloc / psramFound for the pre-buffer ring
#include <Preferences.h>     // NVS: persist wall-time anchor across reboots
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>

// ---- mic (I2S) ----
static const int I2S_SCK = 18;
static const int I2S_WS = 17;
static const int I2S_SD = 16;
static const int RATE = 16000;
I2SClass i2s;

// ---- SD (SPI) ----
static const int SD_SCK = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS = 10;
SPIClass sdSPI(FSPI);

// ---- capture mode ----
// Field trial 2026-10-06 verdict: VAD-gating KILLED as default. In a loud
// venue it captured ~2 min across the event as 3-9 s transient fragments
// (see TRACKER forensics) — adaptive floors eat any loud room. Storage costs
// ~115 MB/hr and the mic/CPU sample continuously anyway, so gating buys
// almost nothing and risks everything. Filtering moves to Gemini post-pass.
// VAD-gated mode kept behind the flag for quiet-room power saving only.
#define CONTINUOUS_MODE 1
static const unsigned long CONT_FILE_MS = 300000;   // 5-min rotate
static const unsigned long CONT_SILENCE_MS = 30000; // 30 s quiet closes
// ---- chunking policy (VAD-gated mode; used when CONTINUOUS_MODE is 0) ----
// Vote machine: 96 ms windows (1536 samples) vote speech/no-speech; ENTER
// needs 2 consecutive votes (~200 ms); close accrues 96 ms per quiet vote,
// drains 192 ms per loud vote, closes at 5000 ms. Blip-discard unchanged.
static const float MAXFILE_SEC = 600.0;
static const int VOTE_N = 1536;       // 96 ms vote windows (6 x 256 chunks)
static const int ENTER_WIN = 2;       // 2 votes to open (spikes can't)
static const int QUIET_CLOSE_MS = 5000;
static const float MIN_FILE_SEC = 1.5;
static const unsigned long MIN_BYTES = (unsigned long)(16000 * 2 * 1.5);
static int aboveCount = 0;
static unsigned long quietAccumMs = 0;

// ---- sub-band voice detector (WebRTC-front-end philosophy) ----
// Broadband RMS cannot tell fan (low-band only) from voice (multi-band), so
// each of 3 bands tracks its OWN noise floor with asymmetric drift, and a
// window votes speech only if >=2 bands exceed 2x their floors AND the
// zero-crossing rate looks voiced-ish (rejects thumps/pure tones). This is
// the front half of WebRTC VAD's idea (per-band adaptive noise + vote);
// its GMM backend is deliberately NOT ported (phase 2 if this underperforms).
// Bands: 100-500 / 500-2000 / 2000-4000 Hz (RBJ bandpass, 0 dB peak gain).
static const float BAND_FLO[3] = {100.0, 500.0, 2000.0};
static const float BAND_FHI[3] = {500.0, 2000.0, 4000.0};
static const float VOTE_RATIO = 2.0;   // band must exceed 2x its own floor
static const int VOTE_MIN_BANDS = 2;
static const float ZCR_MIN = 0.015;    // below this: thump/tone/DC, not voice
static const double BAND_FLOOR_MIN = 0.0005;
static float bpB0[3], bpB1[3], bpB2[3], bpA1[3], bpA2[3];
static float bpX1[3] = {0, 0, 0}, bpX2[3] = {0, 0, 0};
static float bpY1[3] = {0, 0, 0}, bpY2[3] = {0, 0, 0};
static double bandFloor[3] = {0.002, 0.002, 0.002};
static double bandSum[3] = {0, 0, 0};
static double bandE[3] = {0, 0, 0};   // last evaluated window (heartbeat)
static unsigned long fileVotes = 0;   // vote windows inside current file
static unsigned long fileSpeech = 0;  // ...of which voted speech
static long voteAcc = 0;              // samples in current vote window
static long zcCnt = 0;
static int lastSign = 0;
static int lastVote = 0;

static void bpInit() {
  const float fs = 16000.0;
  for (int b = 0; b < 3; b++) {
    float f0 = sqrtf(BAND_FLO[b] * BAND_FHI[b]);
    float Q = f0 / (BAND_FHI[b] - BAND_FLO[b]);
    float w0 = 2.0 * PI * f0 / fs;
    float c = cosf(w0), s = sinf(w0), al = s / (2.0 * Q);
    float a0 = 1.0 + al;
    bpB0[b] = al / a0;
    bpB1[b] = 0;
    bpB2[b] = -al / a0;
    bpA1[b] = -2.0 * c / a0;
    bpA2[b] = (1.0 - al) / a0;
  }
}

static inline double bpOne(int b, double x) {
  double y = bpB0[b] * x + bpB1[b] * bpX1[b] + bpB2[b] * bpX2[b]
           - bpA1[b] * bpY1[b] - bpA2[b] * bpY2[b];
  bpX2[b] = bpX1[b];
  bpX1[b] = x;
  bpY2[b] = bpY1[b];
  bpY1[b] = y;
  return y;
}

// ---- record chain: biquad HPF 100 Hz + fixed gain ----
static const float REC_GAIN = 4.0;
static float hpfB0, hpfB1, hpfB2, hpfA1, hpfA2;
static float hpfX1 = 0, hpfX2 = 0, hpfY1 = 0, hpfY2 = 0;
static unsigned long clipCount = 0;
static unsigned long writeErr = 0;

static void hpfInit() {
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

static double filtOne(double x) {
  double y = hpfB0 * x + hpfB1 * hpfX1 + hpfB2 * hpfX2
           - hpfA1 * hpfY1 - hpfA2 * hpfY2;
  hpfX2 = hpfX1;
  hpfX1 = x;
  hpfY2 = hpfY1;
  hpfY1 = y;
  return y;
}

// ---- pre-buffer ring (PSRAM) ----
static const float PREBUFFER_SEC = 3.0;
static const size_t RING_N = (size_t)(16000 * 3.0);
static int16_t *preBuf = nullptr;
static size_t preIdx = 0, preCount = 0;

// ---- upload (flag-gated; meetup default OFF) ----
#define UPLOAD_ENABLED 0
#if UPLOAD_ENABLED
#include <WiFi.h>
#include <HTTPClient.h>
#include "secrets.h"
#else
#include <WiFi.h>
#endif

// ---- BLE wall-time sync (contract: phone_app_spec.md) ----
#define BLE_DEVICE_NAME "Brain2-Pendant"
#define UUID_SERVICE "7d3a0001-8b9c-4d2e-a1f3-5c6d7e8f90a1"
#define UUID_EPOCH   "7d3a0002-8b9c-4d2e-a1f3-5c6d7e8f90a2"
#define UUID_STATUS  "7d3a0003-8b9c-4d2e-a1f3-5c6d7e8f90a3"
static const uint64_t EPOCH_MIN_MS = 1735689600000ULL; // 2025-01-01
static const uint64_t EPOCH_MAX_MS = 2051222400000ULL; // 2035-01-01

static bool hasTime = false;
static uint64_t timeEpochMs = 0;
static unsigned long timeAnchorMs = 0;
static bool bleConnected = false;
static bool everConnected = false;
static unsigned long bootMs = 0;
static BLECharacteristic *statusChar = nullptr;
// Deferred epoch write: BLE callbacks must NEVER touch SD/Serial/LED
// (they run on the NimBLE host task — that wedged the watchdog).
static bool pendingEpoch = false;
static uint8_t pendingBytes[8] = {0, 0, 0, 0, 0, 0, 0, 0};
// Cached file count for the status read (SD scans stay in loop context).
static int cachedFiles = 0;
static Preferences timePrefs;
static bool timePrefsOpen = false;

static uint64_t wallNowMs() {
  if (!hasTime) return 0;
  return timeEpochMs + (millis() - timeAnchorMs);
}

// Persist wall time so a watchdog reboot loses only the downtime, not the
// whole epoch anchor (phone re-syncs hourly anyway and corrects the rest).
static void timePersist() {
  if (!hasTime || !timePrefsOpen) return;
  uint64_t w = wallNowMs();
  timePrefs.putBytes("wall", &w, sizeof(w));
}

// ---- modes, gestures, LEDs ----
static const int PIN_BTN = 7;
static const int PIN_R = 14; // common-anode RGB: LOW = on
static const int PIN_G = 15;
static const int PIN_B = 9;
static bool paused = false;      // beats everything: recording dead
static bool forcedMode = false;  // beats VAD: records until toggled off
static bool curForced = false;   // this file is a forced file (FRC_ prefix)
static unsigned long pressStartMs = 0;
static bool pressActive = false;
static bool holdFired = false;
static unsigned long lastTapMs = 0;
static const unsigned long DOUBLE_MS = 400;
static const unsigned long HOLD_MS = 1000;

// LED one-shots: color pins + blink count, then back to base state.
static bool oneShot = false;
static int onePins[3] = {0, 0, 0};
static int oneTotal = 0, oneDone = 0;
static bool oneOn = false;
static unsigned long oneNextMs = 0;
static const unsigned long ONESHOT_STEP_MS = 100; // brisk blinks, low distraction

static void ledStartOneshot(int p1, int p2, int p3, int blinks) {
  onePins[0] = p1;
  onePins[1] = p2;
  onePins[2] = p3;
  oneTotal = blinks * 2;
  oneDone = 0;
  oneOn = false;
  oneNextMs = millis();
  oneShot = true;
}

static void ledAllOff() {
  digitalWrite(PIN_R, HIGH);
  digitalWrite(PIN_G, HIGH);
  digitalWrite(PIN_B, HIGH);
}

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
uint64_t wavWallStartMs = 0; // full epoch millis: MUST be 64-bit (1.7e12!)
bool wavWallValid = false;
uint32_t lastFlushMs = 0;
uint32_t lastBeatMs = 0;
char wavName[32] = {0};
bool recOpen = false;

static int fileCount(const char *pfx) {
  int n = 0;
  File root = SD.open("/");
  if (!root) return 0;
  for (File f = root.openNextFile(); f; f = root.openNextFile()) {
    const char *nm = f.name();
    if (nm[0] == pfx[0] && nm[1] == pfx[1] && nm[2] == pfx[2] && nm[3] == '_') n++;
    f.close();
  }
  root.close();
  return n;
}

static int nextIndex() {
  int best = 0;
  File root = SD.open("/");
  if (!root) return 1;
  for (File f = root.openNextFile(); f; f = root.openNextFile()) {
    const char *n = f.name();
    bool ours = ((n[0] == 'P' && n[1] == 'N' && n[2] == 'D' && n[3] == '_') ||
                 (n[0] == 'F' && n[1] == 'R' && n[2] == 'C' && n[3] == '_'));
    if (ours) {
      int v = atoi(n + 4); // stops at the next '_' either way
      if (v > best) best = v;
    }
    f.close();
  }
  root.close();
  return best + 1;
}
static int fileSeq = 0;

#if UPLOAD_ENABLED
static char pendingUpload[32] = {0};
static unsigned long lastUploadAttemptMs = 0;
static const unsigned long UPLOAD_RETRY_MS = 30000;

static bool uploadFile(const char *path) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("# upload: wifi down, keeping file on SD");
    return false;
  }
  File f = SD.open(path, FILE_READ);
  if (!f) {
    Serial.println("# upload: cannot open file, dropping from queue");
    return true;
  }
  HTTPClient http;
  http.setTimeout(10000);
  http.begin(SERVER_URL);
  http.addHeader("Content-Type", "application/octet-stream");
  http.addHeader("X-Filename", path + 1);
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
  {
    int32_t drain[64];
    i2s.readBytes((char *)drain, sizeof(drain));
  }
  if (code == 200) {
    SD.remove(path); // server owns it now
    if (cachedFiles > 0) cachedFiles--;
    return true;
  }
  Serial.println("# upload: kept on SD, will retry when idle");
  return false;
}
#endif

static void writeSidecar(const char *wavPath, const char *mode,
                         bool wallValid, uint64_t wallMs,
                         unsigned long durMs) {
  char spath[32];
  strncpy(spath, wavPath, sizeof(spath) - 1);
  char *dot = strrchr(spath, '.');
  if (dot) strcpy(dot, ".json");
  else return;
  File sf = SD.open(spath, FILE_WRITE);
  if (!sf) {
    Serial.println("# sidecar: write failed");
    return;
  }
  char buf[224];
  char wallbuf[24];
  if (wallValid) snprintf(wallbuf, sizeof(wallbuf), "%llu", (unsigned long long)wallMs);
  else strcpy(wallbuf, "null");
  double speechFrac = fileVotes > 0 ? (double)fileSpeech / fileVotes : 0;
  unsigned long speechPct = (unsigned long)(speechFrac * 100.0);
  snprintf(buf, sizeof(buf),
           "{\"file\":\"%s\",\"mode\":\"%s\",\"wall_start_ms\":%s,"
           "\"dur_s\":%lu,\"bytes\":%lu,\"clips\":%lu,\"speech_pct\":%lu}",
           wavPath + 1, mode, wallbuf,
           durMs / 1000, wavDataLen, clipCount, speechPct);
  sf.print(buf);
  sf.close();
  Serial.print("# sidecar ");
  Serial.println(spath);
}

static void openRec(bool forced) {
  curForced = forced;
  const char *pfx = forced ? "FRC" : "PND";
  snprintf(wavName, sizeof(wavName), "/%s_%04d_%lu.wav", pfx, fileSeq++, millis());
  wav = SD.open(wavName, FILE_WRITE);
  if (!wav) {
    Serial.println("# ERROR: cannot create file — SD full or write-protected?");
    while (1) { delay(1000); Serial.println("# halted: sd write"); }
  }
  WavHeader h;
  wav.write((uint8_t *)&h, sizeof(h));
  size_t dumped = 0;
  if (preBuf && preCount > 0) {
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
  wavWallValid = hasTime;
  wavWallStartMs = wallNowMs();
  lastFlushMs = wavStartMs;
  clipCount = 0;
  writeErr = 0;
  fileVotes = 0;
  fileSpeech = 0;
  quietAccumMs = 0;
  recOpen = true;
  Serial.print("# rec open ");
  Serial.print(wavName);
  Serial.print(forced ? " [FORCED] (+" : " (+");
  Serial.print(dumped / 16000);
  Serial.println("s prebuffered)");
  ledStartOneshot(PIN_R, 0, 0, 2); // record-start: double red blink, then dark
}

static void closeRec() {
  if (!recOpen) return;
  recOpen = false;
  unsigned long durMs = millis() - wavStartMs;
  if (wavDataLen < MIN_BYTES) {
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
  cachedFiles++; // kept file landed: status reads stay exact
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
  ledStartOneshot(PIN_R, 0, 0, 2); // record-stop: double red blink, then dark
  writeSidecar(wavName, curForced ? "forced" : "auto",
               wavWallValid, wavWallStartMs, durMs);
  timePersist(); // checkpoint wall time: a reboot loses only the downtime
#if UPLOAD_ENABLED
  strncpy(pendingUpload, wavName, sizeof(pendingUpload) - 1);
  Serial.print("# queued for upload ");
  Serial.println(pendingUpload);
#endif
}

// ---- mode toggles (precedence: paused beats everything) ----
static void setPaused(bool p) {
  if (p == paused) return;
  paused = p;
  if (paused && recOpen) closeRec();
  if (paused && forcedMode) forcedMode = false;
  Serial.println(paused ? "# PAUSED — press-hold to resume" : "# RESUMED");
  if (paused) ledStartOneshot(PIN_R, 0, 0, 3);   // red x3
  else ledStartOneshot(PIN_G, 0, 0, 3);          // green x3
}

static void setForced(bool f) {
  if (paused) return; // paused beats force: hold while paused resumes instead
  if (f == forcedMode) return;
  forcedMode = f;
  if (forcedMode) {
    if (recOpen && !curForced) closeRec(); // auto file open: re-cut as forced
    if (!recOpen) openRec(true);
    Serial.println("# FORCED record on (blue blink) — hold again to stop");
  } else {
    if (recOpen) closeRec(); // close forced file even if auto logic would keep it
    Serial.println("# forced off — back to VAD auto mode");
  }
}

// ---- BLE ----
class EpochCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *c) override {
    // Copy-and-flag ONLY: everything else (validate, print, LED, NVS)
    // happens in loop context. See watchdog postmortem, TRACKER 2026-10-06.
    String v = c->getValue(); // core 3.x returns Arduino String, not std::string
    if (v.length() != 8) return;
    for (int i = 0; i < 8; i++) pendingBytes[i] = (uint8_t)v[i];
    pendingEpoch = true;
  }
};

class ServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer *s) override {
    bleConnected = true;
    everConnected = true;
    Serial.println("# ble connected");
    ledStartOneshot(PIN_B, 0, 0, 2); // double-blue: connected
  }
  void onDisconnect(BLEServer *s) override {
    bleConnected = false;
    Serial.println("# ble disconnected — advertising again");
    BLEDevice::startAdvertising();
  }
};

class StatusCallbacks : public BLECharacteristicCallbacks {
  void onRead(BLECharacteristic *c) override {
    // Live bools are safe to read here; the file COUNT is cached because
    // an SD directory scan inside this callback starved the watchdog.
    uint8_t state = paused ? 3 : (forcedMode ? 2 : (recOpen ? 1 : 0));
    uint8_t buf[4] = {(uint8_t)state, (uint8_t)(cachedFiles & 0xFF),
                      (uint8_t)((cachedFiles >> 8) & 0xFF), (uint8_t)(hasTime ? 1 : 0)};
    c->setValue(buf, 4);
  }
};

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  bootMs = millis();
  Serial.println("# brain2v2 meetup_rec — VAD + BLE wall-time + gestures + sidecars");
  hpfInit();
  bpInit(); // without this every band reads 0.0 and nothing ever triggers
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
    Serial.println("# ERROR: SD mount failed — check SCK->12, MISO->13, MOSI->11, CS->5V-OUT pad, card FAT32.");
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

  // Ambient calibration: 2 s room tone seeds EACH band floor (starting point
  // only — asymmetric per-band drift + micro-leak own them afterwards).
  // Power-cycle in the room you will record in.
  hpfX1 = hpfX2 = hpfY1 = hpfY2 = 0;
  for (int b = 0; b < 3; b++) {
    bpX1[b] = bpX2[b] = bpY1[b] = bpY2[b] = 0;
    bandSum[b] = 0;
  }
  {
    double csum[3] = {0, 0, 0};
    long ccnt = 0;
    int32_t cal[256];
    unsigned long t1 = millis();
    while (millis() - t1 < 2000) {
      size_t n = i2s.readBytes((char *)cal, sizeof(cal)) / 4;
      for (size_t i = 0; i < n; i++) {
        double raw = (cal[i] >> 16) / 32768.0;
        filtOne(raw); // keep shared record-filter state warm
        double b0 = bpOne(0, raw), b1 = bpOne(1, raw), b2 = bpOne(2, raw);
        csum[0] += b0 * b0;
        csum[1] += b1 * b1;
        csum[2] += b2 * b2;
        ccnt++;
      }
    }
    Serial.print("# ambient band floors low/mid/high=");
    for (int b = 0; b < 3; b++) {
      bandFloor[b] = sqrt(csum[b] / ccnt) * 1.25 + 0.0005;
      Serial.print(bandFloor[b], 6);
      Serial.print(b < 2 ? " " : "\n");
    }
    Serial.println("# vote needs >=2 bands above 2x their floors + voiced ZCR");
  }

  fileSeq = nextIndex();
  cachedFiles = fileCount("PND") + fileCount("FRC");
  // Restore wall time across reboots (error = downtime only; hourly sync
  // corrects the rest). Without this, every watchdog reboot would orphan
  // all later sidecars back to boot-relative time.
  timePrefsOpen = timePrefs.begin("b2", false);
  if (timePrefsOpen) {
    uint64_t saved = 0;
    if (timePrefs.getBytes("wall", &saved, sizeof(saved)) == sizeof(saved) &&
        saved >= EPOCH_MIN_MS && saved <= EPOCH_MAX_MS) {
      timeEpochMs = saved;
      timeAnchorMs = millis();
      hasTime = true;
      Serial.println("# time restored from NVS (error = reboot downtime)");
    }
  }
  lastBeatMs = millis();
#if !UPLOAD_ENABLED
  WiFi.mode(WIFI_OFF);
#endif
  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  ledAllOff();

  BLEDevice::init(BLE_DEVICE_NAME);
  BLEServer *server = BLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks());
  BLEService *svc = server->createService(UUID_SERVICE);
  BLECharacteristic *epochChar = svc->createCharacteristic(
      UUID_EPOCH, BLECharacteristic::PROPERTY_WRITE);
  epochChar->setCallbacks(new EpochCallbacks());
  statusChar = svc->createCharacteristic(
      UUID_STATUS, BLECharacteristic::PROPERTY_READ);
  statusChar->setCallbacks(new StatusCallbacks());
  svc->start();
  BLEAdvertising *adv = BLEDevice::getAdvertising();
  adv->addServiceUUID(UUID_SERVICE);
  adv->setScanResponse(true);
  BLEDevice::startAdvertising();
  Serial.println("# ble advertising as Brain2-Pendant (pairing mode: red-blue blink)");

  Serial.println("# gestures: double-press = pause/continue, hold 1s = force on/off");
  Serial.println("# idle: silent, waiting for sound (no boot recording).");
}

void loop() {
  int32_t buf[256];
  size_t n = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
  unsigned long now = millis();
  if (n == 0) return;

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
    // sub-band vote accumulators (on raw mic, independent of record gain)
    double b0 = bpOne(0, raw), b1 = bpOne(1, raw), b2 = bpOne(2, raw);
    bandSum[0] += b0 * b0;
    bandSum[1] += b1 * b1;
    bandSum[2] += b2 * b2;
    int s = (y >= 0) ? 1 : -1;
    if (lastSign != 0 && s != lastSign) zcCnt++;
    lastSign = s;
    voteAcc++;
  }
  if (recOpen) {
    if (wav.write((uint8_t *)pcm, n * 2) != n * 2) writeErr++;
    wavDataLen += n * 2;
    if (now - lastFlushMs > 5000) {
      wav.flush();
      lastFlushMs = now;
    }
  }
  double rms = sqrt(sum / n); // display only — votes (below) decide

  // Gestures: press-hold state machine (pause beats force, stated in header).
  bool down = (digitalRead(PIN_BTN) == LOW);
  if (down && !pressActive) {
    pressActive = true;
    pressStartMs = now;
    holdFired = false;
  } else if (!down && pressActive) {
    unsigned long held = now - pressStartMs;
    if (held < 50) {
      // contact bounce in the first 50 ms — pretend the press continues
    } else {
      pressActive = false;
      if (!holdFired && held < HOLD_MS) {
        if (lastTapMs != 0 && now - lastTapMs < DOUBLE_MS) {
          lastTapMs = 0;
          setPaused(!paused); // double-press: pause/continue
        } else {
          lastTapMs = now; // first tap: wait, may become a double
        }
      }
      pressStartMs = 0;
    }
  }
  if (pressActive && !holdFired && now - pressStartMs >= HOLD_MS) {
    holdFired = true;
    if (paused) setPaused(false); // hold while paused: resume to normal
    else setForced(!forcedMode);  // hold: force on/off
  }

  // Deferred BLE epoch write (runs in loop, never in the callback).
  if (pendingEpoch) {
    pendingEpoch = false;
    uint64_t epoch = 0;
    for (int i = 7; i >= 0; i--) epoch = (epoch << 8) | pendingBytes[i];
    if (epoch < EPOCH_MIN_MS || epoch > EPOCH_MAX_MS) {
      Serial.println("# ble time rejected: outside 2025-2035");
    } else {
      timeEpochMs = epoch;
      timeAnchorMs = millis();
      hasTime = true;
      timePersist();
      Serial.print("# ble time synced ");
      Serial.println((unsigned long)(epoch / 1000));
      ledStartOneshot(PIN_B, 0, 0, 2); // double-blue: synced
    }
  }

  // Vote evaluation every VOTE_N samples (~96 ms): per-band energies vs
  // their own floors, then the ENTER/close machine runs on votes.
  if (voteAcc >= VOTE_N) {
    int above = 0;
    for (int b = 0; b < 3; b++) {
      bandE[b] = sqrt(bandSum[b] / voteAcc);
      if (bandE[b] > VOTE_RATIO * bandFloor[b]) above++;
      bandSum[b] = 0;
    }
    double zcr = voteAcc > 1 ? (double)zcCnt / voteAcc : 0;
    int vote = (above >= VOTE_MIN_BANDS && zcr > ZCR_MIN) ? 1 : 0;
    // Noise tracking: gated asymmetric drift (fast up, slow down) while
    // quiet; unconditional micro-leak upward always (anti-stall valve: a
    // floor that starts far too low can never deadlock the trigger).
    for (int b = 0; b < 3; b++) {
      if (!paused && !vote) {
        double a = (bandE[b] > bandFloor[b]) ? 0.01 : 0.0005;
        bandFloor[b] += a * (bandE[b] - bandFloor[b]);
      } else if (bandE[b] > bandFloor[b]) {
        bandFloor[b] += 0.00005 * (bandE[b] - bandFloor[b]);
      }
      if (bandFloor[b] < BAND_FLOOR_MIN) bandFloor[b] = BAND_FLOOR_MIN;
    }
    lastVote = vote;
    voteAcc = 0;
    zcCnt = 0;
    if (recOpen) {
      fileVotes++;
      if (vote) fileSpeech++;
    }

    if (forcedMode && !paused && !recOpen) openRec(true); // force ignores VAD
#if CONTINUOUS_MODE
    // Corpus mode: file always open (unless paused); bound by time/silence.
    // Votes still computed above (floors adapt, heartbeat shows them).
    if (!paused && !recOpen) openRec(false);
    else if (!paused && !forcedMode) {
      if (!lastVote) quietAccumMs += 96;
      else quietAccumMs = (quietAccumMs > 192) ? quietAccumMs - 192 : 0;
      if (quietAccumMs > CONT_SILENCE_MS) closeRec(); // 30 s quiet: chunk ends
      else if (now - wavStartMs > CONT_FILE_MS) {    // 5 min: rotate
        bool wasForced = curForced;
        closeRec();
        if (!paused) openRec(wasForced);
      }
    }
#else
    if (!paused && !forcedMode && !recOpen) {
      if (vote) {
        if (++aboveCount >= ENTER_WIN) { openRec(false); aboveCount = 0; }
      } else aboveCount = 0;
    } else if (!paused && vote) {
      quietAccumMs = (quietAccumMs > 192) ? quietAccumMs - 192 : 0;
      if (now - wavStartMs > (unsigned long)(MAXFILE_SEC * 1000)) {
        bool wasForced = curForced;
        closeRec();
        openRec(wasForced);
      }
    } else if (!paused) {
      if (!forcedMode) {
        quietAccumMs += 96;
        if (quietAccumMs > (unsigned long)QUIET_CLOSE_MS) closeRec();
      }
    }
#endif
  }

  // ---- LED state machine (base priority + one-shot confirmations) ----
  if (oneShot) {
    if ((long)(now - oneNextMs) >= 0) {
      bool phaseOn = (oneDone % 2 == 0);
      digitalWrite(PIN_R, HIGH);
      digitalWrite(PIN_G, HIGH);
      digitalWrite(PIN_B, HIGH);
      if (phaseOn) {
        if (onePins[0]) digitalWrite(onePins[0], LOW);
        if (onePins[1]) digitalWrite(onePins[1], LOW);
        if (onePins[2]) digitalWrite(onePins[2], LOW);
      }
      oneDone++;
      oneNextMs = now + ONESHOT_STEP_MS;
      if (oneDone >= oneTotal) {
        oneShot = false;
        ledAllOff();
      }
    }
  } else if (!everConnected && (now - bootMs < 120000)) {
    // pairing mode: red-blue alternate while fresh (TWS-style window)
    bool phase = ((now / 500) % 2) == 0;
    digitalWrite(PIN_R, phase ? LOW : HIGH);
    digitalWrite(PIN_B, phase ? HIGH : LOW);
    digitalWrite(PIN_G, HIGH);
  } else if (forcedMode && !paused) {
    bool phase = ((now / 1000) % 2) == 0; // blue 1 s blink (explicit mode)
    digitalWrite(PIN_B, phase ? LOW : HIGH);
    digitalWrite(PIN_R, HIGH);
    digitalWrite(PIN_G, HIGH);
  } else {
    ledAllOff(); // idle, paused, or auto-recording: dark (blinks mark transitions)
  }

#if UPLOAD_ENABLED
  if (!recOpen && pendingUpload[0] && now - lastUploadAttemptMs > UPLOAD_RETRY_MS) {
    lastUploadAttemptMs = now;
    if (uploadFile(pendingUpload)) pendingUpload[0] = 0;
  }
#endif

  if (now - lastBeatMs > 5000) {
    lastBeatMs = now;
    Serial.print("# stat ");
    if (recOpen) {
      Serial.print(curForced ? "FORCE " : "REC ");
      Serial.print(wavName);
    } else if (paused) {
      Serial.print("PAUSED -");
    } else {
      Serial.print("idle -");
    }
    Serial.print(" rms=");
    Serial.print(rms, 6);
    Serial.print(" v=");
    Serial.print(lastVote);
    Serial.print(" b=");
    for (int b = 0; b < 3; b++) {
      Serial.print(bandE[b] / bandFloor[b], 1);
      Serial.print(b < 2 ? "/" : "");
    }
    Serial.print(" bytes=");
    Serial.print(recOpen ? wavDataLen : 0);
    Serial.print(" time=");
    Serial.println(hasTime ? "wall" : "boot");
  }
}
