# V3 / registered-voice experiment protocol

Date: 2026-10-27. Proposed development experiment, not product validation.

## Fixed boundaries

- V1/V2 code and evaluations remain unchanged. V3 is a separate adapter in
  `brain2/attribution_v3.py`; the default production orchestration still uses V2.
- Frozen spatial A and B remain independent. Neither is replaced by voice identity.
- No cloud calls, installations, downloads, audio copies, model training or MCP
  indexing. Existing gallery/checkpoints and original recordings are read-only.
- Original manual labels remain authoritative. REC_0004 mounting stays unknown;
  its five turns are diagnostic only. Mixed/noise turns remain separate.

## Predeclared spatial criteria (from the supplied proposal)

Over the same 72 scored speech turns: at least 58 correct, at most four wrong,
at most one false wearer per candidate, zero wrong accepted turns, and no loss
of wearer detections relative to V2 (A 28/39, B 30/39). REC_0015's mixed turn must
be reviewed; REC_0013's nine wearer turns must remain correct with zero review.
Report failures of any gate; do not tune until the desired number appears.

The handover suppression, low-VAD abstention, short-owner/abutting-turn review and
internal-gap flags are generic heuristics motivated by these inspected cases.
They are not calibrated confidence and this is not an untouched confirmation set.

## Registered-voice protocol

- Use the existing `D:\projects\brain2v2\corpus\gallery.npz` centroid as-is.
  It contains 623 Resemblyzer windows from three owner-reported enrollment WAVs.
  `ENROLL_hindi_3398.wav` also exists, but is not part of that gallery's source
  list; do not silently re-enroll to improve the evaluation scores.
- The 192-dim ECAPA gallery is not compatible with a 256-dim Resemblyzer encoder.
  Local ECAPA/WeSpeaker cache directories do not guarantee runnable dependencies.
  Current inventory: only Resemblyzer is runnable; do not install missing packages.
- Use original stereo, anti-aliased 16 kHz front AND top separately. Select source
  subwindows with existing VAD >= 0.40; do not add an energy gate or a new hidden
  VAD. No extra waveform normalization/trimming beyond the existing gallery's
  raw-wave embedding protocol.
- Per-turn scores are eligible at >=2.0 s selected audio; speaker-cluster pooling
  is eligible at >=2.5 s. Duration eligibility is NOT verification certainty.
- Pool only within a session and speaker_raw label, unioning intervals to avoid
  duplicated overlapping samples. Never pool spk_1 across unrelated sessions.
- **Primary channel is front**, declared before results; top is a separate
  diagnostic, not a pick-the-higher-score route to a better headline.
- Apply proposed Resemblyzer-only fusion thresholds 0.78 / 0.68, >=3.0 s cluster
  audio and >=0.45 spatial anchor. No universal threshold or EER claim follows.
- Preserve owner_label/spatial_wearer_label. Return turn/cluster voice evidence,
  voiceprint_label and fused_owner_label separately. Voice-induced label changes
  require review; no removal of prior review flags. Unknown/conflicting identity
  evidence also remains explicit. `account_identity_verified` is never asserted.

## Evaluation targets must not be mixed

- On the 55 scored same-wearer batch turns, reported account owner and wearer
  coincide. Compare V1/V2/V3 spatial predictions and the experimental fused account
  hypothesis against that truth, with abstention and review burden visible.
- On REC_0008, physical wearer is the friend and the account user is beside him.
  Keep the 17-turn physical-wearer evaluation. A second **conditional** account
  table may invert labels only under an explicitly stated two-known-human-voices
  assumption; these account identities were not independently annotated per turn.
  Do not call it verified biometric accuracy or infer identity from spk_N alone.
- Fused label initialization uses the proposal's spatial prior, whose implicit
  wearer=account assumption can be wrong on borrowed-pendant recordings. Expose
  that assumption and failure rather than silently redefining owner.
- Diagnose cluster contamination: a Gemini label can merge owner/other turns.
  Voicepool scores can look good even while propagating mistakes. Human truth is
  used only for scoring/reporting, never for selecting embedding intervals.

Market-product implementation details, claimed backend EER ratios, projected
~95% accuracy, and “two independent factors” claims are not verified here.
Only measured output comparisons may be reported. Thresholds selected after
seeing these recordings make this development work, not independent validation.
