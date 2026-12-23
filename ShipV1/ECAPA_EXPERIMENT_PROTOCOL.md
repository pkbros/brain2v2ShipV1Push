# ECAPA V4 experiment protocol

Pure local PyTorch checkpoint reconstruction; no installs/downloads or cloud
calls. This is retrospective development work, not independent evaluation.

## Fixed comparison

- Preserve all V1/V2/V3 implementations/evaluations and registrations. V4 pause
  guard is a new adapter, not a modification of the old attribution_v3 module.
- Load the supplied checkpoint strictly. Record tensor count AND measured legacy
  embedding/centroid agreement. State matching alone is not frontend parity.
- Use the supplied fbank protocol: 400-point Hamming STFT, hop 160, constant
  center padding, 80 HTK-mel triangles over power, 10log10, sentence mean removal.
- Build a NEW four-source 192-dim centroid from 3 s windows/1.5 s hop using
  existing mask intervals where available. Preserve and disclose inherited mask
  energy filtering metadata. No new energy threshold is applied.
- Normalize each selected voiced interval >160 samples to RMS .10, then normalize
  whole-wave input before features. Exact zero is a validity guard, not quiet-
  speech rejection. Test .1x/5x gain invariance on unclipped waveforms at 1e-6;
  do not extrapolate to clipping, noise changes, arbitrarily tiny levels or mixed
  short-fragment pooling. CMN is not proof of removing microphone/distance effects.
- Primary resolver uses Top >=.55, Front >=.45, cluster duration >=2.5 s and
  candidate-specific cluster spatial support >=.40. Top <.40 can resolve an
  eligible uncertain/short-other to other. These are proposed, uncalibrated scores.
- Never change spatial owner or long-other labels. Only uncertain and other with
  short_utterance_review are eligible; timestamp overlap blocks resolution.
- Operational embedding requests are restricted to needed speaker clusters.
  Separate all-cluster scoring is allowed ONLY as a labelled offline diagnostic
  for the requested backend comparison; it cannot alter locked decisions.
- Top is predeclared primary. Do not pick whichever channel or backend gives
  the most favorable result after seeing labels. Keep previous Resemblyzer scores.

## Roles and limitations

Physical wearer and registered account user differ in the friend-wearer clip.
The no-override policy assumes they coincide: it cannot authenticate an already
confident physical-wearer label as account identity. Show physical labels and a
separate conditional account analysis; do not silently invert human truth.

Backend, interval normalization, enrollment sources, primary channel and fusion
policy all change together. This experiment cannot attribute gains to amplitude
normalization alone. The reported 10–15 dB loudness explanation and 93–97%
confidence claim have not been established for this new product rule.

Outputs go only to evaluation_v4_ecapa_20261027/, friend review_v4_ecapa_20261027/
and evaluation_005.json. No automatic deployment, calibrated-confidence claim,
human-label rewrite, or V1–V3 overwrite.
