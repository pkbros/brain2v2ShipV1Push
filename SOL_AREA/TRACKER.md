# SOL experiment desk

## Current task

Small local experiment: can a SHARED pretrained target-speaker extraction network use the owner's existing enrollment recording, without weight updates, to distinguish owner/other and extract an owner component under interference?

## Plan (before inference, 2026-10-26)

- [x] Find source enrollment and benchmark recordings; inspect environment/model requirements.
- [x] Copy minimal source assets and record SHA-256 provenance; prepare an isolated pretrained model runtime.
- [x] Run deterministic checks and frozen-weight enrollment/inference smoke test.
- [x] Evaluate dev-frozen owner-acceptance threshold, independent test clips, target-absent behavior, synthetic extraction and reference-swap control.
- [x] Reproduce results, preserve sources, report limitations, append [SOL] findings to root TRACKER.md.

## Predeclared screen

Research model: official positive/negative-reference TSE improved monaural checkpoint (7,720,466 bytes), SHA-256 b609e3c0a32cb679af37fbebc61962c6ac7dac3de218a56fcae1c5dbe9586d7a. Fixed pretrained weights; no optimizer or training. One owner reference and one nuisance reference remain fixed for the owner tests.

Primary smoke screen: test owner-active recall >=85% at <=5% acceptance of test friend-active frames, with threshold chosen ONLY on separate dev owner/negative recordings. Presence score is extracted/input energy retention (relative, not an absolute loudness gate), not a calibrated probability. Preserve outputs whether the screen passes or fails. Activity masks are inherited telemetry, not independent speech annotation.

Synthetic 0 dB source-power overlap: require >=3 dB SI-SDR improvement against the known injected owner-recording component; run reference-swap control on the exact same mixture to check conditioning. These are activity-selected recordings including ambience, not clean stems or field overlap proof. Never replace original audio with model output.

## Decisions / provenance (append-only)

- [SOL] 2026-10-26: User established SOL_AREA as the new workspace and authorized root TRACKER.md append-only updates with [SOL] attribution. Other folders are read-only. Existing experiments remain historical evidence, not copied over or modified.
- [SOL] 2026-10-26: Enrollment found: corpus/ENROLL_hindi_3398.wav (120.1 s, 16 kHz mono) plus corpus/REC_0001_2749.wav (330.14 s), REC_0002_3173.wav (440.18 s), REC_0003_469205.wav (170.10 s). Model eval will use short copied excerpts, not an enrollment derived from test audio.
- [SOL] 2026-10-26: Parent environment has CPU-only torch 2.14.1, no CUDA, torchaudio, ONNX Runtime or TensorFlow. Reuse torch read-only; put minimal pure-Python dependencies in SOL_AREA/deps, not parent .venv. No bulk toolkit/training environment installation.
- [SOL] 2026-10-26: Research lead is https://github.com/xu-shitong/TSE-through-Positive-Negative-Enroll at c8fb49bdd2a25f0753563b2884fd49c2a35ee8e6, checkpoint Hugging Face ShitongXu/TSE-Pos-Neg-Enroll at 86f664b56ca0e315475d3579f54e407e0470ee32. Model card license CC-BY-NC-ND-4.0; upstream USEF-derived code also has non-commercial terms. Not cleared for a public/commercial product. Evaluating a research candidate is not adopting it for deployment.
- [SOL] 2026-10-26: Setup installed only espnet 202412, torch-complex 0.4.4 and typeguard 2.13.3 with --no-deps/--no-compile into SOL_AREA/deps. Downloads/cache/temp/source copies stay here; parent torch reused read-only. Strict checkpoint load succeeded: 1,881,017 parameters, frozen state SHA-256 2a35dc62e0ef0f94db1f4c5b3592213c4c43e67eba57a98f8b7b2f51deb019ff. Six deterministic arithmetic/threshold checks pass.
- [SOL] 2026-10-26: run01 FAIL: dev threshold gives test recall 1/46 (2.17%), test negative acceptance 0/68; test AUC 0.983 hides dev AUC 0.013 and failed threshold transfer. Synthetic owner SI-SDR improves +3.20 dB, but swapping reference still yields owner-favored output (friend-reference SI-SDR owner +0.75 dB versus friend -11.36 dB). Improved separation is not identity proof. Weights unchanged and sources intact.
- [SOL] 2026-10-26: Before run02: reference audit found original friend reference 1-4 s contains only 17/60 active frames, whereas 18-21 s has 55/60 and does not overlap the 8-14 s test. Controlled follow-up uses 18-21 s friend reference and complementary speech references: positive = target + 10 dB-lower non-target reference, negative = same non-target component. Swap target/non-target for control. This also gives the detector a SAME-RECORDING friend-negative reference, making rejection easier than an unseen-person product test. No model/threshold/hyperparameter optimization on test scores; preserve run01 as negative evidence. Same screens. This is a positive/negative-reference TSE test, not the promised single-reference pVAD product configuration.
- [SOL] 2026-10-26: run02 partial success / primary screen FAIL. Same frozen 1,881,017-parameter model switches extracted speaker on the exact same synthetic mixture when references swap: owner reference gives owner SI-SDR +3.66 dB (+3.59 improvement); friend reference gives friend SI-SDR +7.38 dB (+7.32 improvement), owner SI-SDR -25.83 dB. This demonstrates reference conditioning without weight updates in this controlled case. It does NOT validate unknown-speaker rejection or the single-reference product setup. Dev-selected retention threshold still yields dev owner recall 0/104 and test owner recall 21/46 (45.65%), false-owner 0/68. Extraction quality is not a calibrated owner-presence probability.
- [SOL] 2026-10-26: Repeated run03: all run02/run03 metrics exactly match except wall timing; 960 score rows byte-identical, 8 extracted audio arrays sample-identical. verify.py confirms 11 original audio/telemetry files and all 6 downloaded asset hashes unchanged; model state hashes unchanged. Tests 6/6 pass. verification.json is idempotent (rerun asserts same content instead of rewriting it).
- [SOL] 2026-10-26: Root TRACKER.md updated only by appending [SOL] entries, including earlier findings in this chat and the present negative/positive outcomes. Parent pipeline/firmware/dependencies/labels and ARGON_AREA were not modified. Private/derived audio, vendor code, dependencies and models excluded by SOL_AREA/.gitignore; nothing staged or committed.

## Next / not established

- Shared frozen weights plus reference conditioning is executable; a public-scale reliable owner tagger is not proven.
- Next discriminating model test: an actual single-reference personal VAD or TSE model with explicit target-ABSENT evaluation. Do not turn retention into identity by test-threshold tuning. Keep original stereo channels as evidence.
- This small candidate is research-only/restrictively licensed and needs an additional non-target reference. It must not silently become the public product architecture.
- New recordings are not required for another offline model smoke test, but independent multi-session speech/overlap labels are needed before claiming field accuracy. No additional user data or paid service was needed for this experiment.
