// Brain2 v2 — stress_rec v2: record-only + concurrent upload (DOIT ESP32-S3 N8R2)
//
// v2 changes (TRACKER 2026-10-10): gap-gated chunking (dumb energy gate for
// FILE BOUNDARIES only — recording never gates, never pauses, never drops;
// a wrong cut costs one extra file, never audio) + core-0 uploader task
// (uploads CLOSED files while recording continues; SD mutex; 8 KB slices).
// Radio is always on; hello probe retired (path proven).
//
// Behavior:
//   boot -> repair -> auto-record (red slow pulse = ALIVE).
//   15 s below RMS 0.015 in a file older than 60 s -> seamless next file.
//   1 h hard cap regardless. Button toggles record/stop. Uploads run
//   continuously in background (red pulse + green flicker = rec+upload);
//   200 deletes from SD. Power cut loses <=60 s tail, file stays valid.
//
// Wiring: identical to pendant_rec / meetup_rec (mic 16/17/18,
// SD SPI 12/13/11/10 module VCC->5V-OUT pad, button 7->GND,
// RGB common-anode R14/G15/B9). Needs secrets.h (SERVER_URL).

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include "ESP_I2S.h"
#include <Preferences.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>
#include "secrets.h" // WIFI_SSID, WIFI_PASS, SERVER_URL

// ---- mic (I2S, proven chain) ----
static const int I2S_SCK = 18;
static const int I2S_WS = 17;
static const int I2S_SD = 16;
static const int RATE = 16000;
I2SClass i2s;

// ---- SD (SPI, proven pins) ----
static const int SD_SCK = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS = 10;
SPIClass sdSPI(FSPI);

// ---- policy ----
static const unsigned long ROTATE_MS = 3600000UL; // 1 h per WAV, hard cap
static const unsigned long SAFE_MS = 10000UL;     // header rewrite + flush period
static const unsigned long REOPEN_MS = 60000UL;   // close+reopen commit cadence
static const unsigned long BLINK_MS = 2000UL;     // slow alive-pulse period
static const unsigned long BLINK_ON_MS = 150UL;   // ...on-time (red = alive)
// ---- gap-gated chunking (BOUNDARIES only — see header) ----
// Dumb energy + long hangover on purpose: this gate can only misplace a
// file cut, never lose audio. 1 s pauses can't trigger (15 s hangover +
// 60 s min file). Noisy rooms degrade to hourly chunks = status quo.
static const float GAP_RMS = 0.015;
static const int GAP_SEC = 15;
static const unsigned long MIN_CHUNK_MS = 60000UL;

// ---- concurrency (core 1 = record loop, core 0 = uploader task) ----
// SDFat is NOT thread-safe: EVERY SD access on either task takes sdMutex
// (recursive: closeRec nests safeCheckpoint + writeSidecar safely).
// Loop blocks on it only for milliseconds (task yields between 8 KB slices).
static SemaphoreHandle_t sdMutex = nullptr;
#define SD_LOCK() xSemaphoreTakeRecursive(sdMutex, portMAX_DELAY)
#define SD_GIVE() xSemaphoreGiveRecursive(sdMutex)
static volatile bool uploading = false; // task -> loop: green flicker flag
static volatile bool wifiUp = false;

// ---- record chain: biquad HPF 100 Hz + fixed gain (proven, untouched) ----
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

// ---- wall clock (NTP when idle on WiFi, NVS across reboots) ----
static const uint64_t EPOCH_MIN_MS = 1735689600000ULL; // 2025-01-01
static const uint64_t EPOCH_MAX_MS = 2051222400000ULL; // 2035-01-01
static bool hasTime = false;
static uint64_t timeEpochMs = 0;
static unsigned long timeAnchorMs = 0;
static Preferences timePrefs;
static bool timePrefsOpen = false;

static uint64_t wallNowMs() {
  if (!hasTime) return 0;
  return timeEpochMs + (millis() - timeAnchorMs);
}

static void timePersist() {
  if (!hasTime || !timePrefsOpen) return;
  SD_LOCK(); // NVS shared with the uploader task's NTP sync
  uint64_t w = wallNowMs();
  timePrefs.putBytes("wall", &w, sizeof(w));
  SD_GIVE();
}

// ---- pins / button / LED ----
static const int PIN_BTN = 7;
static const int PIN_R = 14; // common-anode RGB: LOW = on
static const int PIN_G = 15;
static const int PIN_B = 9;
static bool btnDown = false;
static unsigned long btnDownMs = 0;

// one-shot confirmations, then back to base state
static bool oneShot = false;
static int onePin = 0, oneTotal = 0, oneDone = 0;
static bool oneOn = false;
static unsigned long oneNextMs = 0;

static void ledStartOneshot(int pin, int blinks) {
  onePin = pin;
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
// POSITIONAL-WRITE RULE (field-proven 2026-10-08, do not "simplify"): the
// main handle is "r+" (read/write, NO append, NO truncate). An earlier
// build used append-mode handles where seek()+write() silently landed at
// EOF: data appends worked, header patches didn't, and a 262 s file went
// home with a 54 s header that players obeyed. Every positional write
// below goes through "r+" — appends are explicit seeks to end.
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
uint64_t wavWallStartMs = 0;
bool wavWallValid = false;
uint32_t lastSafeMs = 0;
uint32_t lastReopenMs = 0;
uint32_t lastBeatMs = 0;
char wavName[32] = {0};
bool recOpen = false;
static int fileSeq = 0;
static volatile int queuedFiles = 0; // closed REC_ wavs on card awaiting upload
// ---- gap detector state (loop-local in practice, file-static for clarity)
static double gapSum = 0;
static unsigned long gapN = 0;
static unsigned long gapWindowMs = 0;
static int quietSec = 0;

static bool isRecName(const char *n) {
  return n[0] == 'R' && n[1] == 'E' && n[2] == 'C' && n[3] == '_';
}

static int nextIndex() {
  int best = 0;
  int wavCount = 0;
  File root = SD.open("/");
  if (!root) return 1;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *full = path.c_str();
    const char *n = (full[0] == '/') ? full + 1 : full;
    if (isRecName(n)) {
      size_t ln = strlen(n);
      if (ln > 4 && n[ln - 4] == '.' && n[ln - 3] == 'w'
          && n[ln - 2] == 'a' && n[ln - 1] == 'v') wavCount++;
      int v = atoi(n + 4);
      if (v > best) best = v;
    }
  }
  root.close();
  queuedFiles = wavCount; // minus the one we are about to open (not yet existing)
  return best + 1;
}

// Patch a WAV header to match actual data on disk. Opens "r+" (positional
// writes honored — see rule above). Never FILE_WRITE/FILE_APPEND here.
static bool patchHeaderToSize(const char *path) {
  File f = SD.open(path, "r+");
  if (!f) return false;
  size_t sz = f.size();
  if (sz < sizeof(WavHeader)) { f.close(); return false; }
  uint32_t actual = (uint32_t)(sz - sizeof(WavHeader));
  uint8_t hdr[sizeof(WavHeader)];
  f.seek(0);
  if (f.read(hdr, sizeof(hdr)) != sizeof(hdr)) { f.close(); return false; }
  uint32_t hFlen, hData;
  memcpy(&hFlen, hdr + 4, 4);
  memcpy(&hData, hdr + 40, 4);
  if (hData == actual && hFlen == 36 + actual) { f.close(); return true; }
  uint32_t flen = 36 + actual;
  f.seek(4);
  f.write((uint8_t *)&flen, 4);
  f.seek(40);
  f.write((uint8_t *)&actual, 4);
  f.close();
  Serial.print("# repair ");
  Serial.print(path);
  Serial.print(": header said ");
  Serial.print(hData);
  Serial.print(" bytes, card holds ");
  Serial.print(actual);
  Serial.println(" -> patched");
  return true;
}

// Boot repair: newest REC_ file may be an orphan of a power cut (header
// stale, like the field PND_0140 case). Patch it; drop 0-byte stubs.
static void bootRepair() {
  int best = 0;
  char newest[32] = {0};
  File root = SD.open("/");
  if (!root) return;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *full = path.c_str();
    const char *n = (full[0] == '/') ? full + 1 : full;
    size_t ln = strlen(n);
    if (isRecName(n) && ln > 4 && n[ln - 4] == '.') {
      int v = atoi(n + 4);
      char p[32];
      snprintf(p, sizeof(p), "/%s", n);
      File f = SD.open(p, FILE_READ);
      if (f) {
        size_t sz = f.size();
        f.close();
        if (sz < sizeof(WavHeader)) {
          SD.remove(p);
          Serial.print("# repair: dropped 0-byte stub ");
          Serial.println(p);
          continue;
        }
      }
      if (v > best) {
        best = v;
        snprintf(newest, sizeof(newest), "/%s", n);
      }
    }
  }
  root.close();
  if (newest[0]) {
    if (patchHeaderToSize(newest))
      Serial.println("# repair: newest file verified/patched, orphan closed");
  } else {
    Serial.println("# repair: no prior REC_ files, clean card");
  }
}

// Remount the card. Caller must NOT hold sdMutex (taken inside).
// The loop calls this with the lock released between retries.
static bool sdRemount() {
  SD_LOCK();
  SD.end();
  SD_GIVE();
  delay(500); // card power-cycle breathing room (outside the lock: task proceeds)
  SD_LOCK();
  bool ok = SD.begin(SD_CS, sdSPI, 4000000);
  SD_GIVE();
  Serial.println(ok ? "# sd: remounted" : "# sd: remount FAILED");
  return ok;
}

// Close + reopen the SAME file in append mode. close() is the strongest
// commit FAT has: directory entry + chain flushed to card. Costs ~50-100 ms
// of audio per minute (declared gap, not corruption). With this, a power
// cut loses at most ~60 s of tail on an honest card — flush() alone was
// proven insufficient when a killed file came back 0 bytes (card cache ate
// the directory updates). See TRACKER 2026-10-08.
static void reopenRec(unsigned long now) {
  if (!recOpen) return;
  SD_LOCK();
  safeCheckpoint(now);
  wav.close();
  wav = SD.open(wavName, "r+"); // NOT append: positional writes must land
  for (int t = 0; t < 3 && !wav; t++) {
    Serial.println("# sd: reopen failed — remount + retry (never halt transient)");
    SD_GIVE();
    if (!sdRemount()) break;
    SD_LOCK();
    wav = SD.open(wavName, "r+");
  }
  if (!wav) {
    Serial.println("# ERROR: reopen dead after remount — card damaged?");
    while (1) {
      digitalWrite(PIN_R, LOW);
      delay(1000);
      Serial.println("# halted: sd reopen DEAD");
    }
  }
  wav.seek(wav.size()); // append point (append mode already ends there)
  SD_GIVE();
  lastReopenMs = now;
  Serial.println("# rec reopen (commit point, ~50 ms gap)");
}

// Rewrite header lengths in place + flush, then seek back to the append
// point. Called every SAFE_MS while recording: a power cut after this
// leaves a VALID wav holding everything up to this moment (on an honest
// card — see reopenRec for why flush alone is not enough).
static void safeCheckpoint(unsigned long now) {
  if (!recOpen) return;
  SD_LOCK();
  uint32_t flen = 36 + wavDataLen;
  wav.seek(4);
  bool ok = (wav.write((uint8_t *)&flen, 4) == 4);
  wav.seek(40);
  ok = (wav.write((uint8_t *)&wavDataLen, 4) == 4) && ok;
  wav.flush();
  // Verify-after-write: read the 8 bytes back and compare. This settles
  // the 53-second mystery decisively — VERIFY FAIL means patches never
  // land (driver/mode issue, visible immediately); silence + stale header
  // on PC means they land then die in the card on power cut.
  uint8_t v[8] = {0};
  wav.seek(4);
  size_t nr = wav.read(v, 4);
  wav.seek(40);
  nr += wav.read(v + 4, 4);
  uint32_t rFlen = 0, rData = 0;
  memcpy(&rFlen, v, 4);
  memcpy(&rData, v + 4, 4);
  if (!ok || nr != 8 || rFlen != flen || rData != wavDataLen) {
    Serial.print("# safe VERIFY FAIL (want ");
    Serial.print(wavDataLen);
    Serial.print(", read back ");
    Serial.print(rData);
    Serial.println(")");
  }
  wav.seek(wav.size()); // back to append point — NEVER skip this
  SD_GIVE();
  lastSafeMs = now; // stamp the CALLER's clock: millis() here runs ahead of
                    // it and once printed safe_age=4294967s via underflow
}

static void writeSidecar(const char *wavPath, bool wallValid,
                         uint64_t wallMs, unsigned long durMs) {
  char spath[32];
  strncpy(spath, wavPath, sizeof(spath) - 1);
  char *dot = strrchr(spath, '.');
  if (!dot) return;
  strcpy(dot, ".json");
  SD_LOCK(); // recursive-safe: closeRec already holds it
  File sf = SD.open(spath, FILE_WRITE);
  if (!sf) {
    Serial.println("# sidecar: write failed");
    return;
  }
  char wallbuf[24];
  if (wallValid) snprintf(wallbuf, sizeof(wallbuf), "%llu", (unsigned long long)wallMs);
  else strcpy(wallbuf, "null");
  char buf[192];
  snprintf(buf, sizeof(buf),
           "{\"file\":\"%s\",\"mode\":\"raw\",\"wall_start_ms\":%s,"
           "\"dur_s\":%lu,\"bytes\":%lu,\"clips\":%lu}",
           wavPath + 1, wallbuf, durMs / 1000, wavDataLen, clipCount);
  sf.print(buf);
  sf.close();
  SD_GIVE();
  Serial.print("# sidecar ");
  Serial.println(spath);
}

static void openRec() {
  snprintf(wavName, sizeof(wavName), "/REC_%04d_%lu.wav", fileSeq++, millis());
  SD_LOCK();
  wav = SD.open(wavName, FILE_WRITE); // create + zeroed header...
  for (int t = 0; t < 3 && !wav; t++) {
    // Transient SD glitches (rail sag under concurrent TX+write is the
    // prime suspect — field 2026-10-10) must NEVER brick the box. Remount
    // and retry; halt only if the card is truly dead.
    Serial.println("# sd: create failed — remount + retry");
    SD_GIVE();
    if (!sdRemount()) break;
    SD_LOCK();
    wav = SD.open(wavName, FILE_WRITE);
  }
  if (!wav) {
    Serial.println("# ERROR: SD dead after remount — card full or damaged?");
    while (1) {
      digitalWrite(PIN_R, LOW); // solid red = fatal, visible without serial
      delay(1000);
      Serial.println("# halted: sd DEAD");
    }
  }
  WavHeader h;
  wav.write((uint8_t *)&h, sizeof(h));
  wav.close();
  wav = SD.open(wavName, "r+"); // ...then the working handle: positional
  for (int t = 0; t < 3 && !wav; t++) {
    Serial.println("# sd: r+ reopen failed — remount + retry");
    SD_GIVE();
    if (!sdRemount()) break;
    SD_LOCK();
    wav = SD.open(wavName, "r+");
  }
  if (!wav) {
    Serial.println("# ERROR: r+ dead after remount — card damaged?");
    while (1) {
      digitalWrite(PIN_R, LOW);
      delay(1000);
      Serial.println("# halted: sd r+ DEAD");
    }
  }
  wav.seek(wav.size()); // append point, explicitly (never assumed)
  SD_GIVE();
  wavDataLen = 0;
  wavStartMs = millis();
  wavWallValid = hasTime;
  wavWallStartMs = wallNowMs();
  lastSafeMs = wavStartMs;
  lastReopenMs = wavStartMs;
  gapSum = 0; gapN = 0; gapWindowMs = wavStartMs; quietSec = 0; // gap detector reset
  clipCount = 0;
  writeErr = 0;
  recOpen = true;
  Serial.print("# rec open ");
  Serial.println(wavName);
}

static void closeRec(const char *why) {
  if (!recOpen) return;
  recOpen = false;
  unsigned long durMs = millis() - wavStartMs;
  SD_LOCK(); // holds across safeCheckpoint + close + sidecar (recursive)
  safeCheckpoint(durMs + wavStartMs); // final header + flush...
  wav.close();      // ...then close (header already exact)
  Serial.print("# rec closed ");
  Serial.print(wavName);
  Serial.print(" (");
  Serial.print(why);
  Serial.print(") dur=");
  Serial.print(durMs / 1000);
  Serial.print("s data=");
  Serial.print(wavDataLen);
  Serial.print(" bytes clips=");
  Serial.print(clipCount);
  Serial.print(" werr=");
  Serial.println(writeErr);
  timePersist();
  writeSidecar(wavName, wavWallValid, wavWallStartMs, durMs);
  SD_GIVE();
  queuedFiles++; // closed file waits for upload: concurrent task owns it now
  Serial.print("# queued for auto-upload (");
  Serial.print(queuedFiles);
  Serial.println(" waiting)");
}

// ---- concurrent uploader (core 0; loop records on core 1) ----
// Uploads CLOSED files only, 8 KB slices with yields between slices so the
// mic never starves. HTTPClient can't do that (it blocks whole-file), so
// this is a minimal hand-rolled POST. Deletes NOTHING until the server
// answers 200. Owns WiFi + NTP outright — the loop never touches radio.
static char upHost[64] = {0};
static int upPort = 80;
static char upPath[96] = {0};
static bool upTLS = false;

static void serverURLParse() {
  String u = SERVER_URL; // e.g. https://host/upload | http://host:8000/upload
  upTLS = u.startsWith("https://");
  int s = u.indexOf("://");
  String rest = (s >= 0) ? u.substring(s + 3) : u;
  int slash = rest.indexOf('/');
  String hostport = (slash >= 0) ? rest.substring(0, slash) : rest;
  String path = (slash >= 0) ? rest.substring(slash) : "/";
  int colon = hostport.indexOf(':');
  String host = (colon >= 0) ? hostport.substring(0, colon) : hostport;
  upPort = (colon >= 0) ? hostport.substring(colon + 1).toInt()
                        : (upTLS ? 443 : 80);
  strncpy(upHost, host.c_str(), sizeof(upHost) - 1);
  strncpy(upPath, path.c_str(), sizeof(upPath) - 1);
  Serial.print("# upload target ");
  Serial.print(upTLS ? "https://" : "http://");
  Serial.print(upHost);
  Serial.print(":");
  Serial.print(upPort);
  Serial.println(upPath);
}

static bool nameEnds(const char *n, const char *ext) {
  size_t ln = strlen(n), le = strlen(ext);
  return ln > le && strcmp(n + ln - le, ext) == 0;
}

// 8 KB slice buffer, STATIC (task stack already hosts mbedTLS; 8 KB more
// on it would invite the classic stack-overflow-that-looks-like-heap-bug).
static uint8_t upChunk[8192];

static bool uploadFileSliced(const char *path) {
  uploading = true;
  WiFiClient *cli;
  WiFiClientSecure *tls = nullptr;
  if (upTLS) {
    tls = new WiFiClientSecure();
    tls->setInsecure(); // ngrok rotates certs; fingerprinting is future work
    tls->setTimeout(15000);
    cli = tls;
  } else {
    cli = new WiFiClient();
    cli->setTimeout(15000);
  }
  SD_LOCK();
  File f = SD.open(path, FILE_READ);
  size_t size = f ? f.size() : 0;
  SD_GIVE();
  int code = -1;
  if (f && cli->connect(upHost, upPort, 15000)) {
    Serial.print("# upload begin ");
    Serial.print(path);
    Serial.print(" (");
    Serial.print((unsigned long)size);
    Serial.println(" bytes, sliced) ...");
    cli->print(String("POST ") + upPath + " HTTP/1.1\r\nHost: " + upHost +
               "\r\nContent-Type: application/octet-stream\r\nX-Filename: " +
               (path + 1) + "\r\nContent-Length: " + size +
               "\r\nConnection: close\r\n\r\n");
    size_t sent = 0;
    bool broken = false;
    while (sent < size && !broken) {
      size_t n;
      SD_LOCK();
      f.seek(sent); // positional: immune to any shared-offset surprise
      n = f.read(upChunk, sizeof(upChunk));
      SD_GIVE();
      if (n == 0) break;
      broken = (cli->write(upChunk, n) != n);
      sent += broken ? 0 : n;
      vTaskDelay(5 / portTICK_PERIOD_MS); // yield: record loop keeps breathing
    }
    if (sent == size) {
      String status = cli->readStringUntil('\n'); // "HTTP/1.1 200 OK"
      int sp = status.indexOf(' ');
      if (sp > 0) code = status.substring(sp + 1).toInt();
      while (cli->available()) cli->read(); // drain before close
    }
  }
  SD_LOCK();
  if (f) f.close();
  SD_GIVE();
  delete cli;
  uploading = false;
  Serial.print("# upload ");
  Serial.print(path);
  Serial.print(" -> ");
  Serial.println(code);
  if (code == 200) {
    SD_LOCK();
    SD.remove(path);
    SD_GIVE();
    size_t lp = strlen(path); // queue counts wavs; sidecars ride along
    if (lp > 4 && path[lp - 4] == '.' && path[lp - 3] == 'w' && queuedFiles > 0)
      queuedFiles--;
    return true;
  }
  return false;
}

static void taskNtpSync() {
  configTime(0, 0, "pool.ntp.org", "time.nist.gov");
  struct tm ti;
  for (int i = 0; i < 10; i++) {
    if (getLocalTime(&ti, 1000)) {
      time_t ep = mktime(&ti);
      uint64_t ms = (uint64_t)ep * 1000ULL;
      if (ms >= EPOCH_MIN_MS && ms <= EPOCH_MAX_MS) {
        SD_LOCK(); // time vars shared with the record loop
        timeEpochMs = ms;
        timeAnchorMs = millis();
        hasTime = true;
        SD_GIVE();
        timePersist();
        Serial.print("# ntp synced ");
        Serial.println((unsigned long)ep);
      }
      return;
    }
    vTaskDelay(200 / portTICK_PERIOD_MS);
  }
  Serial.println("# ntp failed (records keep prior clock)");
}

static void uploaderTask(void *arg) {
  (void)arg;
  unsigned long lastFailMs = 0;
  bool announced = false;
  for (;;) {
    if (WiFi.status() != WL_CONNECTED) {
      wifiUp = false;
      WiFi.mode(WIFI_STA);
      WiFi.begin(WIFI_SSID, WIFI_PASS);
      int i = 0;
      while (i++ < 30 && WiFi.status() != WL_CONNECTED)
        vTaskDelay(500 / portTICK_PERIOD_MS);
      if (WiFi.status() != WL_CONNECTED) {
        Serial.println("# up: dial failed, retry in 60 s");
        vTaskDelay(60000 / portTICK_PERIOD_MS);
        continue;
      }
      wifiUp = true;
      Serial.print("# up: wifi ip=");
      Serial.println(WiFi.localIP());
      taskNtpSync();
    } else if (!wifiUp) {
      wifiUp = true;
      taskNtpSync();
    }
    // sweep: oldest closed REC_ wav (never the open one), then its sidecar
    char openName[32] = {0};
    bool isOpen = false;
    SD_LOCK();
    isOpen = recOpen;
    if (isOpen) strncpy(openName, wavName, sizeof(openName) - 1);
    SD_GIVE();
    // NOTE: wavName can change mid-rotate outside the lock. Benign either
    // way: worst case we upload a just-closed file (safe) or defer a sweep.
    int bestWav = 1 << 30;
    char target[32] = {0};
    SD_LOCK();
    File root = SD.open("/");
    SD_GIVE();
    if (root) {
      int scanCount = 0;
      while (true) {
        SD_LOCK();
        String path = root.getNextFileName();
        SD_GIVE();
        if (path.length() == 0) break;

        const char *full = path.c_str();
        const char *n = (full[0] == '/') ? full + 1 : full;
        if (isRecName(n)) {
          if (isOpen && strcmp(full, openName) == 0) continue;
          if (nameEnds(n, ".wav")) {
            int v = atoi(n + 4);
            if (v < bestWav) {
              bestWav = v;
              strncpy(target, full, sizeof(target) - 1);
            }
          } else if (nameEnds(n, ".json") && target[0] == 0) {
            strncpy(target, full, sizeof(target) - 1);
          }
        }
        if (++scanCount % 8 == 0) {
          vTaskDelay(1 / portTICK_PERIOD_MS); // feed IDLE0 + yield SD bus
        }
      }
      SD_LOCK();
      root.close();
      SD_GIVE();
    }
    if (!target[0]) {
      if (!announced) {
        announced = true;
        Serial.println("# up: card clean, nothing left");
      }
      vTaskDelay(10000 / portTICK_PERIOD_MS);
      continue;
    }
    announced = false;
    unsigned long nowMs = millis();
    if (lastFailMs != 0 && nowMs - lastFailMs < 30000) {
      vTaskDelay(5000 / portTICK_PERIOD_MS);
      continue;
    }
    if (uploadFileSliced(target)) {
      // wav gone: sweep its sidecar immediately while hot
      size_t lt = strlen(target);
      if (lt > 4 && target[lt - 4] == '.' && target[lt - 3] == 'w') {
        char jsp[32];
        strncpy(jsp, target, sizeof(jsp) - 1);
        strcpy(strrchr(jsp, '.'), ".json");
        uploadFileSliced(jsp); // best-effort: sidecar loss is non-fatal
      }
    } else {
      Serial.println("# up: kept on SD, retry in 30 s");
      lastFailMs = millis();
    }
    vTaskDelay(2000 / portTICK_PERIOD_MS);
  }
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.println("# brain2v2 stress_rec — record-only stress firmware");
  hpfInit();

  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  ledAllOff();

  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  if (!SD.begin(SD_CS, sdSPI, 4000000)) {
    Serial.println("# ERROR: SD mount failed — check SCK->12, MISO->13, MOSI->11, CS->5V-OUT pad, card FAT32.");
    while (1) {
      digitalWrite(PIN_R, LOW);
      delay(1000);
      Serial.println("# halted: no SD");
    }
  }
  Serial.println("# ok: SD mounted.");

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_MONO, I2S_STD_SLOT_LEFT)) {
    Serial.println("# ERROR: I2S init failed — recheck SD->16, WS->17, SCK->18, L/R->GND.");
    while (1) {
      digitalWrite(PIN_R, LOW);
      delay(1000);
      Serial.println("# halted: i2s init");
    }
  }

  // wall clock restore (NVS; error = downtime only)
  timePrefsOpen = timePrefs.begin("b2", false);
  if (timePrefsOpen) {
    uint64_t saved = 0;
    if (timePrefs.getBytes("wall", &saved, sizeof(saved)) == sizeof(saved) &&
        saved >= EPOCH_MIN_MS && saved <= EPOCH_MAX_MS) {
      timeEpochMs = saved;
      timeAnchorMs = millis();
      hasTime = true;
      Serial.println("# time restored from NVS (error = downtime only)");
    }
  }

  // AP visibility scan (one-time, ~2 s): proves whether the hotspot SSID
  // is even on 2.4 GHz. The S3 cannot see 5 GHz at all — a 5 GHz-only
  // hotspot is INVISIBLE here no matter what secrets.h says.
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  {
    Serial.println("# wifi scan (2.4 GHz only):");
    int nets = WiFi.scanNetworks();
    for (int i = 0; i < nets && i < 12; i++) {
      Serial.print("  '");
      Serial.print(WiFi.SSID(i));
      Serial.print("' ch=");
      Serial.print(WiFi.channel(i));
      Serial.print(" rssi=");
      Serial.println(WiFi.RSSI(i));
    }
    if (nets <= 0) Serial.println("  (none found — antenna/radio issue)");
  }
  WiFi.scanDelete();
  serverURLParse(); // split SERVER_URL once: task dials from parts
  bootRepair(); // before the queue count below: stub-deletes come first
  fileSeq = nextIndex();
  lastBeatMs = millis();
  sdMutex = xSemaphoreCreateRecursiveMutex();
  openRec(); // recording starts at boot, no gesture needed
  Serial.println("# recording. red pulse = alive. press button = clean stop.");
  xTaskCreatePinnedToCore(uploaderTask, "up", 12288, nullptr, 1, nullptr, 0);
  // 12 KB stack: mbedTLS handshake alone wants ~8 KB. Starving it = the
  // classic mysterious TLS crash, so don't "optimize" this number down.
  Serial.println("# uploader task on core 0 (closed files leave while recording).");
}

void loop() {
  int32_t buf[256];
  size_t n = i2s.readBytes((char *)buf, sizeof(buf)) / 4;
  unsigned long now = millis();
  if (n == 0) return;

  int16_t pcm[256];
  for (size_t i = 0; i < n; i++) {
    double raw = (buf[i] >> 16) / 32768.0;
    double y = filtOne(raw);
    gapSum += y * y; // gap detector eats the same samples, free
    gapN++;
    double g = y * REC_GAIN;
    // clip counter belongs to the open file: idle mic sampling must not
    // pollute it (field 2026-10-10: idle heartbeat showed clips=187).
    if (g > 1.0) { g = 1.0; if (recOpen) clipCount++; }
    else if (g < -1.0) { g = -1.0; if (recOpen) clipCount++; }
    pcm[i] = (int16_t)(g * 32767.0);
  }
  // gap clock: 1 s RMS windows; 15 s under floor = safe cut (BOUNDARY only)
  if (now - gapWindowMs >= 1000) {
    double rms = gapN > 0 ? sqrt(gapSum / gapN) : 1.0;
    quietSec = (rms < GAP_RMS) ? quietSec + 1 : 0;
    gapSum = 0;
    gapN = 0;
    gapWindowMs = now;
  }
  if (recOpen) {
    SD_LOCK();
    if (wav.write((uint8_t *)pcm, n * 2) != n * 2) writeErr++;
    SD_GIVE();
    wavDataLen += n * 2;
    if (now - lastSafeMs > SAFE_MS) safeCheckpoint(now); // header + flush
    if (now - lastReopenMs > REOPEN_MS) reopenRec(now);  // close+append: commit
    if (now - wavStartMs > ROTATE_MS) {                // 1 h hard cap
      closeRec("rotate-1h");
      openRec();
    } else if (quietSec >= GAP_SEC && now - wavStartMs >= MIN_CHUNK_MS) {
      quietSec = 0; // gap cut: silence is always a safe file boundary
      closeRec("gap");
      openRec();
    }
  }

  // button: single press toggles record/stop (50 ms debounce, no gestures)
  bool down = (digitalRead(PIN_BTN) == LOW);
  if (down && !btnDown) {
    btnDown = true;
    btnDownMs = now;
  } else if (!down && btnDown) {
    btnDown = false;
    if (now - btnDownMs >= 50) {
      if (recOpen) {
        closeRec("button");
        ledStartOneshot(PIN_R, 3); // red x3 = stopped clean (upload runs on)
        Serial.println("# stopped. background upload continues; press = record");
      } else {
        openRec();
        Serial.println("# recording. red pulse = alive.");
      }
    }
  }

  // ---- LED: base state + one-shot confirms ----
  if (oneShot) {
    if ((long)(now - oneNextMs) >= 0) {
      bool phaseOn = (oneDone % 2 == 0);
      ledAllOff();
      if (phaseOn && onePin) digitalWrite(onePin, LOW);
      oneDone++;
      oneNextMs = now + 100;
      if (oneDone >= oneTotal) {
        oneShot = false;
        ledAllOff();
      }
    }
  } else if (recOpen) {
    // ALIVE pulse: slow red (150 ms every 2 s). Stops = dead.
    // Watch this, not serial: USB powers the board, so serial can lie
    // about the battery — the LED cannot.
    // Recording + uploading: green 100 ms flicker rides on top.
    bool on = (now % BLINK_MS) < BLINK_ON_MS;
    digitalWrite(PIN_R, on ? LOW : HIGH);
    digitalWrite(PIN_G, (uploading && ((now + 500) % 1000) < 100) ? LOW : HIGH);
    digitalWrite(PIN_B, HIGH);
  } else if (!recOpen && queuedFiles > 0 && wifiUp) {
    // idle + backlog: green 500 ms blink while the task drains it
    bool on = ((now / 500) % 2) == 0;
    digitalWrite(PIN_G, on ? LOW : HIGH);
    digitalWrite(PIN_R, HIGH);
    digitalWrite(PIN_B, HIGH);
  } else if (!recOpen && queuedFiles > 0) {
    // idle + dialing (AP associating, no route yet): blue 500 ms blink
    bool on = ((now / 500) % 2) == 0;
    digitalWrite(PIN_B, on ? LOW : HIGH);
    digitalWrite(PIN_R, HIGH);
    digitalWrite(PIN_G, HIGH);
  } else {
    ledAllOff(); // idle, card clean, dark
  }

  // uploads live on core 0 now (uploaderTask) — the loop never touches radio.

  if (now - lastBeatMs > 5000) {
    lastBeatMs = now;
    Serial.print("# stat ");
    Serial.print(recOpen ? "REC " : "idle ");
    if (recOpen) Serial.print(wavName);
    Serial.print(" bytes=");
    Serial.print(recOpen ? wavDataLen : 0);
    Serial.print(" clips=");
    Serial.print(clipCount);
    Serial.print(" werr=");
    Serial.print(writeErr);
    Serial.print(" safe_age=");
    Serial.print(recOpen ? (now - lastSafeMs) / 1000 : 0);
    Serial.print("s quiet=");
    Serial.print(recOpen ? quietSec : 0);
    Serial.print("s queued=");
    Serial.print(queuedFiles);
    Serial.print(" up=");
    Serial.print(uploading ? 1 : 0);
    Serial.print(" time=");
    Serial.println(hasTime ? "wall" : "boot");
  }
}
