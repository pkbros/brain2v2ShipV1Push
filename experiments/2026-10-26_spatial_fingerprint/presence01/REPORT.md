# Pendant-only: nonlinear spatial likelihoods and temporal context

**Constraint:** existing pendant, microphone positions and orientation unchanged. Collar relocation is rejected. All prior physical-next-step proposals are superseded.

## Findings

- Causal 500 ms context improves broad-ratio owner recall from 75.2% to 84.5%. The earlier frame-only versus 2 s incumbent comparison did not isolate this temporal advantage.
- Nonlinear per-band spatial likelihoods plus causal context reach 89.1% recall / 3.9% negative-frame false-owner, versus 84.5% / 4.6% for temporal broad ratios. This is a lead, not a passed acceptance screen or new field validation.
- The template model reduces REC_0013 held-out false-owner from 18.7% to 7.7%, but quiet-owner REC_0002 recall drops from 83.4% to 70.7%. Report both.
- Source-disjoint synthetic mixtures show a real recall gain, but absolute recall remains poor and absent-owner acceptance rises relative to the broad-ratio control. No screen passes.
- Naive smoothing smears boundaries: the template false-owner rate near known label transitions increases from 24.1% to 43.1% (58 selected negative frames). Higher pooled recall must not be treated as safer word attribution.

## Methods

Same eight captures and 5,500 selected legacy-labelled frames as the initial probe. Whole-recording outer holdouts; thresholds come only from inner recording-held-out predictions on remaining recordings at empirical <=5% negative acceptance. No threshold tuning on outer test labels. Hyperparameters are fixed in presence_config.json.

The template model fits owner and negative class-conditional Gaussian spatial distributions for each of eight bands, with 20% covariance shrinkage. Each band uses top/front level ratio and real/imag normalized cross-spectrum. The bounded log-likelihood ratio is combined across all bands (template_mean) or the strongest three (template_glimpses). It is a nonlinear spatial pattern matcher, NOT an enrolled neural speaker-identity model. The pattern is not guaranteed to be owner-unique.

Every causal variant averages the current and nine preceding frame scores. Scores are computed on the full chronological stream, including inactive and unlabelled frames, BEFORE evaluation selects labelled active frames. This avoids accidentally smoothing across removed time gaps. It uses no future samples and does not filter audio.

## Real-capture pooled results

| Arm | Recall | False-owner | Precision | TP / FP |
|---|---:|---:|---:|---:|
| broad | 75.2% | 5.0% | 86.3% | 1217 / 194 |
| broad_causal | 84.5% | 4.6% | 88.5% | 1368 / 178 |
| complex | 70.9% | 4.3% | 87.4% | 1148 / 165 |
| complex_causal | 81.1% | 3.9% | 89.7% | 1313 / 150 |
| template_mean | 84.4% | 4.3% | 89.1% | 1366 / 167 |
| template_mean_causal | 89.1% | 3.9% | 90.4% | 1442 / 153 |
| template_glimpses | 71.1% | 4.4% | 87.1% | 1151 / 171 |
| template_glimpses_causal | 86.4% | 4.7% | 88.5% | 1399 / 182 |

The earlier frozen firmware replay was 88.6% recall / 3.3% false-owner on this selection. Its thresholds were historically tuned on this campaign; it is not independent validation and the new template is not a demonstrated overall replacement.

### Predeclared real-capture screen

>=5 pp recall gain over causal broad ratios, pooled false-owner <=5%, and every negative-containing capture false-owner <=10%.

| Arm | Recall gain vs causal broad | Worst capture false-owner | Screen |
|---|---:|---:|---|
| broad | -9.33 pp | 15.8% | FAIL |
| broad_causal | +0.00 pp | 18.7% | FAIL |
| complex | -13.59 pp | 13.2% | FAIL |
| complex_causal | -3.40 pp | 11.9% | FAIL |
| template_mean | -0.12 pp | 11.3% | FAIL |
| template_mean_causal | +4.57 pp | 7.7% | FAIL |
| template_glimpses | -13.40 pp | 10.0% | FAIL |
| template_glimpses_causal | +1.91 pp | 6.8% | FAIL |

### broad: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 82.4% | 4.0% | 0.950 |
| REC_0013_36898 | 719 / 310 | 73.0% | 15.8% | 0.886 |
| REC_0002_229250 | 157 / 0 | 86.6% | - | - |
| REC_0007_2651 | 169 / 0 | 49.1% | - | - |
| REC_0003_430990 | 0 / 506 | - | 7.3% | - |
| REC_0004_2638 | 0 / 514 | - | 2.5% | - |
| REC_0005_2642 | 0 / 786 | - | 4.3% | - |
| REC_0006_2645 | 0 / 295 | - | 0.7% | - |

### broad_causal: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 81.2% | 4.1% | 0.935 |
| REC_0013_36898 | 719 / 310 | 91.4% | 18.7% | 0.950 |
| REC_0002_229250 | 157 / 0 | 83.4% | - | - |
| REC_0007_2651 | 169 / 0 | 67.5% | - | - |
| REC_0003_430990 | 0 / 506 | - | 5.1% | - |
| REC_0004_2638 | 0 / 514 | - | 1.8% | - |
| REC_0005_2642 | 0 / 786 | - | 3.1% | - |
| REC_0006_2645 | 0 / 295 | - | 0.0% | - |

### complex: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 72.6% | 4.4% | 0.948 |
| REC_0013_36898 | 719 / 310 | 77.2% | 13.2% | 0.886 |
| REC_0002_229250 | 157 / 0 | 68.8% | - | - |
| REC_0007_2651 | 169 / 0 | 40.2% | - | - |
| REC_0003_430990 | 0 / 506 | - | 3.4% | - |
| REC_0004_2638 | 0 / 514 | - | 1.8% | - |
| REC_0005_2642 | 0 / 786 | - | 3.1% | - |
| REC_0006_2645 | 0 / 295 | - | 3.4% | - |

### complex_causal: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 83.3% | 6.1% | 0.954 |
| REC_0013_36898 | 719 / 310 | 91.0% | 11.9% | 0.945 |
| REC_0002_229250 | 157 / 0 | 69.4% | - | - |
| REC_0007_2651 | 169 / 0 | 42.6% | - | - |
| REC_0003_430990 | 0 / 506 | - | 0.8% | - |
| REC_0004_2638 | 0 / 514 | - | 0.0% | - |
| REC_0005_2642 | 0 / 786 | - | 2.4% | - |
| REC_0006_2645 | 0 / 295 | - | 0.0% | - |

### template_mean: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 88.0% | 5.1% | 0.961 |
| REC_0013_36898 | 719 / 310 | 86.5% | 11.3% | 0.929 |
| REC_0002_229250 | 157 / 0 | 83.4% | - | - |
| REC_0007_2651 | 169 / 0 | 63.9% | - | - |
| REC_0003_430990 | 0 / 506 | - | 3.4% | - |
| REC_0004_2638 | 0 / 514 | - | 0.2% | - |
| REC_0005_2642 | 0 / 786 | - | 3.1% | - |
| REC_0006_2645 | 0 / 295 | - | 5.1% | - |

### template_mean_causal: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 87.1% | 6.1% | 0.951 |
| REC_0013_36898 | 719 / 310 | 97.2% | 7.7% | 0.974 |
| REC_0002_229250 | 157 / 0 | 70.7% | - | - |
| REC_0007_2651 | 169 / 0 | 78.1% | - | - |
| REC_0003_430990 | 0 / 506 | - | 4.3% | - |
| REC_0004_2638 | 0 / 514 | - | 0.0% | - |
| REC_0005_2642 | 0 / 786 | - | 1.9% | - |
| REC_0006_2645 | 0 / 295 | - | 0.7% | - |

### template_glimpses: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 73.3% | 4.4% | 0.945 |
| REC_0013_36898 | 719 / 310 | 70.9% | 10.0% | 0.882 |
| REC_0002_229250 | 157 / 0 | 86.0% | - | - |
| REC_0007_2651 | 169 / 0 | 50.3% | - | - |
| REC_0003_430990 | 0 / 506 | - | 2.2% | - |
| REC_0004_2638 | 0 / 514 | - | 1.8% | - |
| REC_0005_2642 | 0 / 786 | - | 4.7% | - |
| REC_0006_2645 | 0 / 295 | - | 6.1% | - |

### template_glimpses_causal: every holdout

| Capture | Owner / negative frames | Recall | False-owner | AUC |
|---|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 82.4% | 6.1% | 0.943 |
| REC_0013_36898 | 719 / 310 | 92.1% | 6.8% | 0.968 |
| REC_0002_229250 | 157 / 0 | 86.6% | - | - |
| REC_0007_2651 | 169 / 0 | 75.7% | - | - |
| REC_0003_430990 | 0 / 506 | - | 3.4% | - |
| REC_0004_2638 | 0 / 514 | - | 0.2% | - |
| REC_0005_2642 | 0 / 786 | - | 6.4% | - |
| REC_0006_2645 | 0 / 295 | - | 1.4% | - |

## Transition residual (post-hoc diagnostic, not a tuned criterion)

Selected scored frames within +/-500 ms of an adjacent pair of known, different legacy frame labels. Unknown labels are not invented. Only 60 owner and 58 negative frames qualify; these are correlated and do not cover every real speaker change.

| Arm | Boundary owner recall | Boundary false-owner | TP / FP |
|---|---:|---:|---:|
| broad | 50.0% | 24.1% | 30 / 14 |
| broad_causal | 60.0% | 41.4% | 36 / 24 |
| template_mean | 66.7% | 24.1% | 40 / 14 |
| template_mean_causal | 76.7% | 43.1% | 46 / 25 |

## Source-disjoint synthetic mixtures

Cross owner REC_0002/0007 with laptop REC_0003 or close-friend REC_0006 at -5/0/+5 dB. Both test source recordings are excluded from model fitting AND inner threshold calibration. Each positive is owner waveform + gain-scaled interferer; its paired negative is the same scaled interferer without owner. A single gain is applied to both channels, preserving each recorded source's channel relationship. No waveforms are saved.

SNR refers to two-channel recorded-source power on the owner source's telemetry-active frames. Those recordings contain ambience; they are not isolated clean source stems. Evaluate only those owner-active positions, paired identically for negatives. Thus this is an activity-selected source-injection test, not independently annotated overlapping speech. Mixing recordings from different scenes lacks shared reverberation and does not simulate clipping, microphone nonlinearities, or pendant motion. Negatives at different SNRs are scaled copies, not independent trials.

| SNR | Arm | Source-presence recall | Owner-absent acceptance | TP / FP (652/class) |
|---|---|---:|---:|---:|
| -5 dB | broad_causal | 19.8% | 0.0% | 129 / 0 |
| -5 dB | complex_causal | 9.8% | 3.7% | 64 / 24 |
| -5 dB | template_mean_causal | 33.7% | 0.9% | 220 / 6 |
| -5 dB | template_glimpses_causal | 29.9% | 0.9% | 195 / 6 |
| +0 dB | broad_causal | 40.2% | 0.0% | 262 / 0 |
| +0 dB | complex_causal | 18.6% | 3.7% | 121 / 24 |
| +0 dB | template_mean_causal | 53.7% | 0.9% | 350 / 6 |
| +0 dB | template_glimpses_causal | 46.8% | 0.9% | 305 / 6 |
| +5 dB | broad_causal | 56.7% | 0.0% | 370 / 0 |
| +5 dB | complex_causal | 30.4% | 3.7% | 198 / 24 |
| +5 dB | template_mean_causal | 65.6% | 0.9% | 428 / 6 |
| +5 dB | template_glimpses_causal | 58.1% | 0.9% | 379 / 6 |

Predeclared mixture screen requires >=5 pp recall gain at BOTH -5 and 0 dB, without worse owner-absent acceptance than causal broad ratios, and <=5% owner-absent acceptance per SNR. **FAIL:** template_mean gains 14.0 / 13.5 pp recall but absent-owner acceptance rises from 0/652 to 6/652 at each SNR. Zero observed control errors does not establish a zero true false-positive rate.

### Every mixture pair

| Owner | Interferer | SNR | Arm | Recall | Absent-owner acceptance |
|---|---|---:|---|---:|---:|
| REC_0002_229250 | REC_0003_430990 | -5 | broad_causal | 24.8% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | -5 | complex_causal | 0.0% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | -5 | template_mean_causal | 11.5% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | -5 | template_glimpses_causal | 22.9% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +0 | broad_causal | 53.5% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +0 | complex_causal | 8.9% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +0 | template_mean_causal | 39.5% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +0 | template_glimpses_causal | 53.5% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +5 | broad_causal | 67.5% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +5 | complex_causal | 24.2% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +5 | template_mean_causal | 58.0% | 0.0% |
| REC_0002_229250 | REC_0003_430990 | +5 | template_glimpses_causal | 70.7% | 0.0% |
| REC_0002_229250 | REC_0006_2645 | -5 | broad_causal | 24.2% | 0.0% |
| REC_0002_229250 | REC_0006_2645 | -5 | complex_causal | 31.8% | 15.3% |
| REC_0002_229250 | REC_0006_2645 | -5 | template_mean_causal | 34.4% | 3.8% |
| REC_0002_229250 | REC_0006_2645 | -5 | template_glimpses_causal | 35.0% | 3.2% |
| REC_0002_229250 | REC_0006_2645 | +0 | broad_causal | 37.6% | 0.0% |
| REC_0002_229250 | REC_0006_2645 | +0 | complex_causal | 40.1% | 15.3% |
| REC_0002_229250 | REC_0006_2645 | +0 | template_mean_causal | 53.5% | 3.8% |
| REC_0002_229250 | REC_0006_2645 | +0 | template_glimpses_causal | 52.9% | 3.2% |
| REC_0002_229250 | REC_0006_2645 | +5 | broad_causal | 63.7% | 0.0% |
| REC_0002_229250 | REC_0006_2645 | +5 | complex_causal | 51.0% | 15.3% |
| REC_0002_229250 | REC_0006_2645 | +5 | template_mean_causal | 62.4% | 3.8% |
| REC_0002_229250 | REC_0006_2645 | +5 | template_glimpses_causal | 64.3% | 3.2% |
| REC_0007_2651 | REC_0003_430990 | -5 | broad_causal | 16.0% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | -5 | complex_causal | 3.6% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | -5 | template_mean_causal | 27.8% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | -5 | template_glimpses_causal | 4.7% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +0 | broad_causal | 34.9% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +0 | complex_causal | 10.7% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +0 | template_mean_causal | 52.7% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +0 | template_glimpses_causal | 14.8% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +5 | broad_causal | 48.5% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +5 | complex_causal | 22.5% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +5 | template_mean_causal | 66.9% | 0.0% |
| REC_0007_2651 | REC_0003_430990 | +5 | template_glimpses_causal | 27.8% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | -5 | broad_causal | 14.8% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | -5 | complex_causal | 4.7% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | -5 | template_mean_causal | 59.8% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | -5 | template_glimpses_causal | 56.8% | 0.6% |
| REC_0007_2651 | REC_0006_2645 | +0 | broad_causal | 35.5% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | +0 | complex_causal | 15.4% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | +0 | template_mean_causal | 68.0% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | +0 | template_glimpses_causal | 66.9% | 0.6% |
| REC_0007_2651 | REC_0006_2645 | +5 | broad_causal | 48.5% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | +5 | complex_causal | 24.9% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | +5 | template_mean_causal | 74.6% | 0.0% |
| REC_0007_2651 | REC_0006_2645 | +5 | template_glimpses_causal | 71.0% | 0.6% |

## Next direction within the fixed hardware

Keep this small spatial matcher as an experimental acoustic prior, not a final tagger. The materially different next candidate is enrollment-conditioned FRAME-LEVEL target speaker detection / target speaker extraction, evaluated before transcription. It uses continuous acoustics and a longer enrollment reference, rather than making an independent voiceprint cosine decision on every short turn. Combine with spatial evidence by a measured trained model, not an unvalidated AND/OR rule. A prior Resemblyzer failure does not prove all neural target-conditioned models fail.

Use multi-label owner-present / other-present / noise states so overlap is not forced into one speaker. Detecting owner presence is NOT proof that all words in a mixed frame are owner words. Preserve both original channels; extracted audio is a derived hypothesis, never replacement evidence. Evaluate target-ABSENT mixtures, similar-voice friends, music/singing, recorded-owner playback and speaker changes. Test buffered lookahead as a separate latency/accuracy condition rather than silently requiring instantaneous ESP32 tagging. No such neural model was installed or run here.

### Verified research leads (read 2026-10-26; NOT measured on Brain2)

- [Personal VAD 2.0 paper](https://arxiv.org/html/2204.03793v2): target-conditioned streaming frame classification, with speaker conditioning and Conformer context. Original evaluation uses internal speech-query and concatenated datasets, not this pendant or proof of real-overlap safety; it notes similar-voice errors.
- [REAL-TSE baseline](https://github.com/REAL-TSE/wesep-real-tse): BSRNN target speaker extraction, causal/noncausal variants, embedding and contextual reference features. Repository links pretrained checkpoints and mixture+enrollment inference. Checkpoint download, compatibility, license and Brain2 performance are not verified here.
- [Positive/negative enrollment TSE](https://github.com/xu-shitong/TSE-through-Positive-Negative-Enroll): compares noisy target-present and target-absent enrollment references; official NeurIPS 2025 implementation links checkpoints. A possible way to condition on the wearer despite noisy enrollment, not a proven pendant solution.

## Limitations and verification

- Same legacy-label selection and one-campaign caveats as run03/REPORT.md. Pred=none excluded, missing audio/marked overlap excluded, unmarked decisions assumed correct. REC_0013 negatives include noise. Real street/music/overlap still unscored.
- Fixed-size class-conditional spatial templates are not proof of speaker identity. A different source with a matching acoustic path may pass. No audio-only method can guarantee identity if competing physical inputs produce indistinguishable channels.
- 17 deterministic tests pass. Source SHA-256 rechecks pass. Presence runs presence01/presence02 are compared byte-for-byte separately; mixture outputs retain all per-frame scores, frozen thresholds, source exclusions and actual component SNR.
- No paid APIs, dependency installation, parent changes, audio gating, or firmware changes.
- Reproduce from this folder using the parent .venv Python: `presence.py <new-presence-directory>`, `mixtures.py <new-mixture-directory>`, then `presence_report.py <presence-directory> <mixture-directory>`. Every output directory must be new and inside this experiment folder.
