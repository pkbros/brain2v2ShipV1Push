# Brain2 v2 — Owner-Tagged Personal Memory (spec v3, pendant / dual-mic)

> **One-line definition:** a chest pendant that records the day, knows which
> words are *yours* from the physics of where your voice comes from, and turns
> the rest into tasks and memories you can ask about later.
>
> **Status of this document:** v3, rewritten 2026-10-20. The previous spec
> (collar-rest band, body-vibration tagging) is archived at
> `docs/archive/brain2v2_v2_collarrest_2026-09-26.md` — it is history, not
> guidance. The pivot is recorded in §2 and in `TRACKER.md`.
>
> Workflow rules (tracker, manual, honest reporting) live in
> `basic_instructions.md`. Current state lives in `TRACKER.md`. Operator
> instructions live in `MANUAL.md`.

---

## 1. Core idea

Every conversation has two kinds of people in it:

- **The owner** — the person wearing the device. Their words are what the
  system exists to remember.
- **Others** — everyone else. Their words matter only in relation to the
  owner (what they asked of the owner, what they promised the owner).

The product is a memory that is **tagged by who spoke**, keeps **where it
heard that** (provenance), and answers questions from it — without guessing.

The owner tag has to come from physics, because cloud diarization is
anonymized, high-latency, and fails on short Hinglish turns. v2 of this spec
got the physics wrong (§2). v3 uses **two microphones and arrival time**.

## 2. The pivot, and why (measured, 2026-09-23 → 2026-10-20)

**v2 plan:** body-vibration tagging. A motion sensor on the collarbone feels
the wearer's voice and nobody else's; "speaker attribution becomes a sensor
reading, not an ML guess."

**What the bench said:** no. Four months of measurements, summarized:

| Test | Result |
|---|---|
| MPU at collarbone / mastoid | too deaf at product spots |
| Piezo contact element | voice-driven response exists, but measurement corrupted by mains/preload; never reached a usable SNR |
| Chest air-mic alone | partner **1.4 dB louder** than owner; shirt rub +3.1 dB over owner; walking within 2 dB ⇒ no level rule exists |

So the v2 premise is dead, and level/loudness gating is **permanently banned**
(it is also a privacy minefield: it tags the loudest person, not the owner).

**v3 plan:** a chest pendant with two INMP441 microphones. The pair measures
the **arrival-time difference** (TDoA) of a voice between them. The owner
speaks from a small region directly above the device (mouth ~330 mm above the
pendant, inside the neck's reachable cone); a friend beside or in front is
outside that region. The tag is a geometric measurement, not a loudness guess.

This is **not** the original "one sensor, no ML" claim, and it should not be
sold as one. It is a *witness* with a measured accuracy, fused with the
transcript server-side (§6). The distinction matters and is enforced in code.

## 3. Hardware (as built and measured)

```
PENDANT (worn on the chest, never shuts down while powered)
  DOIT ESP32-S3 N8R2 (8 MB flash, 2 MB PSRAM)
  2x INMP441 I2S mics (shared bus, 48 kHz stereo)
  microSD (SPI)    button    RGB LED
  battery / charger / boost: built and tested (charges, wearable anywhere)
```

Measured ports (`mic_position.md`, calipers 2026-10-20, ±2 mm). Front-face
frame: x = wearer's right, y = up, front-face centre = (0,0), z = out.

| item | value |
|---|---|
| front mic | (−15, 0) mm — faces forward, 5 mm inside the front face |
| top mic | (0, +29) mm — faces up, 5 mm inside the front face |
| depth (z) | **0** — both ports on the same plane |
| baseline | **32.6 mm**, tilted 27.3° from vertical toward the wearer's right |
| max possible delay | 95.2 µs (a point source cannot exceed baseline/c) |
| pendant centre → mouth | 330 ± 30 mm |

The tilt is why §9 has a blind side. It is a property of the print, not of the
body, and can be cancelled by hanging the pendant rotated ~27° (§9).

## 4. On-device behaviour (firmware `firmware/dual_mic_rec_v4/`)

1. **Record continuously at 48 kHz stereo. No gating, ever.** Noise may pass;
   speech must never be dropped. The audio is the evidence and it is never
   filtered by level.
2. **Measure, don't decide.** Every 50 ms frame computes the TDoA lag over a
   ±250 µs search, band-limited 300–2000 Hz. Frames are aggregated **per
   turn** (300 ms silence closes a turn) into a median. The turn is labelled
   OWNER/OTHER by a **session-adaptive** threshold `max(100 µs,
   session_max × 0.62)`.
3. **Log everything.** Per-frame and per-turn CSV: raw lag (never clipped),
   prominence, confidence, edge flag, RMS per mic, and the threshold used.
   Anything the device got wrong can be re-examined and re-thresholded
   offline without reflashing.
4. **The LED is a hint.** Green/blue is a live hint, not a verdict.
5. **File boundaries are physical, not semantic.** Files split on a 15 s gap
   below RMS 0.015, minimum 60 s, maximum 60 min. The device never decides
   what a "session" is; the server splits conversations by >10 s of silence.
6. **Pause is immediate** (button), the LED shows recording, and the device
   keeps recording across reboots (boot repair of truncated WAVs).

## 5. What the TDoA actually measures (and its limits)

A two-mic pair measures **one scalar**: the projection of the source direction
onto the baseline. With the measured ports that baseline is tilted 27° to the
wearer's right, so the number mixes elevation and azimuth.

Predicted lags (exact spherical geometry, `tools/tdoa_instrument.py`):

| source | predicted | measured in the field |
|---|---|---|
| owner, mouth ~330 mm above | +85 µs | **+76 … +190 µs, median ≈ +140** (see below) |
| same-height friend, 0.3 m RIGHT | +92 µs | not yet recorded (**the blind side**) |
| same-height friend, 0.3 m LEFT | +36 µs | — |
| friend 0.6 m right / left | +80 / +5 µs | +60 µs (side not recorded) |
| friend in front 1.2 m | +24 µs | +20 … +43 µs ✔ |
| phone on a table | +14 µs | +17 µs ✔ |
| room speaker 2 m | +7 µs | +1 … +37 µs ✔ |
| below the pendant | −83 µs | negative, correctly "other" |

**Everyone except the owner matches geometry.** The owner's own voice carries
an extra **+55…70 µs** above the geometric ceiling. The estimator was verified
unbiased against known delays (`tools/tdoa_instrument.py`: bias +0.1…+1.1 µs,
frame sd 2.8–4.5 µs), so this is a real *path* effect and not DSP error. The
leading explanation is an early reflection off the wearer's own chest/chin
(which exists only for the owner); a shared port delay is now unlikely because
both ports are recessed identically (§3). It is **not yet confirmed** — the
click calibration in `DESIGN.md` §5 settles it.

Consequence, stated plainly: **the on-device verdict is a witness, not a
decider.** It is right 92–95 % of labelled turns, but it relies on a mechanism
we have not finished explaining, and it is geometrically ambiguous for a
same-height person 0.3–0.6 m on the wearer's right. The authoritative owner
decision is made server-side where the transcript, the voiceprint and the
conversation context join it (§6).

## 6. Attribution stack (who decides what)

Measured on the field corpus, per turn (see `TRACKER.md` for the ledger):

| witness | accuracy | role |
|---|---|---|
| **per-label majority** (incumbent) | **78 %** | shipping baseline |
| TDoA (wide search, adaptive) | **92.3 %** hand-labelled, 95.0 % pooled | strongest single witness |
| voiceprint (resemblyzer / ECAPA) | 64 % / 61 % | triage only |
| cluster anchor | 67 % / 61 % | triage only |
| Gemini arbiter (transcript context) | 53 % | resolves *signals*, not speakers |

Rules:

1. **No witness is allowed to drop audio.** Attribution labels turns; it never
   deletes them.
2. **The decider stays server-side** and every decision records which witness
   produced it (`decided_by`), its confidence, and the raw inputs.
3. **Kill-test rule:** a stage that fails its validation ships nothing as a
   decider. It may ship as a logged witness.
4. **Trust gate in code:** a confirmed `task`/`followup` requires a
   high-confidence owner turn; otherwise it is stored as `needs_review`.
   Rhetorical self-talk ("I should call him someday") must not become a task.

## 7. Server pipeline

```
SD card ─► VAD ─► merge ─► transcribe ─► attribute ─► signals ─► stores ─► ask
```

1. **VAD (recall-first).** Two-tier Silero: confident speech, plus an
   "uncertain" band with hysteresis (0.5 in / 0.2 out) and 1000 ms merge.
   The energy gate is 0.0 by policy. When in doubt, keep it.
2. **Merge** clips into one conversation WAV per session.
3. **Transcribe** with Gemini (Vertex). Every prompt carries the **exact
   recording date/time** and the **sleep-day rule**: the day ends at sleep;
   anything after midnight still belongs to the previous day until sleep.
   Model choice is by ear, not by benchmark: **3.8-flash** won over 2.5-flash.
   Output: segments with `speaker`, times, text, confidence, `abs_start_ms`,
   and a one-line summary.
4. **Attribute** with the §6 stack; produce the conversation file
   (`*.conv.json`) with provenance on every segment.
5. **Signals.** The transcriber *proposes* `task` / `memory` / `followup` /
   `review` items with `text`, `due_text` and `turn_refs`; the arbiter
   *confirms or drops* them; code enforces the trust gate. Code also rejects
   signals whose `turn_refs` do not point at real segments.
6. **Stores** (to build, §8).
7. **Ask** (to build, §8).

Cloud config: `BRAIN2_BACKEND=vertex`, `BRAIN2_GCP_LOCATION=global`,
`gemini-3.8-flash` (regional endpoints 404 on 3.x). 429/503 are retried at
60/180/600 s and a failed call spends nothing.

## 8. Memory stores and assistant (the part that is not built yet)

Two stores, one link:

- **Conversation memories** — the journal of what happened: statements,
  events, outcomes, decisions, preferences. Each entry points back to its
  conversation and segment, so every memory can answer "where did you hear
  that?".
- **Important-now** — the live list: open tasks, pending follow-ups, upcoming
  events. Each item links to the memories that created, advanced or closed it,
  so any item shows its full thread.

Lifecycle: `pending → done` (with the closing evidence attached) or
`pending → superseded` (newer information replaced it). **Re-processing the
same conversation twice must store nothing new** (idempotent ingest), and an
outcome that arrives later must close the task rather than become a new one.

**Assistant:** questions are answered from *important-now* first (small enough
to read in full), reaching into conversation memories for evidence and quotes.
Every claim cites the conversation it came from. "I have no record of that" is
a valid, explicit answer. Guessing is not allowed.

## 9. Known limits (carry these into every demo, honestly)

1. **Right-side blind spot.** A same-height person 0.3–0.6 m on the wearer's
   right is geometrically indistinguishable from the owner (+92 vs +85 µs).
   Fixed only by realigning the mics (future enclosure: DX = 0, DY ≥ 45 mm) or
   by the free workaround of hanging the pendant rotated ~27°, which makes the
   baseline vertical (owner +95, friend either side +72). Until then, that
   case leans on the server witnesses.
2. **Owner head-turn.** Turning >~55° toward a close friend puts the owner's
   mouth outside the cone; a merged owner/friend turn is mis-tagged. Known,
   measured (REC_0009 46.3–48.0 s), and needs a second witness.
3. **Unexplained owner excess** (§5). It works in our data; it is not
   explained yet; it must not be assumed stable across wearers or clothing.
4. **One baseline = one dimension.** No algorithm recovers azimuth from a
   single pair. A third mic is the only real fix.
5. **Hinglish + short turns** are the hard transcription case; the model is
   chosen by ear for exactly that.
6. **Group talk:** all non-owner voices are one `other` bucket. No per-person
   identity.

## 10. Build phases — honest status (2026-10-20)

| Phase | Goal | Status |
|---|---|---|
| 0 — prove the sensor | contact/vibration tagging | **failed** → replaced by dual-mic TDoA |
| 1 — standalone device | record, tag, buffer | **done** (record + tag + SD; upload path exists but is card-pull in the current build) |
| 2 — server pipeline | STT + attribution + conversation file | **done** (run twice end-to-end) |
| 3 — memory engine | extraction + two stores + lifecycle | **~30 %** (signals propose/confirm + trust gate only) |
| 4 — assistant | questions over the stores | **0 %** |
| 5 — field trials | two weeks of daily wear | **1 session, 7 recordings** |

Phase 3 is the next build. Until it exists, the system can tell you *what was
said and who said it*; it cannot yet answer *what you have to do*.

## 11. MVP demonstration (unchanged goal)

Play or record a two-person conversation with dates and promises (slides
Monday, rehearsal Tuesday, deadline Thursday). The system must:

1. Record and owner-tag it on the pendant.
2. Get it to the server (card pull is acceptable for the demo).
3. Produce the conversation file with a correct owner/other split.
4. Store the tasks with correct due times and provenance.
5. Answer "what do I need to do before Friday?" with the right items **and
   their sources**.

Steps 1–3 work today; 4–5 are Phase 3/4.

## 12. Out of scope (MVP)

- Mapping people / relationship graphs / per-person profiles. Owner vs `other`.
- Separating multiple strangers in a group.
- On-device ML (hand-tuned thresholds first; tiny models only if measurement
  proves thresholds insufficient).
- Real-time streaming / live captioning. Batch only.
- Cellular, GPS, health sensors, cameras. Voice and nothing else.
- Miniaturisation, custom PCB, production enclosure.
- In-ear devices of any kind.

## 13. Privacy direction

- Visible recording indicator whenever the mic is live; pause button with
  immediate effect.
- Raw audio lives on the owner's card and the owner's server; retention is
  configurable and deletion is one command.
- Memories keep their source, so any stored item can be traced and removed.
- **Loudness is never used as evidence of ownership** — it would tag the
  loudest person in the room, not the owner.
- Tagging is a geometric measurement of *where* a voice came from, not a
  profile of *who* the other people are.

## 14. Risks

1. **Geometry** (the live one): the current print has a lateral offset that
   inverts the right-side case. Mitigation: rotated hang now, DX = 0 reprint
   next, and server-side fusion.
2. **Unexplained excess** may not generalize across wearers. Mitigation: click
   calibration, plus never letting TDoA be the sole decider.
3. **Contact/power**: battery chain not built; a pendant that dies mid-day
   loses the day. Mitigation: record-hours measurement before the field trial.
4. **Transcription cost**: batch uploads, VAD gating (recall-first), cheapest
   adequate model, retries that spend nothing on failure.
5. **Trust**: a mis-tagged owner destroys the value of the memory. Mitigation:
   provenance everywhere, `needs_review` instead of guesses, and ear review by
   the owner as ground truth.
