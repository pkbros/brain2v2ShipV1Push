# Brain2 V1 — Field Test Protocol & Scenarios

Use this checklist to validate the complete autonomous pipeline (`Pendant → Phone → Server → Phase 5 Triage → MCP`) across real-world conditions.

## Workflow for Every Test Run
1. **Power on pendant** (wipes SD on boot, 2 quick green blinks = recording 60 s gapless chunks).
2. **Phone hotspot on + Brain2 Relay app open** (auto-receives over Wi-Fi port 8080 and forwards to `https://brain2.mind2.xyz`).
3. **Run the scenario below** naturally.
4. **Verify via MCP first** (ask OpenCode about tasks, follow-ups, memories, and transcripts).
5. **Post-run Ground Truth Audit:** Listen/inspect the session in the app or CLI, manually correct any wrong speaker label (`owner` / `other` / `noise`) via `/api/v1/correct` or `main.py correct`, and compare `model_owner_label` vs. your human correction to score real-world accuracy.

---

## Scenario Matrix

### 1. Quiet 1-on-1 Desk Conversation (Baseline & Commitments)
- **Setup:** Wear pendant on chest in a normal room; partner sits across the desk (1–1.5 m in front).
- **What to say (Hinglish/English mix):**
  - **You (`owner`):** Make an explicit dated commitment (*"Main kal subah 2026-11-02 ko report bhej dunga"*) and a someday task (*"Mujhe dentist ka appointment lena hai"*).
  - **Partner (`other`):** Make an explicit promise to you (*"Main aaj shaam tak design slides share kar dunga"*).
  - Include casual backchannels (*"Haan"*, *"Theek hai"*, *"Okay"*).
- **What it tests:**
  - Front vs. Top mic spatial separation (`owner` vs. `other`).
  - Automatic extraction of `dated_task`, `someday_task`, and `followup` into `important_now`.
  - Zero-nag handling of short backchannels.

### 2. Partner Standing Close Beside You (Left vs. Right Geometry Stress Test)
- **Setup:** Two 2-minute sub-parts while standing or walking slowly:
  - **Part A:** Partner stands 0.3–0.5 m to your **left** and talks with you.
  - **Part B:** Partner stands 0.3–0.5 m to your **right** (the known 2-mic geometric blind spot) and talks with you.
- **What it tests:**
  - Whether V4 ECAPA voiceprint + Phase 5 composite tiebreaker separates `other` from `owner` when spatial arrival delay overlaps the owner cone on the right side.

### 3. Multi-Person Group / Meeting Table (3+ Speakers, Fast Turn-Taking)
- **Setup:** Sit with 2+ friends/colleagues; speak in rapid back-and-forth with interruptions and short 1-second replies.
- **What to say:** Discuss a decision (*"We decided to launch the beta on Friday"*) and have two people speak back-to-back without long pauses.
- **What it tests:**
  - Handling of `speaker_boundary_or_mixed_presence` and `multi_utterance_merged_turn`.
  - Session-holistic LLM extraction when sentences cross turn boundaries.

### 4. Loud Media / Phone Speaker / TV Playing Nearby (False-Owner Rejection)
- **Setup:** Play a YouTube video, reel, or song on your phone or laptop speaker 0.5–1 m away while you stay mostly silent, then interject one short comment (*"Ye reel kaafi sahi hai"*).
- **What it tests:**
  - Media/speaker playback must be tagged `other` or `noise`, **never** `owner`.
  - Prompt guardrail: media quotes/ads must **not** generate fake owner tasks.

### 5. Noisy Environment — Street / Traffic / Ceiling Fan / Cafe
- **Setup:** Walk outdoors near road noise or sit directly under a loud fan for 3–5 minutes; speak a few self-notes (*"Note to self: buy lithium batteries from the market"*).
- **What it tests:**
  - Continuous 60 s chunking without session breaks during continuous ambient noise.
  - Server Silero VAD + ARGON robustness under low SNR (`faint_transcript` / `low_vad_uncertain`).

### 6. Long Continuous Wear & Offline Queue Recovery (30–60+ Min)
- **Setup:** Wear the pendant continuously for 30+ minutes. Halfway through, turn **off** the PC server or phone mobile data for 5 minutes while keeping the hotspot on, then restore connectivity.
- **What it tests:**
  - Byte-exact 60 s gapless transitions (`0 B dropped`) across dozens of chunks.
  - Phone offline queue (`pending_chunks/`) holding WAV + `.meta` wall-clock epochs and auto-draining to the server once reconnected.

---

## How to Score Accuracy After You Manually Tag Any Errors

Once you finish correcting any wrong turns in the app or CLI, run this one-liner in `ShipV1/` to compute exact post-test accuracy directly from the database:

```powershell
..\.venv\Scripts\python.exe -B -c "import json; from brain2 import store; db=store.connect(); rows=[store.hit(db,r) for r in db.execute('SELECT * FROM segment WHERE candidate=\"argon_anchored_lookahead150ms\"')]; speech=[s for s in rows if s['owner_label'] in ('owner','other')]; wrong=[s for s in speech if 'owner_label' in s.get('human_corrected_fields',[]) and s.get('model_owner_label')!=s['owner_label']]; print(f'Speech turns: {len(speech)} | Human label overrides: {len(wrong)} | Autonomous accuracy: {100*(len(speech)-len(wrong))/max(1,len(speech)):.1f}%')"
```
