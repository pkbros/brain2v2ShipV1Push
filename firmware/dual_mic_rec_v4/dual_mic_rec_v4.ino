// =============================================================================
// Brain2 v2: dual_mic_rec v4 — cone-based TDoA owner attribution
// Target: DOIT ESP32-S3 N8R2 + 2x INMP441 (shared I2S) + MicroSD (SPI)
// =============================================================================
//
// WHAT CHANGED FROM v3, AND WHY (measured, not guessed — see
// tools/tdoa_instrument.py and TRACKER.md 2026-10-20)
// -----------------------------------------------------------------------------
// v3 searched the peak only inside k in [-4,+4] (+-83 us) and CLIPPED the
// result to +-81.2 us. The measured owner turn medians are +124..+155 us
// (individual turns reach +190), so 71%
// of owner frames were pinned at the clip. The horizon was simply too small.
//
// MEASURED PORTS (user, calipers 2026-10-20 — mic_position.md). Front-face
// frame: x = wearer's right, y = up, front-face centre = (0,0).
//     front mic (-15, 0) mm      top mic (0, +29) mm      (each +-2 mm)
//   => front mic is 15 mm to the wearer's LEFT and 29 mm below the top mic
//   => baseline 32.6 mm, tilted 27.3 deg from vertical toward the wearer's
//      RIGHT
//   => the largest delay ANY point source can produce is baseline/c =
//      95.2 us.
//
// BUT the field recordings measure the owner at +76..+190 us (turn medians
// +124..+155) — well above that hard bound. The estimator was verified against known delays
// (tools/tdoa_instrument.py: bias +0.1..+1.1 us, per-frame sd 3-4 us on real
// speech), so the excess is NOT a correlation artefact. Table speakers
// (+17 us), room speakers (+13 us) and a friend in front (+20..+44 us) all
// match the measured geometry; only the OWNER'S OWN VOICE carries the extra
// ~55-70 us. The mechanism (body/chest reflection, port path, or
// structure-borne coupling) is UNIDENTIFIED and is what the pending click
// calibration must settle. Consequence: never clip the lag to the geometric
// maximum, and treat the on-device result as a WITNESS, not proof.
//
// v4 therefore:
//   1. searches k in [-12,+12] (+-250 us) and NEVER clips;
//   2. band 300-2000 Hz (4th-order LP). With the measured 32.6 mm baseline
//      the aliasing ceiling is 5.25 kHz, so 3500 Hz would also be safe; the
//      measured difference is 91.2% vs 89.5% (one turn of 57 = noise). Kept
//      at 2000 because that is the validated configuration;
//   3. picks the peak by PROMINENCE over the whole range, not raw argmax;
//   4. aggregates per TURN (median over frames, 300 ms gap closes a turn) —
//      a 50 ms frame is one pitch period at best;
//   5. session-adaptive threshold: max(100 us, session_max * 0.62). The
//      absolute floor is EMPIRICAL (owner turn medians +124..+155 us, friend
//      beside +60 us, friend in front +20..+44 us), NOT geometric;
//   6. logs raw lag + prominence + confidence + edge per frame AND per-turn
//      rows, so the server can re-threshold without a reflash.
//
// THE CONE, WITH THIS BOX'S REAL GEOMETRY
// -----------------------------------------------------------------------------
// A 2-mic pair measures ONE number: the projection of the source direction
// onto the baseline. With the measured ports the baseline points 27.3 deg to
// the wearer's RIGHT of vertical, so the measurement mixes elevation and
// azimuth. Predicted lags (exact spherical geometry, tools/tdoa_instrument.py):
//
//   owner, mouth ~330 mm above pendant          +85 us
//   same-height friend 0.3 m, wearer's RIGHT    +92 us   <-- AMBIGUOUS
//   same-height friend 0.3 m, wearer's LEFT     +36 us
//   friend 0.6 m RIGHT / LEFT              +80 / +5 us
//   friend in front 1.2 m                       +24 us
//   phone on a table                            +14 us
//   room speaker 2 m                             +7 us
//   below the pendant                           -83 us
//
// So everything below, in front, or to the wearer's LEFT is cleanly
// separable — but a same-height person 0.3-0.6 m on the wearer's RIGHT sits
// almost ON the tilted baseline and is geometrically indistinguishable from
// the owner. THIS IS A HARDWARE LIMIT OF THE CURRENT ENCLOSURE, not a tuning
// problem. The 15 mm lateral offset is what costs us: it rotates the
// baseline into the azimuth direction and shortens the useful vertical
// projection.
//
// COMPENSATION — DECIDED 2026-10-20 (user: the mics cannot be re-aligned now)
//   * keep the wide, unclipped search so the measured owner signature is
//     preserved even though it exceeds the geometric bound;
//   * decide per TURN with a SESSION-ADAPTIVE threshold: the absolute lag
//     moves between wearings, the cluster separation does not (80% absolute
//     vs 95% adaptive, pooled);
//   * treat the on-device result as a WITNESS with a known blind side (the
//     wearer's right at 0.3-0.6 m). The authoritative owner decision stays on
//     the server, where the transcript / arbiter / voiceprint join it;
//   * log everything so any mis-tag can be re-examined offline.
//
// FUTURE ENCLOSURE (v2) — recorded so the design is not lost:
//   front mic DIRECTLY BELOW the top mic (DX = 0), vertical separation as
//   large as the box allows (DY >= 45 mm; 60 mm is better), both ports
//   FLUSH (no recessed tube), and all THREE axes measured with calipers.
//   Predicted with the same source model:
//     DX=0 / DY=45 : owner +131 us, friend-right-0.3m +100 us  (gap +31 us)
//     DX=0 / DY=60 : owner +174 us, friend-right-0.3m +134 us  (gap +40 us)
//     today's box  : owner  +85 us, friend-right-0.3m  +92 us  (gap  -7 us)
//
// =============================================================================

#include <Arduino.h>
#include <SPI.h>
#include <SD.h>
#include "ESP_I2S.h"
#include <math.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/queue.h>
#include <freertos/stream_buffer.h>
#include <esp32-hal-psram.h>

// ---- I2S (shared stereo bus, both mics) ----
static const int I2S_SCK = 18;
static const int I2S_WS  = 17;
static const int I2S_SD  = 16;
static const int RATE = 48000;
I2SClass i2s;

// ---- SD (SPI) ----
static const int SD_SCK  = 12;
static const int SD_MISO = 13;
static const int SD_MOSI = 11;
static const int SD_CS   = 10;
SPIClass sdSPI(FSPI);

// -----------------------------------------------------------------------------
// GEOMETRY
// -----------------------------------------------------------------------------
// MEASURED (user, calipers 2026-10-20 — mic_position.md): the front mic sits
// at (-15, 0) mm and the top mic at (0, +29) mm on the front-face frame, so
// the front mic is 15 mm to the wearer's LEFT and 29 mm below the top mic.
// Each number is +-2 mm. DEPTH is also measured: both ports sit 5 mm inside
// the front face on the SAME plane, so DZ = 0. Because both are recessed
// identically, any port/cavity delay is common-mode and cancels.
//
// Note the tension this creates: baseline 32.6 mm caps any true point-source
// delay at 95 us, yet the owner measures +76..+190 us (medians +124..+155).
// The excess is real and source-specific (see the header). Therefore
// MAX_LAG_US is used for LOGGING/ANGLE ESTIMATION ONLY — it must never clip.
//
// ALTERNATE VALID ORIENTATION (DESIGN.md §8 item 6): if the pendant is hung
// rotated ~27 deg so the two ports are vertically aligned in world space,
// the same box becomes DX=0 / DY=-32.6 and the right-side inversion goes
// away (predicted owner +95 us, friend beside either side +72 us). These
// constants are logging-only, so switching them is cosmetic — but do switch
// them if the rotated hang becomes the standard, otherwise the logged angle
// is 27 deg off.
static const float DX_MM = -15.0f;  // front mic lateral offset (+ = wearer's right)
static const float DY_MM = -29.0f;  // front mic is DY below the top mic
static const float DZ_MM = 0.0f;    // UNMEASURED (depth of the two ports)
static const float BASELINE_M = sqrtf(DX_MM * DX_MM + DY_MM * DY_MM + DZ_MM * DZ_MM) / 1000.0f;
static const float SPEED_OF_SOUND = 343.0f;
// Maximum possible delay for a point source (triangle inequality). The
// search range must cover this; the clip must NOT be applied to it.
static const float MAX_LAG_US = (BASELINE_M / SPEED_OF_SOUND) * 1e6f;
static const float SAMPLE_T_US = 1e6f / (float)RATE;

// ---- search window (v3: 5 -> 12) ----
static const int MAX_LAG_CALC = 12;   // compute r_lag for k in [-12, +12]
static const int MAX_LAG_PEAK = 12;   // peak may be anywhere in that range

// ---- classification thresholds ----
// A source below the pendant gives a NEGATIVE delay ("not the owner" for
// free). The owner's mouth sits high, so the owner's delay is normally the
// LARGEST in the session — but the measured geometry says a same-height
// friend 0.3 m to the wearer's RIGHT predicts +92 us vs the owner's +85 us,
// so geometry alone cannot separate that case with this box. What DOES
// separate it in the field data is the owner's ~55-70 us excess (mechanism
// under investigation), which lands the owner turn medians at +124..+155 us.
//
// The absolute value moves between wearings / recordings, so the rule is:
//     thr = max(absolute floor, session_max * relative fraction)
// Measured on the field recordings: absolute-only 80% pooled,
// session-adaptive 91-95% pooled. The plateau is wide (abs 90-110 us and
// rel 0.0-0.62 all score 91.2%), so this is not a knife edge.
static const float OWNER_DELAY_ABS_US = 120.0f;  // EMPIRICAL floor, not geometric
static const float OWNER_DELAY_REL = 0.62f;       // fraction of the session's own max
static const int    MIN_TURN_FRAMES = 4;          // turns shorter than this are not judged
static const float  MIN_CONF = 0.15f;              // logged, not used to gate frames

// ---- near-field gate (added 2026-10-21 after the 7-recording campaign) ----
// The 2026-10-21 field set showed the arrival lag alone CANNOT tell the
// wearer from another source: a laptop at head height 0.5-0.8 m in front and
// a friend at 15-20 cm produced the SAME lag band as the wearer's own voice
// (97.6 % of the decided frames in REC_0006 were false owner). The one
// feature that separates them is the LEVEL DIFFERENCE between the two mics.
// The wearer's mouth (measured 28-34 cm from the pendant, 2026-10-21) sits in
// the TOP mic's lobe, so the top mic hears it clearly louder (+1.6 dB), while
// every other source measured -0.1 .. +0.1 dB. This is an INCIDENCE cue, not
// proximity: a person at 15-20 cm measured 0 dB. It is expected to fail for
// any source directly above the pendant (leaning over the shoulder) - that
// case is still untested.
// Measured on 115 hand-scored turns, leave-one-file-out:
//   lag only            23.5 % of turns wrong
//   lag + this gate     11.3 % of turns wrong
//   false-owner turns   35/83 -> 2/83      wearer recall 93.8 % -> 84.4 %
// It is a witness, not identity.
// Owner needs THREE independent pieces of evidence (2026-10-21 campaign):
//   1. the slice's median lag at or above the session threshold,
//   2. the slice's mean mic level difference >= +0.5 dB (the wearer's mouth
//      sits in the TOP mic's lobe; every other source measured -0.1..+0.1 dB),
//   3. the slice's mean correlation coherence (conf) >= 0.84 - in noise the
//      cross-correlation peak is not trustworthy at all, and a loud road noise
//      reaches the owner's lag band (median 128-137 us) with a random level
//      difference. Measured on 227 hand/scene-scored slices: without the
//      coherence gate 20 slices wrong, with it 10 (and REC_0013 alone goes
//      from 11/43 to 1/43; the other seven files are unchanged).
// It is still a WITNESS: the cost of the gate is a missed owner slice, never
// a false owner.
static const float OWNER_MIN_DIFF_DB = 0.5f;   // turn mean (top-front) level difference
static const float OWNER_MIN_CONF = 0.84f;     // turn mean correlation coherence

// ---- incidence gate (2026-10-22, after the "song playing in the background"
// test where the pendant stayed blue even while the wearer spoke) ----------
// The problem: with a loud background the slice's MEAN level difference mixes
// the background (diff ~ -13 dB) with the wearer's voice (diff ~ +2 dB), and
// the slice's median lag becomes the BACKGROUND's arrival (~+77 us) because the
// background is louder at the mics. Every slice then read "other".
// The fix: apply the level difference PER FRAME - keep only the frames whose
// source sits in the TOP mic's lobe (the wearer's mouth) and take the arrival
// median over those frames. Measured: the wearer's frames keep their real
// signature in noise (+160 us, coherence 0.95) while the background's frames
// are excluded, and the owner slices in the three music recordings went
// 10->17, 0->3 and 9->24. The slice-mean rule stays as the fallback for
// slices with no incidence evidence at all (100 % coverage, 94.3 % vs 94.7 %
// on the 227 scored slices).
static const float OWNER_GATE_DIFF_DB = 0.8f;   // per-frame incidence gate
static const int   OWNER_GATE_MIN_FRAMES = 4;    // 200 ms of evidence needed

// LED: green only if the evidence is sustained, not a single lucky window.
// Measured on the same 7 recordings: false-green frames 15.0 % -> 0.4 %,
// wearer's green 87.5 % -> 69.7 %.
// Decision slice: the unit the device judges. 40 active frames = 2 s.
// A silence gap ends a slice early, but a slice never grows beyond 2 s, so a
// continuous-noise recording is judged in 2 s pieces instead of one giant
// turn (that was the street-test failure: 58.8 s = 1 turn = 1 decision).
static const int TURN_SLICE_FRAMES = 40;
static const int LED_MIN_FRAMES = 10;   // hold the LED state below this

// ---- TDoA DSP ----
static const int WIN_SAMPLES = 2400;   // 50 ms @ 48 kHz
static const int SUB_SAMPLES = 1200;   // 25 ms sub-window
static float buf_front[WIN_SAMPLES];
static float buf_top[WIN_SAMPLES];
static int16_t pcmBuf[WIN_SAMPLES * 2];
static int16_t wavBuf[WIN_SAMPLES * 2];   // gained copy for the card only
static int pcmBufIdx = 0;
static int samp_idx = 0;

// Playback gain for the recorded WAV ONLY. The INMP441 has fixed sensitivity
// and speech at pendant distance lands around -42 dBFS RMS, which is clear but
// far too quiet to listen to without a headphone amp. +18 dB (8x) fixes that.
// The DSP path (bandpass, RMS gate, correlation) deliberately stays on the
// ungained signal, so thresholds and the validated accuracy are unchanged.
static const float WAV_GAIN = 8.0f;

// Soft limiter: only the rare transient above -1 dBFS is bent, so a tap or a
// close "p" cannot turn into a hard digital clip.
static inline int16_t wavSample(int16_t s) {
  float v = (float)s * (WAV_GAIN / 32768.0f);
  if (v > 0.90f)  v = 0.90f + 0.10f * tanhf((v - 0.90f) * 10.0f);
  if (v < -0.90f) v = -0.90f - 0.10f * tanhf((-v - 0.90f) * 10.0f);
  return (int16_t)(v * 32767.0f);
}

// 80 Hz single-pole IIR for the recorded WAV (natural audio)
static const float HP_ALPHA = 0.9896f;
static float hp_xf = 0, hp_yf = 0;
static float hp_xt = 0, hp_yt = 0;

// ---- 2nd-order Biquad ----
struct Biquad {
  float b0, b1, b2, a1, a2;
  float x1, x2, y1, y2;
  void init(float _b0, float _b1, float _b2, float _a1, float _a2) {
    b0 = _b0; b1 = _b1; b2 = _b2; a1 = _a1; a2 = _a2;
    x1 = x2 = y1 = y2 = 0;
  }
  void reset() { x1 = x2 = y1 = y2 = 0; }
  inline float process(float in) {
    float out = b0 * in + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
    x2 = x1; x1 = in;
    y2 = y1; y1 = out;
    return out;
  }
};

// Bandpass 300-2000 Hz.
// The upper corner must stay below the spatial aliasing frequency
// f_alias = c/(2d). With the MEASURED baseline of 32.6 mm that ceiling is
// 5.25 kHz, so 3500 Hz would also be safe; with the earlier (wrong) 50 mm
// assumption it was 3.43 kHz. Measured on the field audio: 300-2000 Hz
// 91.2% vs 300-3500 Hz 89.5% per-turn — one turn of 57, i.e. noise. Kept at
// 2000 because that is the validated configuration.
static Biquad hp300_f, hp300_t;
static Biquad lp2000_f1, lp2000_t1;
static Biquad lp2000_f2, lp2000_t2;

// ---- per-turn aggregation ----
// 1200 frames = 60 s of continuous speech per turn. The old 200 (10 s)
// silently dropped frames from long monologues while the T row still
// reported the full turn length. RAM cost is 9.6 kB (we use 69 kB of 320).
#define TURN_MAX_FRAMES 1200
static float turnLags[TURN_MAX_FRAMES];
static float turnProms[TURN_MAX_FRAMES];
static float sortBuf[TURN_MAX_FRAMES];   // scratch for turn median (not on stack)
static int   turnCount = 0;
static unsigned long turnStartMs = 0;
static unsigned long lastVoiceMs = 0;
static bool  turnOpen = false;
// near-field evidence for the current turn: mean mic level difference (dB)
static float turnDiffSum = 0.0f;
static int   turnDiffN = 0;
static float turnConfSum = 0.0f;   // coherence of the correlation, per slice
static int   turnConfN = 0;
// the INCIDENCE subset of the slice: frames whose source sits in the top
// mic's lobe (diff_db >= OWNER_GATE_DIFF_DB). The owner verdict is computed
// over this subset, so a loud background cannot drag the median down.
static float gateLags[TURN_MAX_FRAMES];
static float gateConfs[TURN_MAX_FRAMES];
static int   gateN = 0;

// session-adaptive reference: the largest credible owner delay seen so far
static float sessionMaxDelayUs = 0.0f;
static float sessionThrUs = OWNER_DELAY_ABS_US;

// audio-position bookkeeping (survives SD hiccups, unlike millis())
static uint32_t audioMs = 0;              // end of the last queued window
static uint32_t turnStartAudioMs = 0;
static uint32_t lastVoiceAudioMs = 0;

// ---- WAV writer ----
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

File wav;                 // writer task only
File csvFile;             // writer task only
volatile uint32_t wavDataLen = 0;   // bytes actually written (writer-owned)
uint32_t wavStartMs   = 0;
uint32_t lastBeatMs   = 0;
uint32_t lastHealthMs = 0;
char wavName[32]      = {0};
char csvName[32]      = {0};
bool recOpen          = false;      // main task: should we queue audio?
static uint32_t ownerFrames = 0;
static uint32_t otherFrames = 0;
static uint32_t totalFrames = 0;

// ---- async SD writer (see the writer section) ----
static const size_t PCM_RING_BYTES = 1024 * 1024;   // 5.3 s at 192 kB/s
static const size_t PCM_TRIGGER    = 16384;
static const size_t TXT_RING_BYTES = 16384;
static const size_t IO_CHUNK       = 16384;
static StaticStreamBuffer_t pcmSB, txtSB;
static uint8_t *pcmStore = nullptr;
static uint8_t  txtStore[TXT_RING_BYTES + 1];
static StreamBufferHandle_t pcmRing = nullptr, txtRing = nullptr;
static QueueHandle_t ioQ = nullptr, ioAckQ = nullptr;
static volatile uint32_t pcmDropped = 0, csvDropped = 0, ioShortWrites = 0, ioLostChunks = 0;
static uint32_t audioFramesQueued = 0;   // main task: windows safely queued
static uint32_t ioLastCheckpoint = 0, ioLastReopen = 0;
static volatile bool wavOpen = false;
enum : uint8_t { IO_OPEN = 1, IO_CLOSE = 2 };
struct IoCmd { uint8_t type; };

// ---- timing policy ----
static const unsigned long SAFE_MS   = 10000UL;
static const unsigned long REOPEN_MS = 60000UL;
static const unsigned long ROTATE_MS = 600000UL;
static const unsigned long TURN_GAP_MS = 300UL;   // silence that closes a turn

// ---- LED ----
static const int PIN_BTN = 7;
static const int PIN_R   = 14;
static const int PIN_G   = 15;
static const int PIN_B   = 9;

// =============================================================================
// LED
// =============================================================================
static void ledOff() {
  digitalWrite(PIN_R, HIGH);
  digitalWrite(PIN_G, HIGH);
  digitalWrite(PIN_B, HIGH);
}

// =============================================================================
// SD helpers
// =============================================================================
static bool isRecName(const char *n) {
  return n[0] == 'R' && n[1] == 'E' && n[2] == 'C' && n[3] == '_';
}

static int nextIndex() {
  int best = 0;
  File root = SD.open("/");
  if (!root) return 1;
  while (true) {
    String path = root.getNextFileName();
    if (path.length() == 0) break;
    const char *full = path.c_str();
    const char *n = (full[0] == '/') ? full + 1 : full;
    if (isRecName(n)) {
      int v = atoi(n + 4);
      if (v > best) best = v;
    }
  }
  root.close();
  return best + 1;
}

static bool patchHeaderToSize(const char *path) {
  File f = SD.open(path, "r+");
  if (!f) return false;
  size_t sz = f.size();
  if (sz < sizeof(WavHeader)) { f.close(); return false; }
  uint32_t actual = (uint32_t)(sz - sizeof(WavHeader));
  uint8_t hdr[sizeof(WavHeader)];
  f.seek(0);
  if (f.read(hdr, sizeof(WavHeader)) != sizeof(WavHeader)) { f.close(); return false; }
  uint32_t hFlen, hData;
  memcpy(&hFlen, hdr + 4, 4);
  memcpy(&hData, hdr + 40, 4);
  if (hData == actual && hFlen == 36 + actual) { f.close(); return true; }
  uint32_t flen = 36 + actual;
  f.seek(4);  f.write((uint8_t*)&flen, 4);
  f.seek(40); f.write((uint8_t*)&actual, 4);
  f.close();
  Serial.printf("# repair %s: header %lu -> patched to %lu\n", path, hData, actual);
  return true;
}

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
    if (isRecName(n) && ln > 4 && strcmp(n + ln - 4, ".wav") == 0) {
      char p[32]; snprintf(p, sizeof(p), "/%s", n);
      File f = SD.open(p, FILE_READ);
      if (f) {
        size_t sz = f.size(); f.close();
        if (sz < sizeof(WavHeader)) {
          SD.remove(p);
          Serial.printf("# repair: dropped stub %s\n", p);
          continue;
        }
      }
      int v = atoi(n + 4);
      if (v > best) { best = v; snprintf(newest, sizeof(newest), "/%s", n); }
    }
  }
  root.close();
  if (newest[0]) {
    patchHeaderToSize(newest);
    Serial.println("# repair: newest file verified/patched");
  }
}

// =============================================================================
// ASYNC SD WRITER (core 0)
// -----------------------------------------------------------------------------
// Root cause of the 2026-10-20 lost audio: the record loop was paced by
// blocking I2S reads, and every SD write happened *inside* that loop. A window
// took 50 ms of audio + ~40 ms of processing/SD, so the 30 ms DMA ring
// overflowed on every window: 46% of the samples never reached the card (and
// 30 windows at the end of one file were lost outright).
//
// Now the loop only memcpy's each 50 ms window into a PSRAM ring (1 MB = 5.3 s
// of slack) and this task drains it to the card. The loop never touches SD, so
// a slow card can no longer starve the I2S. If the ring EVER fills, that is
// counted and printed (drop=) instead of silently losing audio.
// =============================================================================
static void ioPatchLocked() {
  if (!wav) return;
  uint32_t flen = 36 + wavDataLen;
  wav.seek(4);  wav.write((uint8_t*)&flen, 4);
  wav.seek(40); wav.write((uint8_t*)&wavDataLen, 4);
  wav.flush();
  wav.seek(wav.size());
  if (csvFile) csvFile.flush();
}

static void ioOpenLocked() {
  int seq = nextIndex();
  snprintf(wavName, sizeof(wavName), "/REC_%04d_%lu.wav", seq, millis());
  strncpy(csvName, wavName, sizeof(csvName) - 1);
  csvName[sizeof(csvName) - 1] = 0;
  char *dot = strrchr(csvName, '.');
  if (dot) strcpy(dot, ".csv");

  wav = SD.open(wavName, FILE_WRITE);
  if (!wav) {
    Serial.println("# ERROR: SD create failed (writer)");
    wavOpen = false;
    return;
  }
  WavHeader h;
  wav.write((uint8_t*)&h, sizeof(h));
  wav.close();
  wav = SD.open(wavName, "r+");
  if (!wav) {
    Serial.println("# ERROR: SD r+ open failed (writer)");
    wavOpen = false;
    return;
  }
  wav.seek(wav.size());
  wavDataLen = 0;

  csvFile = SD.open(csvName, FILE_WRITE);
  if (csvFile) {
    csvFile.println("# brain2v2 dual_mic_rec v4 TDoA telemetry (measured ports, cone model)");
    csvFile.printf("# dx_mm=%.1f dy_mm=%.1f dz_mm=%.1f baseline_mm=%.1f max_lag_us=%.1f rate=%d search=+-%.0fus band=300-2000\n",
                   DX_MM, DY_MM, DZ_MM, BASELINE_M * 1000, MAX_LAG_US, RATE,
                   MAX_LAG_PEAK * SAMPLE_T_US);
    csvFile.println("# F,t_ms,rms_front,rms_top,diff_db,lag_raw_us,prom,conf,edge,active,a_ms,drop");
    csvFile.println("# T,start_ms,end_ms,frames,lag_med_us,lag_p25_us,lag_p75_us,prom,owner,thr_us,a_start_ms,a_end_ms,diff_db,conf,gate_frames");
    csvFile.flush();
  }
  wavOpen = true;
  ioLastCheckpoint = ioLastReopen = millis();
  Serial.printf("# rec open %s\n", wavName);
}

static void ioDrainLocked(uint8_t *chunk) {
  // Everything queued BEFORE a close belongs to this file. Drain fully.
  xStreamBufferSetTriggerLevel(pcmRing, 1);
  size_t n;
  while ((n = xStreamBufferReceive(pcmRing, chunk, IO_CHUNK, 0)) > 0) {
    if (wav) {
      size_t w = wav.write(chunk, n);
      wavDataLen += w;
      if (w != n) ioShortWrites = ioShortWrites + 1;
    }
  }
  xStreamBufferSetTriggerLevel(pcmRing, PCM_TRIGGER);
  if (csvFile) {
    while ((n = xStreamBufferReceive(txtRing, chunk, IO_CHUNK, 0)) > 0) {
      csvFile.write(chunk, n);
    }
  }
}

static void ioCloseLocked(uint8_t *chunk) {
  if (!wavOpen) return;
  ioDrainLocked(chunk);
  ioPatchLocked();
  wav.close();
  if (csvFile) { csvFile.flush(); csvFile.close(); }
  wavOpen = false;
  Serial.printf("# rec closed %s bytes=%lu short=%lu drops=%lu\n",
                wavName, (unsigned long)wavDataLen,
                (unsigned long)ioShortWrites, (unsigned long)pcmDropped);
}

static void ioReopenLocked() {
  if (!wavOpen || !wav) return;
  ioPatchLocked();
  wav.close();
  wav = SD.open(wavName, "r+");
  if (!wav) { Serial.println("# ERROR: reopen failed"); wavOpen = false; return; }
  wav.seek(wav.size());
  if (csvFile) {
    csvFile.close();
    csvFile = SD.open(csvName, FILE_APPEND);
  }
  ioLastReopen = millis();
  Serial.println("# rec reopen (commit point)");
}

static void sdWriterTask(void *arg) {
  (void)arg;
  uint8_t *chunk = (uint8_t*)malloc(IO_CHUNK);
  if (!chunk) {
    Serial.println("# ERROR: writer chunk alloc failed");
    vTaskDelete(NULL);
    return;
  }
  for (;;) {
    IoCmd c;
    while (xQueueReceive(ioQ, &c, 0) == pdTRUE) {
      if (c.type == IO_CLOSE) {
        ioCloseLocked(chunk);
        if (ioAckQ) xQueueSend(ioAckQ, &c, 0);
      } else {
        if (wavOpen) ioCloseLocked(chunk);
        ioOpenLocked();
      }
    }

    // 16 kB trigger => ~85 ms batches, few card transactions. While no file
    // is open (start / rotate), poll faster so the OPEN command is not stuck
    // behind audio that has nowhere to go.
    size_t n = xStreamBufferReceive(pcmRing, chunk, IO_CHUNK,
                                    pdMS_TO_TICKS(wavOpen ? 100 : 10));
    if (n && !wavOpen) {
      // The OPEN may be queued behind this data (start/rotate). Process it
      // now, then the chunk belongs to the new file.
      IoCmd c2;
      while (xQueueReceive(ioQ, &c2, 0) == pdTRUE) {
        if (c2.type == IO_OPEN) ioOpenLocked();
        else if (ioAckQ) xQueueSend(ioAckQ, &c2, 0);
      }
    }
    if (n && wavOpen && wav) {
      size_t w = wav.write(chunk, n);
      wavDataLen += w;
      if (w != n) ioShortWrites = ioShortWrites + 1;
    } else if (n) {
      ioLostChunks = ioLostChunks + 1;   // no file: should not happen
    }
    size_t t = xStreamBufferReceive(txtRing, chunk, IO_CHUNK, 0);
    if (t && csvFile) csvFile.write(chunk, t);

    if (wavOpen) {
      unsigned long now = millis();
      if (now - ioLastCheckpoint > SAFE_MS) { ioPatchLocked(); ioLastCheckpoint = now; }
      if (now - ioLastReopen > REOPEN_MS) { ioReopenLocked(); ioLastReopen = now; }
    }
  }
}

// ---- main-task side of the writer ----
static void csvLine(const char *fmt, ...) {
  char buf[192];
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(buf, sizeof(buf), fmt, ap);
  va_end(ap);
  size_t n = strlen(buf);
  if (!txtRing || xStreamBufferSpacesAvailable(txtRing) < n) { csvDropped = csvDropped + 1; return; }
  xStreamBufferSend(txtRing, buf, n, 0);
}

static bool pushPcm(const uint8_t *data, size_t len) {
  if (!pcmRing) return false;
  if (xStreamBufferSpacesAvailable(pcmRing) < len) { pcmDropped = pcmDropped + 1; return false; }
  if (xStreamBufferSend(pcmRing, data, len, 0) != len) { pcmDropped = pcmDropped + 1; return false; }
  audioFramesQueued++;
  audioMs = audioFramesQueued * (uint32_t)(WIN_SAMPLES * 1000.0f / RATE);
  return true;
}

// =============================================================================
// TURN bookkeeping
// =============================================================================
static void turnReset() {
  turnCount = 0;
  turnOpen = false;
  turnStartMs = 0;
  turnDiffSum = 0.0f;
  turnDiffN = 0;
  turnConfSum = 0.0f;
  turnConfN = 0;
  gateN = 0;
}

// Owner decision over the INCIDENCE subset of the slice. Returns false when
// there is not enough evidence (the caller then falls back to the slice means).
static bool gateOwner(int n, float thr) {
  if (n < OWNER_GATE_MIN_FRAMES) return false;
  memcpy(sortBuf, gateLags, n * sizeof(float));
  for (int i = 1; i < n; i++) {          // insertion sort, small N
    float v = sortBuf[i];
    int j = i - 1;
    while (j >= 0 && sortBuf[j] > v) { sortBuf[j + 1] = sortBuf[j]; j--; }
    sortBuf[j + 1] = v;
  }
  float med = sortBuf[n / 2];
  float csum = 0.0f;
  for (int i = 0; i < n; i++) csum += gateConfs[i];
  return (med >= thr) && ((csum / n) >= OWNER_MIN_CONF);
}

// Close the current turn: median lag, then classify against the
// session-adaptive threshold and light the LED.
//
// keepOpen=true closes the DECISION SLICE but keeps collecting, so that a
// continuous-noise recording (where the activity gate never drops and the
// silence-gated turn would swallow the whole file) is judged in 2 s pieces
// instead of one giant turn. That was the street test failure: REC_0008 was
// 58.8 s of ONE turn, one median, all blue.
static void turnClose(bool keepOpen = false) {
  if (!turnOpen || turnCount < MIN_TURN_FRAMES) {
    if (keepOpen && turnOpen) {
      turnCount = 0;
      turnDiffSum = 0.0f;
      turnDiffN = 0;
      turnConfSum = 0.0f;
      turnConfN = 0;
      gateN = 0;
      turnStartMs = millis();
      turnStartAudioMs = (audioMs > 50) ? (audioMs - 50) : 0;
    } else {
      turnReset();
    }
    return;
  }
  // sort a copy in a STATIC scratch buffer: 1200 floats would overflow the
  // 8 kB loop-task stack if we put it on the stack.
  memcpy(sortBuf, turnLags, turnCount * sizeof(float));
  for (int i = 1; i < turnCount; i++) {      // insertion sort, small N
    float v = sortBuf[i];
    int j = i - 1;
    while (j >= 0 && sortBuf[j] > v) { sortBuf[j + 1] = sortBuf[j]; j--; }
    sortBuf[j + 1] = v;
  }
  float med = sortBuf[turnCount / 2];
  float p25 = sortBuf[turnCount / 4];
  float p75 = sortBuf[(turnCount * 3) / 4];
  // prom: median too, matching tools/tdoa_fwsim.py (not the mean)
  memcpy(sortBuf, turnProms, turnCount * sizeof(float));
  for (int i = 1; i < turnCount; i++) {
    float v = sortBuf[i];
    int j = i - 1;
    while (j >= 0 && sortBuf[j] > v) { sortBuf[j + 1] = sortBuf[j]; j--; }
    sortBuf[j + 1] = v;
  }
  float prom = sortBuf[turnCount / 2];

  // session reference: the largest credible delay seen this session
  if (med > sessionMaxDelayUs) {
    sessionMaxDelayUs = med;
    sessionThrUs = fmaxf(OWNER_DELAY_ABS_US, sessionMaxDelayUs * OWNER_DELAY_REL);
  }

  // Owner needs THREE pieces of evidence (see OWNER_MIN_DIFF_DB above):
  //   1. the slice's median lag at or above the session threshold,
  //   2. the slice's mean mic level difference (the wearer's mouth is in the
  //      top mic's lobe; a friend at 15-20 cm or a laptop in front is not),
  //   3. the slice's mean correlation coherence: in noise the correlation peak
  //      is meaningless, and loud road noise reaches the owner's lag band.
  float diffMean = turnDiffN ? (turnDiffSum / turnDiffN) : 0.0f;
  float confMean = turnConfN ? (turnConfSum / turnConfN) : 0.0f;
  // slice-mean rule (fallback when the slice has no incidence evidence)
  bool sliceOwner = (med >= sessionThrUs) && (diffMean >= OWNER_MIN_DIFF_DB)
                    && (confMean >= OWNER_MIN_CONF);
  // incidence-gated rule (primary): the arrival median over the frames whose
  // source is in the top mic's lobe, so a loud background cannot drag it down
  bool isOwner = (gateN >= OWNER_GATE_MIN_FRAMES) ? gateOwner(gateN, sessionThrUs)
                                                    : sliceOwner;
  if (isOwner) ownerFrames += turnCount; else otherFrames += turnCount;
  totalFrames += turnCount;
  // The turn ENDS at the last active frame, not at the moment the 300 ms
  // gap expired — otherwise every T row is ~350 ms longer than the speech
  // and does not line up with ear-labelled ground truth.
  unsigned long endMs = (lastVoiceMs > wavStartMs) ? (lastVoiceMs - wavStartMs) : 0;

  // routed through the writer; never blocks the record loop
  csvLine("T,%lu,%lu,%d,%.1f,%.1f,%.1f,%.4f,%d,%.1f,%lu,%lu,%.2f,%.3f,%d\n",
          (unsigned long)(turnStartMs - wavStartMs), endMs,
          turnCount, med, p25, p75, prom, isOwner ? 1 : 0, sessionThrUs,
          (unsigned long)turnStartAudioMs, (unsigned long)lastVoiceAudioMs,
          diffMean, confMean, gateN);
  Serial.printf("# turn %lu-%lums n=%d lag=%.1fus (thr %.1f) diff=%+.2fdB conf=%.3f "
                "gate=%d prom=%.3f -> %s\n",
                (unsigned long)(turnStartMs - wavStartMs), endMs,
                turnCount, med, sessionThrUs, diffMean, confMean, gateN, prom,
                isOwner ? "OWNER" : "other");

  if (isOwner) {
    digitalWrite(PIN_G, LOW);
    digitalWrite(PIN_B, HIGH);
  } else {
    digitalWrite(PIN_B, LOW);
    digitalWrite(PIN_G, HIGH);
  }
  if (keepOpen) {
    // start the next slice immediately; the LED state is kept (no flicker)
    turnCount = 0;
    turnDiffSum = 0.0f;
    turnDiffN = 0;
    turnConfSum = 0.0f;
    turnConfN = 0;
    gateN = 0;
    turnStartMs = millis();
    turnStartAudioMs = (audioMs > 50) ? (audioMs - 50) : 0;
  } else {
    turnReset();
  }
}


// =============================================================================
// open / close
// =============================================================================
static void openRec() {
  wavDataLen      = 0;
  wavStartMs      = millis();
  ownerFrames     = 0;
  otherFrames     = 0;
  totalFrames     = 0;
  audioMs         = 0;
  audioFramesQueued = 0;
  samp_idx        = 0;
  pcmBufIdx       = 0;
  hp_xf = 0; hp_yf = 0; hp_xt = 0; hp_yt = 0;
  hp300_f.reset(); hp300_t.reset();
  lp2000_f1.reset(); lp2000_t1.reset();
  lp2000_f2.reset(); lp2000_t2.reset();
  sessionMaxDelayUs = 0;
  sessionThrUs = OWNER_DELAY_ABS_US;
  turnReset();
  recOpen = true;
  IoCmd c{IO_OPEN};
  xQueueSend(ioQ, &c, portMAX_DELAY);
}

static void closeRec(const char *why) {
  if (!recOpen) return;
  recOpen = false;
  unsigned long now = millis();
  turnClose();
  IoCmd c{IO_CLOSE};
  xQueueSend(ioQ, &c, portMAX_DELAY);
  IoCmd ack;
  if (xQueueReceive(ioAckQ, &ack, pdMS_TO_TICKS(8000)) != pdTRUE) {
    Serial.println("# WARN: writer did not ack close");
  }
  Serial.printf("# rec stop %s dur=%lus bytes=%lu owner=%lu other=%lu drops=%lu\n",
                why, (now - wavStartMs) / 1000, (unsigned long)wavDataLen,
                (unsigned long)ownerFrames, (unsigned long)otherFrames,
                (unsigned long)pcmDropped);
}

// =============================================================================
// TDoA DSP: one 50 ms window
// =============================================================================
static void processWindow(bool queued) {
  unsigned long now_ms = millis() - wavStartMs;

  // FLOAT, not double. The ESP32-S3 has no FP64 unit: every double multiply/
  // add was a soft-float call. The 25-lag correlation alone is ~29k MACs, i.e.
  // tens of milliseconds per window - a large part of the 40 ms overrun that
  // dropped 46% of the field audio. float32 is more than enough for signals
  // normalised to +-1.
  float sq_f = 0, sq_t = 0;
  float e_sub0 = 0, e_sub1 = 0;
  for (int i = 0; i < WIN_SAMPLES; i++) {
    float nat_f = (float)pcmBuf[i * 2]     / 32767.0f;
    float nat_t = (float)pcmBuf[i * 2 + 1] / 32767.0f;
    sq_f += nat_f * nat_f;
    sq_t += nat_t * nat_t;
    float we = buf_front[i] * buf_front[i] + buf_top[i] * buf_top[i];
    if (i < SUB_SAMPLES) e_sub0 += we; else e_sub1 += we;
  }
  float rms_f = sqrtf(sq_f / WIN_SAMPLES);
  float rms_t = sqrtf(sq_t / WIN_SAMPLES);
  float diff_db = 20.0f * log10f((rms_t + 1e-6f) / (rms_f + 1e-6f));

  // pick the 25 ms half with the most energy (the transient)
  const float *sub_f = (e_sub0 >= e_sub1) ? &buf_front[0] : &buf_front[SUB_SAMPLES];
  const float *sub_t = (e_sub0 >= e_sub1) ? &buf_top[0]   : &buf_top[SUB_SAMPLES];

  float sub_sq_f = 0, sub_sq_t = 0;
  for (int i = 0; i < SUB_SAMPLES; i++) {
    sub_sq_f += sub_f[i] * sub_f[i];
    sub_sq_t += sub_t[i] * sub_t[i];
  }

  // cross-correlation over the FULL search range
  static const int NUM_LAGS = 2 * MAX_LAG_CALC + 1;
  float r_lag[NUM_LAGS];
  for (int k = -MAX_LAG_CALC; k <= MAX_LAG_CALC; k++) {
    float cc = 0;
    for (int n = MAX_LAG_CALC; n < SUB_SAMPLES - MAX_LAG_CALC; n++) {
      cc += sub_f[n + k] * sub_t[n];
    }
    r_lag[k + MAX_LAG_CALC] = cc;
  }

  // peak over the whole range, then PROMINENCE over the rest
  int k_peak = 0;
  float max_r = -1e20f;
  for (int k = -MAX_LAG_PEAK; k <= MAX_LAG_PEAK; k++) {
    float val = r_lag[k + MAX_LAG_CALC];
    if (val > max_r) { max_r = val; k_peak = k; }
  }
  float second = -1e20f;
  for (int k = -MAX_LAG_PEAK; k <= MAX_LAG_PEAK; k++) {
    if (k == k_peak) continue;
    float val = r_lag[k + MAX_LAG_CALC];
    if (val > second) second = val;
  }

  float denom = sqrtf(sub_sq_f * sub_sq_t) + 1e-12f;
  float conf = max_r / denom;
  if (conf < 0.0f) conf = 0.0f;
  if (conf > 1.0f) conf = 1.0f;
  // Prominence in NORMALIZED units (same scale as conf), so the
  // threshold is unit-independent.
  float prom = (max_r - second) / denom;

  // 3-point parabolic sub-sample refine.
  // NOTE: only valid when the peak is NOT on the search edge. An edge
  // peak means the true delay may lie outside the window, so neither the
  // position nor the prominence can be trusted -> frame marked invalid.
  float tau_samples = (float)k_peak;
  int idx = k_peak + MAX_LAG_CALC;
  bool edge_peak = (k_peak <= -MAX_LAG_PEAK) || (k_peak >= MAX_LAG_PEAK);
  if (!edge_peak) {
    float y0 = r_lag[idx - 1];
    float y1 = r_lag[idx];
    float y2 = r_lag[idx + 1];
    float div = y0 - 2.0f * y1 + y2;
    if (fabsf(div) > 1e-9f) {
      float delta = 0.5f * (y0 - y2) / div;
      if (delta >= -0.5f && delta <= 0.5f) tau_samples += delta;
    }
  }
  // NOTE: no clip to MAX_LAG_US. The raw value is logged so the server
  // can re-threshold; the triangle-inequality bound is a model, not a
  // measurement, and the whole point of v4 is to let the data speak.
  float lag_us = tau_samples * SAMPLE_T_US;

  bool is_active = (rms_f >= 0.006f || rms_t >= 0.006f);
  // NO per-frame validity gate. Measured: the correlation peak in a real
  // room is a broad ridge (normalized prominence 0.003-0.05), so any
  // per-frame prominence gate rejects ~99% of frames and leaves nothing
  // to aggregate. The decision is made on the per-TURN median instead.
  // prom/conf/edge are LOGGED so the server can filter offline.
  bool valid = is_active;

  // ---- per-turn accumulation ----
  if (valid) {
    if (!turnOpen) {
      turnOpen = true;
      turnStartMs = millis();
      turnStartAudioMs = (audioMs > 50) ? (audioMs - 50) : 0;
      turnCount = 0;
      turnDiffSum = 0.0f;
      turnDiffN = 0;
      turnConfSum = 0.0f;
      turnConfN = 0;
      gateN = 0;
    }
    if (turnCount < TURN_MAX_FRAMES) {
      turnLags[turnCount] = lag_us;
      turnProms[turnCount] = prom;
      turnCount++;
    }
    turnDiffSum += diff_db;
    turnDiffN++;
    turnConfSum += conf;
    turnConfN++;
    // incidence subset: the frames whose source is in the TOP mic's lobe
    if (diff_db >= OWNER_GATE_DIFF_DB && gateN < TURN_MAX_FRAMES) {
      gateLags[gateN] = lag_us;
      gateConfs[gateN] = conf;
      gateN++;
    }
    lastVoiceMs = millis();
    lastVoiceAudioMs = audioMs;
    // A decision slice never exceeds 2 s: in continuous noise the silence gap
    // never arrives, and one giant turn would decide the whole recording on
    // one median (REC_0008: 58.8 s -> 1 turn -> all blue).
    if (turnCount >= TURN_SLICE_FRAMES) turnClose(true);
  } else if (turnOpen && (millis() - lastVoiceMs) > TURN_GAP_MS) {
    turnClose();
  }

  // ---- CSV (per frame) ----
  // a_ms is the AUDIO position (end of this 50 ms window), not millis.
  // drop=1 means the audio for this frame never reached the card.
  csvLine("F,%lu,%.5f,%.5f,%.2f,%.1f,%.4f,%.3f,%d,%d,%lu,%d\n",
          now_ms, rms_f, rms_t, diff_db, lag_us, prom, conf,
          edge_peak ? 1 : 0, is_active ? 1 : 0,
          (unsigned long)audioMs, queued ? 0 : 1);

  // LED = the live verdict of the CURRENT decision slice: the same two
  // statistics the T row carries (the slice's median lag and its mean mic
  // level difference), computed on the frames collected so far. Below
  // LED_MIN_FRAMES the LED holds its previous state, so a slice boundary
  // never makes the pendant flicker.
  // Measured on the campaign: false-green frames 15.0 % -> 0.0 %.
  if (turnOpen && turnCount >= LED_MIN_FRAMES) {
    memcpy(sortBuf, turnLags, turnCount * sizeof(float));
    for (int i = 1; i < turnCount; i++) {
      float v = sortBuf[i]; int j = i - 1;
      while (j >= 0 && sortBuf[j] > v) { sortBuf[j + 1] = sortBuf[j]; j--; }
      sortBuf[j + 1] = v;
    }
    float med = sortBuf[turnCount / 2];
    float dmean = turnDiffN ? (turnDiffSum / turnDiffN) : 0.0f;
    float cmean = turnConfN ? (turnConfSum / turnConfN) : 0.0f;
    bool green;
    if (gateN >= OWNER_GATE_MIN_FRAMES) {
      green = gateOwner(gateN, sessionThrUs);      // incidence-gated (primary)
    } else {
      green = (med >= sessionThrUs) && (dmean >= OWNER_MIN_DIFF_DB)
              && (cmean >= OWNER_MIN_CONF);        // slice means (fallback)
    }
    if (green) { digitalWrite(PIN_G, LOW); digitalWrite(PIN_B, HIGH); }
    else { digitalWrite(PIN_B, LOW); digitalWrite(PIN_G, HIGH); }
  } else if (!turnOpen) {
    digitalWrite(PIN_G, HIGH);
    digitalWrite(PIN_B, HIGH);
  }

  if (is_active) totalFrames++;   // active 50 ms windows, for the stat line
}

// =============================================================================
// sample feed
// =============================================================================
static void feedSample(int32_t raw_front, int32_t raw_top) {
  float in_f = (float)(raw_front >> 8) / 8388608.0f;
  float in_t = (float)(raw_top >> 8) / 8388608.0f;

  hp_yf = (in_f - hp_xf) + HP_ALPHA * hp_yf; hp_xf = in_f;
  hp_yt = (in_t - hp_xt) + HP_ALPHA * hp_yt; hp_xt = in_t;

  float h3_f = hp300_f.process(hp_yf);
  float h3_t = hp300_t.process(hp_yt);
  float bp_f = lp2000_f2.process(lp2000_f1.process(h3_f));
  float bp_t = lp2000_t2.process(lp2000_t1.process(h3_t));

  buf_front[samp_idx] = bp_f;
  buf_top[samp_idx]   = bp_t;

  int32_t s_f = (int32_t)(hp_yf * 32767.0f);
  int32_t s_t = (int32_t)(hp_yt * 32767.0f);
  if (s_f > 32767)  s_f = 32767;
  if (s_f < -32768) s_f = -32768;
  if (s_t > 32767)  s_t = 32767;
  if (s_t < -32768) s_t = -32768;
  pcmBuf[pcmBufIdx++] = (int16_t)s_f;
  pcmBuf[pcmBufIdx++] = (int16_t)s_t;

  samp_idx++;
  if (samp_idx >= WIN_SAMPLES) {
    if (recOpen) {
      // Gain only the copy that goes to the card; pcmBuf stays raw for the
      // DSP (RMS gate, diff_db, correlation) so nothing in the estimator moves.
      for (int k = 0; k < pcmBufIdx; k++) wavBuf[k] = wavSample(pcmBuf[k]);
      bool queued = pushPcm((const uint8_t*)wavBuf, (size_t)pcmBufIdx * 2);
      processWindow(queued);
    }
    samp_idx = 0;
    pcmBufIdx = 0;
  }
}

// =============================================================================
// button
// =============================================================================
static bool btnDown = false;
static unsigned long btnDownMs = 0;

// channel-alignment carry (see loop)
static int32_t carryWord = 0;
static bool haveCarry = false;

// =============================================================================
// setup / loop
// =============================================================================
static void haltBlink(int n, const char *msg) {
  // Distinct blink counts so a field failure is readable without a serial log:
  // 1 = SD, 2 = I2S, 3 = PSRAM ring, 4 = writer primitives.
  Serial.printf("# HALT: %s\n", msg);
  for (;;) {
    for (int i = 0; i < n; i++) {
      digitalWrite(PIN_R, LOW);  delay(180);
      digitalWrite(PIN_R, HIGH); delay(180);
    }
    delay(1200);
  }
}

void setup() {
  Serial.begin(115200);
  unsigned long t0 = millis();
  while (!Serial && millis() - t0 < 3000) { delay(10); }
  Serial.printf("# psram: found=%d size=%u bytes\n", (int)psramFound(), (unsigned)ESP.getPsramSize());
  Serial.println("# brain2v2 dual_mic_rec v4 - cone TDoA owner attribution");
  Serial.printf("# ports: front(%.0f,%.0f,%.0f)mm vs top=origin -> baseline %.1fmm, tilt %.1fdeg\n",
                DX_MM, DY_MM, DZ_MM, BASELINE_M * 1000,
                atan2f(fabsf(DX_MM), fabsf(DY_MM)) * 57.2958f);
  Serial.printf("# max_lag=%.1fus (+-%.2f samples)  search=+-%d samples (+-%.0f us)\n",
                MAX_LAG_US, MAX_LAG_US / SAMPLE_T_US, MAX_LAG_PEAK,
                MAX_LAG_PEAK * SAMPLE_T_US);
  Serial.printf("# band=300-2000Hz abs_thr=%.0fus rel=%.2f (empirical, not geometric)\n",
                OWNER_DELAY_ABS_US, OWNER_DELAY_REL);
  Serial.println("# measured ports are authoritative; the on-device verdict is a WITNESS.");

  pinMode(PIN_BTN, INPUT_PULLUP);
  pinMode(PIN_R, OUTPUT);
  pinMode(PIN_G, OUTPUT);
  pinMode(PIN_B, OUTPUT);
  ledOff();

  // 300 Hz high-pass (2nd order biquad) + 2x 2000 Hz low-pass (4th order)
  hp300_f.init(0.972614f, -1.945228f, 0.972614f, -1.944478f, 0.945978f);
  hp300_t.init(0.972614f, -1.945228f, 0.972614f, -1.944478f, 0.945978f);
  lp2000_f1.init(0.014401f, 0.028803f, 0.014401f, -1.632991f, 0.690596f);
  lp2000_t1.init(0.014401f, 0.028803f, 0.014401f, -1.632991f, 0.690596f);
  lp2000_f2.init(0.014401f, 0.028803f, 0.014401f, -1.632991f, 0.690596f);
  lp2000_t2.init(0.014401f, 0.028803f, 0.014401f, -1.632991f, 0.690596f);

  sdSPI.begin(SD_SCK, SD_MISO, SD_MOSI, SD_CS);
  // 4 MHz, deliberately. The async writer needs ~0.2 MB/s and 16 kB batches
  // give it ~0.4 MB/s at this clock, so there is no reason to run the bus at
  // its margin. 20 MHz was tried on 2026-10-20 and this card/wiring did not
  // mount. Retry 3x: some cards need a moment after power-up.
  bool sdOk = false;
  for (int attempt = 0; attempt < 3 && !sdOk; attempt++) {
    sdOk = SD.begin(SD_CS, sdSPI, 4000000);
    if (!sdOk) { SD.end(); delay(250); }
  }
  if (!sdOk) haltBlink(1, "SD mount failed (card absent/unseated, or not FAT32)");
  Serial.println("# ok: SD mounted (SPI 4 MHz)");

  i2s.setPins(I2S_SCK, I2S_WS, -1, I2S_SD);
  if (!i2s.begin(I2S_MODE_STD, RATE, I2S_DATA_BIT_WIDTH_32BIT,
                 I2S_SLOT_MODE_STEREO, I2S_STD_SLOT_BOTH)) {
    haltBlink(2, "I2S 48kHz stereo init failed");
  }

  // ambient self-test (2 s)
  int32_t tb[256];
  double sf = 0, st = 0; long cnt = 0;
  unsigned long t1 = millis();
  while (millis() - t1 < 2000) {
    size_t n = i2s.readBytes((char*)tb, sizeof(tb)) / 4;
    for (size_t i = 0; i + 1 < n; i += 2) {
      double a = (tb[i] >> 8) / 8388608.0;
      double b = (tb[i + 1] >> 8) / 8388608.0;
      sf += a * a; st += b * b; cnt++;
    }
  }
  double af = cnt > 0 ? sqrt(sf / cnt) : 0;
  double at = cnt > 0 ? sqrt(st / cnt) : 0;
  Serial.printf("# ambient_front=%.6f %s\n", af, af < 0.0001 ? "SILENT!" : "ok");
  Serial.printf("# ambient_top=%.6f %s\n", at, at < 0.0001 ? "SILENT!" : "ok");
  if (af >= 0.0001 && at >= 0.0001) {
    Serial.println("# ok: BOTH mics alive");
    for (int k = 0; k < 2; k++) { digitalWrite(PIN_G, LOW); delay(100); ledOff(); delay(100); }
  }

  bootRepair();

  // ---- async writer: ring in PSRAM (fallback to a smaller heap ring) ----
  size_t pcmBytes = PCM_RING_BYTES;
  if (psramFound()) pcmStore = (uint8_t*)ps_malloc(pcmBytes + 1);
  if (!pcmStore) {
    pcmBytes = 128 * 1024;   // 0.66 s of slack; 256 kB does not fit the heap
    pcmStore = (uint8_t*)malloc(pcmBytes + 1);
    Serial.println("# WARN: PSRAM ring unavailable, using 128 kB heap ring");
  }
  if (!pcmStore) haltBlink(3, "cannot allocate PCM ring");
  pcmRing = xStreamBufferCreateStatic(pcmBytes, PCM_TRIGGER, pcmStore, &pcmSB);
  txtRing = xStreamBufferCreateStatic(TXT_RING_BYTES, 1, txtStore, &txtSB);
  ioQ = xQueueCreate(8, sizeof(IoCmd));
  ioAckQ = xQueueCreate(1, sizeof(IoCmd));
  if (!pcmRing || !txtRing || !ioQ || !ioAckQ) haltBlink(4, "writer primitives failed");
  xTaskCreatePinnedToCore(sdWriterTask, "sdw", 6144, nullptr, 1, nullptr, 0);
  Serial.printf("# ok: async SD writer on core 0, ring %u kB (%.1f s)\n",
                (unsigned)(pcmBytes / 1024),
                (float)pcmBytes / (RATE * 4.0f));

  lastBeatMs = millis();
  lastHealthMs = millis();

  openRec();
  Serial.println("# auto-recording started. Green=Owner, Blue=Other. Red pulse=alive.");
}

void loop() {
  int32_t raw[256];
  size_t n = i2s.readBytes((char*)raw, sizeof(raw)) / 4;  // int32 words (L,R,L,R...)
  unsigned long now = millis();

  // CHANNEL ALIGNMENT GUARD. The stream is interleaved L,R. If a read ever
  // returns an ODD number of words, the next read would start on the other
  // channel and every lag after that is a sign-flipped garbage value. Carry
  // the leftover word into the next iteration instead.
  size_t i = 0;
  if (haveCarry) {
    if (n > 0) { feedSample(carryWord, raw[0]); i = 1; }
    haveCarry = false;
  }
  for (; i + 1 < n; i += 2) {
    feedSample(raw[i], raw[i + 1]);
  }
  if (i < n) { carryWord = raw[i]; haveCarry = true; }

  if (recOpen) {
    if (now - wavStartMs > ROTATE_MS) {
      closeRec("rotate");
      openRec();
    }
  }

  // health: audio seconds queued vs wall seconds. If `audio` lags `wall` or
  // `drop` grows, the card is not keeping up and the recording is incomplete.
  if (now - lastHealthMs > 5000) {
    lastHealthMs = now;
    Serial.printf("# health wall=%lus audio=%.1fs ring=%luB drop=%lu lost=%lu csv_drop=%lu short=%lu\n",
                  (now - wavStartMs) / 1000, audioMs / 1000.0f,
                  (unsigned long)(pcmRing ? xStreamBufferBytesAvailable(pcmRing) : 0),
                  (unsigned long)pcmDropped, (unsigned long)ioLostChunks,
                  (unsigned long)csvDropped, (unsigned long)ioShortWrites);
  }

  // button: single press toggles record/stop
  bool down = (digitalRead(PIN_BTN) == LOW);
  if (down && !btnDown) { btnDown = true; btnDownMs = now; }
  else if (!down && btnDown) {
    btnDown = false;
    if (now - btnDownMs >= 50) {
      if (recOpen) {
        closeRec("button");
        ledOff();
        for (int k = 0; k < 3; k++) { digitalWrite(PIN_R, LOW); delay(80); ledOff(); delay(80); }
        Serial.println("# SAFE TO POWER OFF - writer drained, header patched, files closed");
        Serial.println("# stopped. press = record");
      } else {
        openRec();
        // start confirmation: two green blinks, then the normal owner/other LED
        for (int k = 0; k < 2; k++) { digitalWrite(PIN_G, LOW); delay(60); digitalWrite(PIN_G, HIGH); delay(60); }
        Serial.println("# recording. Green=Owner, Blue=Other. press = stop");
      }
    }
  }

  if (recOpen) {
    if (ioShortWrites) {
      // CARD FAILING: a short write means audio was lost. Fast tick instead of
      // the slow heartbeat so it is visible in the field without a serial log.
      if ((now % 1000) < 80) digitalWrite(PIN_R, LOW);
      else digitalWrite(PIN_R, HIGH);
    } else if ((now % 2000) < 150) {
      digitalWrite(PIN_R, LOW);
    } else {
      digitalWrite(PIN_R, HIGH);
    }
  }

  if (now - lastBeatMs > 5000) {
    lastBeatMs = now;
    Serial.printf("# stat %s bytes=%lu turnframes=%lu thr=%.1fus\n",
                  recOpen ? wavName : "idle", recOpen ? wavDataLen : 0,
                  totalFrames, sessionThrUs);
  }
}
