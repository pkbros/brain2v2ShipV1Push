# Brain2 v2 — Owner-Tagged Personal Memory Plan

> **One-line definition:** a neckband that knows when *you* are speaking, records life as owner-tagged conversations, and turns them into a memory you can ask questions of later.

---

## 1. Core Idea

Every conversation has two kinds of people in it:

- **The owner** — the person wearing the device. Their words, promises, and tasks are what the system exists to remember.
- **Others** — everyone else. Their words matter only in relation to the owner (what they asked of the owner, what they promised the owner).

When the owner speaks, their body vibrates — throat, jaw, skull. A motion sensor touching the body feels it; nobody else's voice reaches it. So the device always knows which parts of the recording are the owner's and which are not. **Speaker attribution becomes a sensor reading, not a machine-learning guess.** Everything downstream gets simpler, cheaper, and more reliable because of this one fact.

---

## 2. System Overview

```text
NECKBAND (worn by owner)            PHONE / SERVER (existing computer)
  air microphone  ─┐
                   ├─ time-synced recording
  motion sensor   ─┘
        │
        ▼
  owner-tagging (on-device)          speech-to-text (cloud API)
        │                                    │
        ▼                                    ▼
  tagged chunks buffered               segments split by tag
  on memory card                             │
        │                                    ▼
  silence gap → upload batch           extract what matters
  (idle time, low power)                     │
                                             ▼
                                       memory stores
                                             │
                                             ▼
                                      assistant (answers)
```

Three jobs, three places: the band records and tags, the server transcribes and understands, the assistant answers. The band never needs the internet to do its job; the server never needs to guess who spoke.

---

## 3. The Neckband (Hardware MVP)

### 3.1 Parts (~₹2,000–2,500, off the shelf)

| Part | Purpose |
|---|---|
| ESP32 devkit | Main chip: sampling, tagging, storage, upload |
| MPU6050 accelerometer | Feels throat vibrations (owner's voice only) |
| INMP441 (I2S microphone) | Hears everyone (the actual audio) |
| MicroSD module | Buffers tagged audio (hours of conversations) |
| Li-Po battery + charger | All-day power target |
| Push button | Mark important moment / privacy pause |
| LED | Lights whenever recording — trust signal for bystanders |

Form: a **two-piece system sold as one** (locked 2026-09-26): (1) a **pendant hub** on the chest — battery, compute, radio, air mic (INMP441, hears everyone; audio capture only, never attribution), SD buffer, button, LED; (2) a **behind-ear mastoid clip** — contact vibration sensor (piezo/contact MEMS; MPU6050 proven too deaf at product spots) producing the owner/other tag, wired to the hub for MVP, BLE later (tag stream is ~10 bits/s). Nothing squeezes the throat (throat strap = lab reference only). Measured basis: chest air-mic alone fails attribution (partner -1.4 dB louder than owner, shirt-rub +3.1 dB over owner, walk within 2 dB — `captures/` 2026-09-26); mastoid contact shows voice-driven dose-response (louder speech → stronger fuzz) but needs the better sensor. The explicit Phase-5 successor is a **glasses-temple variant** (sensor moves from mastoid clip to temple); same tag sidecar, different mount.

### 3.2 Firmware behavior

1. **Sample both sensors together** — audio at 16 kHz, motion at ~1 kHz, sharing one clock so every millisecond of audio lines up with the motion reading.
2. **Tag continuously** — a sliding window over the motion signal, bandpass-filtered to the voice band (85–400 Hz). Above threshold → `owner: true` for that slice; below → `owner: false`. Thresholds are hand-tuned numbers, no neural network on the device.
3. **Buffer to card** — audio plus its tag stream, in chunks. Recording is cheap; transmitting is expensive, so transmit as little and as rarely as possible.
4. **Upload on silence** — when nobody has spoken for N seconds, the conversation is over. The band powers its radio and pushes the whole batch at once (idle-time upload: lower power, fewer server hits, one transcript per conversation).
5. **Privacy by default** — LED on while recording; button pauses everything instantly; nothing leaves the card until the batch upload.

### 3.3 Validation (prove the physics first — collarbone first)

0. **Phase 0a — placement shootout (do this before anything else).** Same ESP + MPU + mic, three mounts, same script: (A) throat-press snug = lab ceiling, (B) collar-rest on collarbone under collar = product baseline, (C) loose pendant = expected fail. Script: wearer + partner read alternating lines, plus walking, chewing, coughing, whispered count. Pass for product baseline (B): owner frames ≥90% tagged, partner frames ≤5% mistagged, silent walking ≤10% false-positive. If B fails but A passes, the gap is placement — trigger piezo contact-element Plan B, keep the collar-rest shell. If both fail, stop: sensor choice is wrong.
1. **Bench test** — Phase 0a mount B (collar-rest) is the scored configuration; mount A kept only as reference.
2. **Calibration check** — 30-second "count to twenty" per wearer; thresholds must survive re-wearing across days.
3. **End-to-end check** — one tagged recording through the full pipeline (Section 4); owner/other split must read correctly.

---

## 4. Server Pipeline

### 4.1 Upload format

Each batch arrives as audio plus a tag sidecar:

```json
{
  "batch_id": "batch_9f31",
  "recorded_at": "2026-09-21T10:15:00+05:30",
  "tags": [
    {"start": 1.5, "end": 3.0, "owner": true},
    {"start": 5.2, "end": 10.1, "owner": false}
  ]
}
```

For the MVP the server also accepts plain audio files with no sidecar (phone uploads, test clips) — those take the same path with every segment marked `owner: unknown`.

### 4.2 Transcribe + tag-align

1. **Speech-to-text** (cloud API, Hindi + English auto-detected) returns the words with timestamps.
2. **Split by tag** — words falling inside an `owner: true` slice belong to the owner; the rest belong to others. Consecutive same-side words group into segments.
3. **Conversation file** — the structured output everything downstream consumes:

```json
{
  "conversation_id": "conv_9f31",
  "timestamp": "2026-09-21T10:15:00+05:30",
  "segments": [
    {"speaker": "owner", "start": 1.5, "end": 3.0, "text": "Raj, kal tum free ho?"},
    {"speaker": "other", "start": 5.2, "end": 10.1, "text": "Haan, Monday ko classes 4 baje tak..."}
  ]
}
```

Note there are exactly two speaker labels. In a group, all non-owner voices share the `other` bucket (see §7).

### 4.3 Extraction — what matters to the owner

A language model reads each conversation file and pulls out two things:

- **Tasks** — actionable items. `action` (owner must do it) or `follow_up` (someone else must do it; owner tracks it, including things the owner delegated). Each carries its due time when stated and the segment it came from.
- **Journal memories** — statements, events, outcomes ("X is done"), decisions, preferences. Outcomes resolve tasks instead of becoming new ones.

Small talk, greetings, and anything with no future use for the owner is dropped at this stage and never stored.

### 4.4 Memory stores

Two stores, one link:

- **Conversation memories** — the journal of what happened, each entry pointing back to its conversation and segment (provenance: every memory can answer "where did you hear that?").
- **Important-now store** — the live list: open tasks, pending follow-ups, upcoming events. Each item links to the memories that created, advanced, or closed it, so any item can show its full progress thread.

Status lifecycle: `pending → done` (with the closing evidence attached) or `pending → superseded` (newer information replaced it). Re-processing the same conversation twice stores nothing new.

### 4.5 Assistant

Questions are answered from the important-now store first (it's small enough to read in full), reaching into conversation memories for evidence and quotes. Every claim cites the conversation it came from. "I have no record of that" is a valid, explicit answer — guessing is not allowed.

---

## 5. MVP Demonstration

Play or record a two-person conversation with dates and promises (e.g. slides Monday, rehearsal Tuesday, deadline Thursday). The system must:

1. Record and owner-tag it on the band.
2. Upload after the silence gap.
3. Produce the conversation file with correct owner/other split.
4. Store the tasks with correct due times.
5. Answer "what do I need to do before Friday?" with the right items and their sources.

---

## 6. Build Phases

| Phase | Goal | Done when |
|---|---|---|
| **0 — Prove the sensor** | Bench rig, collar-rest first (Phase 0a placement shootout) | §3.3 mount-B bench test passes |
| **1 — Standalone band** | ESP32 firmware: sample, tag, buffer, gap-upload | A full conversation lands on the server with tags |
| **2 — Server pipeline** | STT + tag-align + conversation files | Tagged and untagged uploads both produce correct files |
| **3 — Memory engine** | Extraction + the two stores + task lifecycle | Re-runs store nothing twice; outcomes close tasks |
| **4 — Assistant** | Natural-language questions over the stores | §5 demo passes end to end |
| **5 — Field trials** | Daily wear for 2 weeks, real conversations | Tagging accuracy holds outside the lab; failure log drives the next revision |

---

## 7. Out of Scope (for the MVP)

- **Mapping the people around the owner** — no relationship graphs, no per-person profiles, no tracking of who-knows-whom. There is the owner, and there are others. Anything fancier waits for real usage to demand it.
- **Separating multiple strangers** — in group talk, all non-owner voices are one `other` bucket. Individual stranger separation is deferred.
- **On-device machine learning** — hand-tuned thresholds first; tiny models only if measurements prove thresholds insufficient.
- **Phone app / GUI** — terminal and scripts until the pipeline is solid.
- **Cellular, GPS, health sensors, cameras** — the band senses voice vibration and sound. Nothing else.
- **Real-time streaming** — batch upload after silence gaps only. Live captioning is a later product.
- **Production-grade security** — encrypted transport and authenticated uploads are designed in (§8); enterprise key management is not.
- **Miniaturization / custom PCB / enclosure** — jumper wires and devkits are acceptable through Phase 5.
- **Glasses-temple / earbud variants** — explicit Phase-5 successor (same tag sidecar, sensor moved to mastoid/temple or in-ear); not built until the collar-rest pipeline is solid. Wristbands, chest pendants, and lapel pins are rejected for this method (no body vibration reaches them).

---

## 8. Privacy Direction

- Visible recording indicator (LED) whenever the microphone is live.
- Explicit pause button with immediate effect.
- Raw audio lives on the owner's card and the owner's server; retention periods are configurable and deletion is a single command.
- Memories keep their source so any stored item can be traced and removed.
- The vibration sensor cannot hear anyone but the wearer — owner-tagging is private by physics, not by policy.

---

## 9. Risks

1. **Contact quality** — a loose band kills the signal, and the collar-rest product form costs 5–15 dB vs direct throat contact. Mitigation: skin-coupled mount (silicone nub pressing skin, sensor Z-axis normal to skin) + per-wearer calibration; piezo contact element as Plan B if MPU6050 alone is too deaf at the collarbone; measure, don't assume (Phase 0a).
2. **Motion artifacts** — walking and chewing shake the sensor. Mitigation: voice-band filtering plus motion gating; measured in §3.3.
3. **Whispered owner speech** — weak vibration, may mistag as other. Mitigation: documented limitation; low-volume calibration sample in enrollment.
4. **Server cost** — transcription and LLM calls per conversation. Mitigation: batch uploads, small-talk filtering before any LLM call, cheapest-model-first.
5. **Over-dependence on one sensor** — if the IMU fails mid-conversation, tags go blind. Mitigation: untagged-audio fallback path (§4.1) always works.
