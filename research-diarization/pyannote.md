# pyannote — what it is, how it works, and why it matters to us

> Plain-words guide. No prior ML needed — every jargon term is defined where met.
> Status: research doc, not build instructions. Versions pinned when we start.

---

## 1. What pyannote actually is

**pyannote.audio** is an open-source Python toolkit (MIT license, ~10k stars) for
one job: given a mixed recording, answer *who spoke when*. It ships:

- **Building blocks** — small trained neural networks, each doing one sub-job
  (listening for speech, spotting speaker changes, fingerprinting voices).
- **Pipelines** — the blocks wired together: `speaker-diarization-3.1` (legacy,
  what our v1 used), `community-1` (current open model), `precision-2` (paid,
  ~20% better, 2x faster).
- **Finetuning support** — the blocks are designed to be retrained on YOUR data.

The single most important idea: **it never cuts the audio.** It labels every
~20 ms frame in place. Your cough objection disappears by architecture, not by
patch — shown in §3.

---

## 2. The pipeline (modular version)

```mermaid
flowchart LR
  A[" Pendant audio, whole file "] --> B[" VAD - speech or not, per 20ms "]
  B --> C[" SCD - did the speaker change here "]
  C --> D[" Embedding - voice fingerprint per slice "]
  D --> E[" Clustering - group matching fingerprints "]
  E --> F[" Overlap - mark two-at-once regions "]
  F --> G[" Re-segment - smooth edges, bridge coughs "]
  G --> H[" RTTM - who spoke when "]
```

### 2.1 VAD — Voice Activity Detection ("is anyone talking right now?")

A small network scores each 20 ms frame: speech vs silence/noise. It is tuned to
catch even the shortest words ("yes", "oh", "hmm") — exactly the short replies
our memory system lives or dies on. Output is NOT cuts; it is a timeline of
speech-regions over the untouched audio.

### 2.2 SCD — Speaker Change Detection ("did a DIFFERENT person start?")

A second network watches for voice *transitions* — a change in vocal character,
not a silence. This is the anti-cough device: Raj pausing, coughing, and
continuing produces **no change signal**, so no boundary is drawn. Boundaries
follow evidence of a new voice, never gaps in sound.

### 2.3 Embedding ("voice fingerprint per slice")

Each speech slice (1–2 s window) is compressed into a vector of ~200 numbers
(an **x-vector / ECAPA-style embedding**) that captures *how the voice sounds*
independent of *what it says*. Same person twice → nearby vectors. Think of it
as a face-recognition embedding, but for voices.

### 2.4 Clustering ("group the matching fingerprints")

All slice-vectors from the conversation are grouped by similarity
(agglomerative clustering: repeatedly merge the two closest groups). With two
people in a room you get two clusters. No names yet — just "group A" and
"group B". This step needs no training on your voices; it works on strangers.

### 2.5 Overlap detection ("two people at once")

A dedicated head flags frames where both speak (interruptions, backchannels).
Newer **powerset** formulations treat "A", "B", "A+B" as separate classes,
which handles overlap better and removes a fiddly threshold parameter.

### 2.6 Re-segmentation ("clean up the edges")

A final smoothing pass refines boundaries and absorbs low-confidence blips
(coughs, laughs, mic bumps) into the surrounding same-speaker turn. This is the
named, built-in version of the "merge the cough halves" workaround.

### 2.7 RTTM output ("who spoke when", plain text)

```text
SPEAKER conv_01 1 1.50 1.50 <NA> <NA> speaker_A <NA> <NA>
SPEAKER conv_01 1 5.20 4.90 <NA> <NA> speaker_B <NA> <NA>
```

Columns: file, channel, start (s), duration (s), speaker label. Our pipeline
reads this file — nothing else upstream ever changes.

### Variants worth knowing (one line each)

- **EEND (end-to-end neural diarization):** one network emits frame labels for
  all speakers directly — no separate clustering step. Elegant, heavier to train.
- **Streaming EEND (e.g. LS-EEND):** frame-in/frame-out for live use; best
  online scores (CALLHOME ~12% error). Relevant only if we ever need real-time.

---

## 3. Why the cough flaw cannot happen here

```mermaid
sequenceDiagram
  participant Audio as Audio frames
  participant VAD as VAD
  participant SCD as Change detector
  participant OUT as Final labels
  Audio->>VAD: Kal tak + cough + report bhej dena
  VAD->>SCD: speech, brief non-speech blip, speech
  SCD->>OUT: no voice change across the blip
  OUT->>OUT: single Raj turn, cough absorbed
```

The other agent's pipeline cut the audio at the silence and *then* asked who
spoke per piece — so one cough became three problems. pyannote asks *who* at
frame level over uncut audio, and only draws boundaries on speaker-change
evidence. A cough is a 300 ms low-confidence blip inside one turn, handled by
§2.6 smoothing. Fragmentation is structurally impossible, not patched over.

---

## 4. How it maps onto OUR product

Our problem is strictly easier than what pyannote was built for, in three ways:

```mermaid
flowchart TD
  P[" Pendant audio, whole conversation "] --> W[" Sarvam full-audio words plus times "]
  P --> Y[" Pyannote frames, owner-or-other "]
  W --> M[" Word-to-frame join "]
  Y --> M
  M --> V[" Enrolled owner voiceprint check "]
  M --> S[" Meaning check, who owns the task "]
  V --> T[" Owner-other transcript "]
  S --> T
  T --> MEM[" Memory engine, tasks that close "]
```

1. **Two labels, not N.** pyannote clusters strangers into A/B/C…; we then map
   ONE cluster to the enrolled owner via a single voiceprint and call the rest
   `other`. Binary decisions are far more robust than open clustering (noted in
   our tracker since day one), and enrollment is one 30-second sample.
2. **Short utterances get two chances.** "hmm okay" is thin for voice alone —
   so voice gives its 0.55 and the meaning layer (§4.4 of our v1 doc: the
   addressee owns the task) settles it. The diagram above runs both, always.
3. **Hinglish is our moat, not our burden.** Base models are language-agnostic
   (they fingerprint voices, not words). Nobody publishes a Hinglish
   wearable owner-attribution benchmark — HiACC (5 h transcribed) and a 2200 h
   Hinglish compilation exist as raw material, but the labeled benchmark is
   ours to create and publish.

---

## 5. How we would finetune it (when we start, not now)

Goal is narrow: take pretrained blocks, teach them *our* mic, *our* rooms,
*our* two labels. Single GPU, weeks — not a cluster, not months.

1. **Data** — our own guided recordings with hand labels (RTTM format, §2.7),
   short replies deliberately included, plus TTS-synthesized two-speaker
   Hinglish dialogues (speaker identity known by construction) for scale.
   Target: tens of hours, not thousands.
2. **Freeze strategy** — freeze VAD and SCD (already excellent, including on
   short words); train the embedding head plus a small binary owner/other
   classifier on top. Smallest thing that can learn our gap.
3. **Loss** — powerset-style or plain cross-entropy on owner/other; keep the
   permutation-invariant trick only if we keep multi-speaker clustering.
4. **Eval** — classic DER (diarization error rate) on held-out chats PLUS our
   product metric: task-ownership accuracy (did each extracted task land on
   the right person). Nobody else reports the second; it is our benchmark.
5. **Versions to pin at build time** — `pyannote.audio` release, torch/CUDA,
   HF model revisions (`community-1` vs newer). Recorded in TRACKER, never
   assumed.

What we explicitly do NOT do: train embeddings from scratch, build a new
architecture, or chase SOTA on AMI/CALLHOME leaderboards. We fine-tune the
last mile (our mic, our language mix, our two labels) and measure task
ownership, where the product lives.
