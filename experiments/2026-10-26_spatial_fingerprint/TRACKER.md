# Spatial fingerprint experiment tracker

## Plan (2026-10-26, before execution)

- [x] Read handoff, parent tracker, research brief, existing probes and label loaders.
- [x] Implement relative spectral amplitude / complex cross-spectrum probe and deterministic checks (8/8).
- [x] Run eight whole-recording holdouts with nested recording-held-out threshold calibration (run02).
- [x] Reproduce outputs, inspect failure cases, write measured report and next decision.

Hypothesis: the frequency-dependent two-channel acoustic path retains useful information lost by scalar lag/level/coherence telemetry. This is a label-prior experiment, not source separation or proof of identity.

Predeclared screen: at least +5 percentage points pooled owner recall versus the learned broad-band-ratio baseline, with pooled false-owner rate <=5%, and no negative-containing recording above 10% false-owner. Thresholds must come from inner out-of-recording predictions on outer-training data only. Report all folds even if the screen fails. Do not deploy regardless of screen outcome: all captures are from one campaign and real music/overlap lacks reliable truth.

Use eight existing N0 captures and their existing labels. Preserve hand-key selection (decided frames, wrong flag inverted), exclude missing audio and marked overlap, score only telemetry-active labelled frames for comparability. This selection is biased and is not whole-day speech coverage. REC_0013 negatives include noise, not solely other speech. Single-class recordings have undefined AUC. No test-session centering or rank normalization.

## Decisions (append-only)

- 2026-10-26: Isolate in this folder rather than changing the frozen parent or sibling research branch. Existing numpy/scipy/scikit-learn are sufficient; no installation or API spend.
- 2026-10-26: Fixed regularized logistic model, no hyperparameter search. Compare scalar telemetry, broad ratios, finer spectral ratios, and complex spatial features. Inner OOF thresholding is a diagnostic, not a calibrated probability guarantee.
- 2026-10-26: First run stopped at alignment assertion: REC_0007 has 204 telemetry frames but 203 complete WAV frames. Restrict allowance to one trailing telemetry frame and record it as excluded; keep zero-drop and exact audio-time assertions. No interior truncation or source repair.
- 2026-10-26: Initial screen failed: complex spatial recall 70.9% versus broad ratios 75.2%; broad ratios pooled FPR 5.0% hides REC_0013 FPR 15.8%. Follow-up declared BEFORE execution: causal per-band background subtraction using ONLY earlier telemetry-inactive frames, 20th percentile of latest 200 inactive frames, no owner labels or active-session centering. Compare raw broad ratios with corrected broad ratios and their concatenation under the identical nested protocol. Same +5-point / <=5%-pooled / <=10%-per-negative-file screen; changes after run02 are exploratory. No music-performance claim without music truth.
- 2026-10-26: Follow-up failed: corrected-only recall 72.5% / FPR 5.1%; raw+corrected 75.0% / 4.9%, versus raw 75.2% / 5.0%. No promotion. Frozen incumbent replay on the same 5,500 selected frames = TP 1434, FP 130, recall 88.6%, FPR 3.3%, accepted-owner precision 91.7%. Its thresholds were developed on this campaign, so comparison is not independent validation. See run03/REPORT.md for every fold and protocol/legacy-truth caveats.
- 2026-10-26: Verification: 11/11 tests pass; run03/run04 results.json and predictions.csv byte-identical (38,500 rows); all original five arms unchanged from run02; every input WAV/telemetry/hand-key SHA-256 rechecked unchanged. Existing parent git changes left alone. No API calls, installation, firmware or parent tracker edits.

## Next / blocked

- Do not enlarge the model or claim perfect attribution from these results. Keep both channels as evidence; audio was never gated.
- Next discriminating experiment: matched original pendant vs temporary collar-height owner mic with outward reference, removable baffle as a separate condition, on >=3 newly annotated sessions. Proposed clean-speech target: >=85% owner recall with <=1% other-speech false-owner per condition; overlap scored separately. Targets require user agreement, not silently adopted product requirements.
- Blocked on new physical recordings and independent owner/other/overlap truth. Existing music/street recordings remain unscored here; do not extrapolate.

## Pendant-only follow-up (user correction, 2026-10-26)

**Hard constraint: keep the existing pendant and mic positions/orientation. Collar relocation is rejected.** This supersedes the proposed physical next steps above. No hardware changes are in scope.

- [x] Test causal temporal controls versus instantaneous versions on identical frames.
- [x] Test nonlinear owner/negative spatial likelihood templates, combining all bands versus strongest-band glimpses.
- [x] Verify causality and source preservation, reproduce outputs, document every fold and next decision.

Hypothesis: the earlier linear frame classifier discards nonlinear spatial matches and syllable-scale continuity; dominant-source measurement is not the same as owner-presence detection. Match three spatial features (band ILD and real/imag cross-coherence) per band using class-conditional shrinkage Gaussian templates. Compare mean-band score with strongest-three-band score. Both instant and causal 500 ms versions, plus broad-ratio and complex-feature logistic controls. No new hyperparameter search. All thresholds use the same inner recording-held-out protocol.

Predeclared screen: >=5 pp recall gain over the CAUSAL broad-ratio control, pooled FPR <=5%, and every negative-containing capture FPR <=10%. Report instantaneous-to-causal changes, including any boundary smearing. Existing firmware is still only a historical reference. All legacy truth limitations carry forward. Glimpse scoring is a hypothesis about mixture detection, not proof of source separation; overlap and real music remain unvalidated. No model promotion on this campaign alone.

- 2026-10-26: presence01 result: broad causal recall 84.5% / FPR 4.6%; nonlinear template mean causal 89.1% / 3.9%, worst negative-capture FPR 7.7%. Gain +4.57 pp narrowly fails the predeclared >=5 pp bar. Strongest-band glimpses 86.4% / 4.7%, not superior. Temporal context alone accounts for +9.3 pp in broad-ratio recall. Do not conflate this with clean waveform extraction or identity proof.
- 2026-10-26: Before mixture execution: source-disjoint synthetic stress test using owner REC_0002/0007 crossed with laptop REC_0003 and close friend REC_0006, SNR -5/0/+5 dB. Exclude BOTH source recordings from model fit AND inner threshold calibration. Score paired owner-present mixtures and owner-absent copies of the same interferer on owner-source telemetry-active frame positions. Keep identical gain on both channels. Metrics are synthetic source-presence, not independent speech truth or real music performance. Pass screen: template beats causal broad ratios by >=5 pp recall at each of -5 and 0 dB without worse absent-owner acceptance (and <=5% absent-owner acceptance per SNR pooled). Report every pair regardless. No changes to model parameters after presence01.
- 2026-10-26: Mixture screen FAIL despite useful gains. At -5/0/+5 dB, broad control recall 19.8/40.2/56.7%, template mean causal 33.7/53.7/65.6%. But absent-owner acceptance rises from 0/652 to 6/652 at every SNR (same scaled negative examples, not independent repeats). Gains are not enough for a reliable overlap labeler. See mixtures01/results.json and presence01/REPORT.md.
- 2026-10-26: Post-hoc transition diagnostic: within +/-500 ms of adjacent known label changes, 60 owner +58 negative scored frames. Template instant -> causal recall 66.7->76.7%, false-owner 24.1->43.1% (14->25 negative frames). Naive temporal pooling leaks labels across changes. A higher pooled recall is not a safe word-attribution result.
- 2026-10-26: Verification: 17/17 deterministic tests pass. presence01/presence02 result JSON +44,000 prediction rows byte-identical; mixtures01/mixtures02 result JSON +15,648 prediction rows byte-identical. Every original evidence SHA-256 unchanged. Writes restricted to this lab folder; no new dependencies, APIs, firmware or parent changes.
- 2026-10-26: New software direction: enrollment-conditioned frame-level personal VAD / target-speaker extraction using continuous acoustic context, plus spatial evidence, explicit overlap states, and separately tested buffered lookahead. Verified primary research/code references in presence01/REPORT.md. Prior short-turn cosine voiceprint failure is not evidence against the whole target-conditioned neural approach. None installed or run here; preserve that distinction.

### Current next step / residual

No hardware change is required or proposed. The small nonlinear spatial matcher is a research lead, not a replacement for the incumbent. The next meaningful experiment tests pretrained target-conditioned models on the same fixed stereo recordings, with owner-ABSENT cases and speaker-boundary safety as first-class metrics. Further model setup must respect this folder's no-dependency-installation rule (a separately authorized environment would be needed if dependencies are missing). Independent multi-session owner/other/overlap labels remain necessary for a field-accuracy claim, but they do not prevent more source-disjoint offline tests.
