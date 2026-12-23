# Spatial acoustic fingerprint: exploratory results

Date: 2026-10-26. **Neither candidate cleared the predeclared screen. Nothing is promoted.**

## What was tested

Eight whole-recording holdouts, 5,500 selected 50 ms frames: 1,619 owner and 3,881 negative. For each outer test recording, fit a fixed regularized logistic model on the other seven. Choose its acceptance threshold from inner whole-recording-held-out scores on those seven at empirical <=5% negative acceptance. No test labels enter fitting or threshold selection. Standardization is fitted on training frames only, never on a test session. Recordings have equal total fitting weight before class weighting. No temporal smoothing, NN, cloud API, firmware change, or audio filtering.

All models output owner acceptance versus abstention. Recall loss is withheld owner evidence, not proof of an other speaker. Accepted fraction below is selected-frame coverage, not whole-day coverage.

Broad ratios: 100-6000 / 100-300 / 300-2000 / 2000-6000 Hz top/front energy ratios. Fine ratios: eight bands between 100 and 6000 Hz. Complex spatial: fine ratios plus real/imaginary normalized cross-spectrum per band. Shape/phase removes each frame's mean band ratio. This is a compact RTF-related proxy, not a full source-separated RTF estimator.

Causal noise subtraction: per-channel, per-band 20th percentile over the latest 200 PRIOR telemetry-inactive frames. Subtract from current energy with a 5% relative energy floor. No owner labels, no future frames. Its success depends on inactive frames actually representing background; continuous music can leave that estimate stale. This follow-up was declared after seeing the first five arms, so the overall study is exploratory.

## Pooled results

| Arm | Owner recall | False-owner rate | Owner precision | Accepted fraction | TP / FP |
|---|---:|---:|---:|---:|---:|
| incumbent_slice_rule | 88.6% | 3.3% | 91.7% | 28.4% | 1434 / 130 |
| broad_ratios | 75.2% | 5.0% | 86.3% | 25.7% | 1217 / 194 |
| fine_ratios | 61.0% | 4.1% | 86.1% | 20.9% | 987 / 160 |
| complex_spatial | 70.9% | 4.3% | 87.4% | 23.9% | 1148 / 165 |
| shape_phase | 65.8% | 4.4% | 86.2% | 22.5% | 1065 / 170 |
| noise_subtracted | 72.5% | 5.1% | 85.5% | 24.9% | 1173 / 199 |
| raw_plus_subtracted | 75.0% | 4.9% | 86.3% | 25.6% | 1214 / 192 |
| telemetry_model | 61.1% | 5.7% | 81.8% | 22.0% | 989 / 220 |

Incumbent is the existing frozen 2 s slice replay, evaluated on exactly the same selected frames. It is NOT the learned telemetry_model arm. Its historical thresholds were developed using this campaign, so it is a reference, not an untouched out-of-campaign test.

## Every recording

### incumbent_slice_rule

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.923 | 89.0% | 4.4% | 65 |
| REC_0013_36898 | 719 / 310 | 0.916 | 89.3% | 6.1% | 19 |
| REC_0002_229250 | 157 / 0 | - | 93.0% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 79.9% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 1.2% | 6 |
| REC_0004_2638 | 0 / 514 | - | - | 7.8% | 40 |
| REC_0005_2642 | 0 / 786 | - | - | 0.0% | 0 |
| REC_0006_2645 | 0 / 295 | - | - | 0.0% | 0 |

### broad_ratios

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.950 | 82.4% | 4.0% | 59 |
| REC_0013_36898 | 719 / 310 | 0.886 | 73.0% | 15.8% | 49 |
| REC_0002_229250 | 157 / 0 | - | 86.6% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 49.1% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 7.3% | 37 |
| REC_0004_2638 | 0 / 514 | - | - | 2.5% | 13 |
| REC_0005_2642 | 0 / 786 | - | - | 4.3% | 34 |
| REC_0006_2645 | 0 / 295 | - | - | 0.7% | 2 |

### fine_ratios

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.906 | 56.1% | 2.9% | 43 |
| REC_0013_36898 | 719 / 310 | 0.888 | 70.9% | 9.7% | 30 |
| REC_0002_229250 | 157 / 0 | - | 70.1% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 26.6% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 12.6% | 64 |
| REC_0004_2638 | 0 / 514 | - | - | 0.6% | 3 |
| REC_0005_2642 | 0 / 786 | - | - | 2.3% | 18 |
| REC_0006_2645 | 0 / 295 | - | - | 0.7% | 2 |

### complex_spatial

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.948 | 72.6% | 4.4% | 64 |
| REC_0013_36898 | 719 / 310 | 0.886 | 77.2% | 13.2% | 41 |
| REC_0002_229250 | 157 / 0 | - | 68.8% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 40.2% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 3.4% | 17 |
| REC_0004_2638 | 0 / 514 | - | - | 1.8% | 9 |
| REC_0005_2642 | 0 / 786 | - | - | 3.1% | 24 |
| REC_0006_2645 | 0 / 295 | - | - | 3.4% | 10 |

### shape_phase

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.945 | 67.8% | 3.5% | 51 |
| REC_0013_36898 | 719 / 310 | 0.865 | 72.5% | 14.5% | 45 |
| REC_0002_229250 | 157 / 0 | - | 56.7% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 39.1% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 3.6% | 18 |
| REC_0004_2638 | 0 / 514 | - | - | 1.4% | 7 |
| REC_0005_2642 | 0 / 786 | - | - | 3.3% | 26 |
| REC_0006_2645 | 0 / 295 | - | - | 7.8% | 23 |

### noise_subtracted

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.947 | 82.4% | 5.0% | 73 |
| REC_0013_36898 | 719 / 310 | 0.909 | 68.0% | 10.0% | 31 |
| REC_0002_229250 | 157 / 0 | - | 86.0% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 45.0% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 9.1% | 46 |
| REC_0004_2638 | 0 / 514 | - | - | 3.7% | 19 |
| REC_0005_2642 | 0 / 786 | - | - | 3.2% | 25 |
| REC_0006_2645 | 0 / 295 | - | - | 1.7% | 5 |

### raw_plus_subtracted

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.952 | 84.1% | 4.2% | 62 |
| REC_0013_36898 | 719 / 310 | 0.874 | 73.4% | 17.4% | 54 |
| REC_0002_229250 | 157 / 0 | - | 87.3% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 39.1% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 5.9% | 30 |
| REC_0004_2638 | 0 / 514 | - | - | 2.7% | 14 |
| REC_0005_2642 | 0 / 786 | - | - | 3.8% | 30 |
| REC_0006_2645 | 0 / 295 | - | - | 0.7% | 2 |

### telemetry_model

| Recording | Owner / negative frames | AUC | Recall | False-owner | FP |
|---|---:|---:|---:|---:|---:|
| REC_0001_2618 | 574 / 1470 | 0.956 | 31.9% | 0.1% | 2 |
| REC_0013_36898 | 719 / 310 | 0.679 | 85.3% | 62.3% | 193 |
| REC_0002_229250 | 157 / 0 | - | 75.8% | - | 0 |
| REC_0007_2651 | 169 / 0 | - | 43.8% | - | 0 |
| REC_0003_430990 | 0 / 506 | - | - | 2.6% | 13 |
| REC_0004_2638 | 0 / 514 | - | - | 0.6% | 3 |
| REC_0005_2642 | 0 / 786 | - | - | 0.6% | 5 |
| REC_0006_2645 | 0 / 295 | - | - | 1.4% | 4 |

## Predeclared screen

Pass requires >=5 percentage points more pooled owner recall than broad ratios, <=5% pooled false-owner, and <=10% false-owner on every negative-containing recording.

| Candidate | Recall gain | Worst recording false-owner | Screen |
|---|---:|---:|---|
| broad_ratios | +0.0 pp | 15.8% | FAIL |
| fine_ratios | -14.2 pp | 12.6% | FAIL |
| complex_spatial | -4.3 pp | 13.2% | FAIL |
| shape_phase | -9.4 pp | 14.5% | FAIL |
| noise_subtracted | -2.7 pp | 10.0% | FAIL |
| raw_plus_subtracted | -0.2 pp | 17.4% | FAIL |
| telemetry_model | -14.1 pp | 62.3% | FAIL |

## What these results do and do not establish

- More spectral detail and compact phase/coherence features did not improve the tested linear detector. This does not prove all RTF estimators, temporal models, or arrays cannot work.
- Simple causal inactive-frame noise subtraction did not improve pooled recall. It is not a validated fix for road noise or music.
- The broad-ratio pooled 5.0% false-owner rate hides 15.8% on REC_0013. Calibration on other recordings did not enforce the test-recording safety budget.
- Removing overall level-ratio information (shape_phase) did not uncover a stronger gain-independent identity cue in this representation.
- Hand truth is reconstructed from the incumbent pred plus wrong flags, with unmarked decisions assumed correct. It excludes pred=none, marked overlap and missing audio. This is selected legacy truth, not a fresh independent annotation of all speech.
- REC_0013 protocol negatives include silence/noise, not exclusively other speech. Other-only session labels also cover noise within active frames. Reported false-owner rates are therefore negative-frame acceptance, not pure non-owner-speech error.
- All files share one recording campaign. A recording holdout is weaker than a held-out day, wearer, enclosure, or guaranteed different speaker/environment. Only two captures contain both classes. Single-class AUC is undefined. Adjacent frames are correlated; 5,500 frames are not 5,500 independent trials. No zero-error or confidence-bound claim.
- Street REC_0008, music REC_0015-17, real overlap, motion, and new placements are not scored here. No generalization claim for those cases. One unmatched trailing telemetry frame in REC_0007 is excluded; exact audio-time and zero-drop checks pass on the remainder.
- Same filtering on both microphones does not itself create differential group delay. A bad naive-mix transcription result does not establish that aligned beamforming is impossible, and equal port recess depth alone does not prove identical acoustic transfer functions.

## Decision and next discriminating test

Keep firmware and shipping pipeline unchanged. Do not train a bigger network on these same labels or promote a pooled result. The next useful experiment changes the evidence: a temporary collar-height owner mic plus the existing outward reference, compared with the original pendant in matched close-left/right, head-turn, walking and overlap takes. A removable baffle can be a separate third condition, not combined with relocation. Use independent owner/other/overlap annotations, >=3 new sessions, a frozen dev threshold, and report per-condition recall, negative acceptance and abstention. Suggested predeclared target: >=85% clean-owner recall at <=1% other-speech false-owner on each test condition; overlap remains a separate safety test, not automatic owner verification. These are proposed targets, not measured achievements.

## Reproduction / provenance

- `probe.py run04` reproduces the feature/model experiment; output directory must be new.
- `summarize.py run04` adds this report and exact incumbent metrics.
- `python -m unittest test_probe -v`: 11 checks cover gain invariance, channel swapping, known gain, zero input, threshold ties/budget, protocol boundaries, and causal subtraction.
- `results.json` records source SHA-256, code SHA-256, package versions, parent commit, config, every fold and its frozen threshold. `predictions.csv` retains per-frame evidence. `probe_snapshot.py` preserves the executed implementation.
- Parent reference: `ba671efd00bc02bc25753bfb1b79a927e68250ca` (working tree already modified at session start).
- Incumbent implementation SHA-256: `c3f28974633c4f79d8dadcfbfcb6eab893ebe1d12a8ce4d3102d2e503176e559`.
- Every WAV, telemetry and hand-key source SHA-256 rechecked unchanged after execution.
