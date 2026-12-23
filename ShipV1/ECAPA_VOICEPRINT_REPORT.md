# V4 ECAPA — local reconstruction and uncertain-only resolution

Date: 2026-10-27. Development replay, not independent validation. All V1–V3
outputs, human labels, old registrations and source recordings remain unchanged.
No installs, package/model downloads, cloud calls, training or MCP promotion.
Protocol: [ECAPA_EXPERIMENT_PROTOCOL.md](ECAPA_EXPERIMENT_PROTOCOL.md).

## 1. Measured outcome

On the **55 scored same-wearer/account-owner speech turns**, both spatial
candidates plus the uncertain-only resolver reach:

- **53 correct / 1 wrong / 1 uncertain** (96.4% exact turn labels on this set).
- **27/28 account-owner turns identified**; **0/27 false-owner labels observed**.
- Wrong labels marked accepted: **zero**. Review burden: A 27/55, B 25/55.
- One remaining wrong turn: REC_0015 turn 2, wearer called other. It is locked
  by the requested long-other policy, even though it is review flagged.
- One remaining uncertain turn: REC_0015 turn 10, timestamp-overlap guard blocks
  resolution. No thresholds/rules were relaxed to turn these into successes.

This does NOT establish 96.4% general product accuracy, biometric authentication
or zero false-owner risk on unseen voices. The same recordings motivated the
thresholds, channel selection, enrollment and policy changes.

### Four-stage comparison (correct / wrong / uncertain)

| Candidate | V3 spatial | V3 + Resemblyzer front (prior experiment) | V4 pause-refined spatial | V4 + uncertain-only ECAPA |
|---|---|---|---|---|
| A | 44 / 3 / 8 | 52 / 2 / 1 | 44 / 3 / 8 | **53 / 1 / 1** |
| B | 45 / 3 / 7 | 51 / 2 / 2 | 45 / 3 / 7 | **53 / 1 / 1** |

Backend, preprocessing, enrollment, primary channel AND fusion policy differ from
the prior experiment. This comparison cannot isolate volume normalization as the
cause of improvement. In particular, it is not a controlled same-backend/raw-vs-
normalized ablation and does not validate the asserted 10–15 dB causal explanation.

### Per recording (same-wearer target only)

| Recording | Speech turns | A V3 spatial | B V3 spatial | A ECAPA-resolved | B ECAPA-resolved |
|---|---:|---|---|---|---|
| REC_0013 | 9 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 | 9 / 0 / 0 |
| REC_0015 | 15 | 12 / 1 / 2 | 12 / 1 / 2 | 13 / 1 / 1 | 13 / 1 / 1 |
| REC_0019 | 9 | 4 / 1 / 4 | 5 / 1 / 3 | 9 / 0 / 0 | 9 / 0 / 0 |
| REC_0020 | 5 | 3 / 1 / 1 | 3 / 1 / 1 | 5 / 0 / 0 | 5 / 0 / 0 |
| REC_0003 | 17 | 16 / 0 / 1 | 16 / 0 / 1 | 17 / 0 / 0 | 17 / 0 / 0 |
| **Total** | **55** | **44 / 3 / 8** | **45 / 3 / 7** | **53 / 1 / 1** | **53 / 1 / 1** |

REC_0004 remains mounting-unknown and unscored. Noise and the mixed turn remain
outside the 55 single-speaker speech counts; they were not silently relabelled.

## 2. Pure-PyTorch loader and measured parity

The installed SpeechBrain/torchaudio wrappers are still absent. The earlier
inventory established that existing wrapper backends were unavailable; it did
not prove a custom local loader impossible. This task implements that loader in
`brain2/ecapa.py`, using the existing Torch and NumPy only.

Checkpoint:
`D:\HuggingFace_models\hub\models--speechbrain--spkrec-ecapa-voxceleb\snapshots\0f99f2d0ebe89ac095bcc5903c4dd8f72b367286\embedding_model.ckpt`

SHA-256: `0575cb64845e6b9a10db9bcb74d5ac32b326b8dc90352671d345e2ee3d0126a2`.

- **231/231 state tensors matched**, `load_state_dict(strict=True)`; CPU eval,
  deterministic algorithms, no optimizer/training.
- 80-bin power/log-mel frontend follows the supplied 400-point Hamming STFT,
  hop 160, constant center padding, HTK-mel triangles, sentence mean removal.
- Architecture: TDNN 80->1024; three 8-scale SE-Res2Net blocks (dilation 2/3/4);
  3072-channel MFA; attentive statistics pool; 6144 BN; 192 output; L2 norm.
- First independently cached legacy enrollment embedding: **0.999821 cosine**.
- Rebuilt **three-source** centroid versus legacy ECAPA centroid: **0.999898**.
- NEW **four-source** centroid versus legacy centroid: **0.997849** (>=0.99).

Strict tensor matching alone is not frontend parity. These numerical controls
provide compatibility evidence on cached enrollment examples; a direct installed
SpeechBrain reference forward across arbitrary inputs was not available/tested.

### Registration provenance

New file: `D:\projects\brain2v2\ShipV1\.runtime\models\ecapa_owner_gallery.npz`.
Its adjacent `.json` references the immutable enrollment artifact and all source/
mask/checkpoint hashes. Original gallery.npz and gallery_ecapa2.npz are untouched.

| Enrollment source | Selected 3 s windows (1.5 s hop) |
|---|---:|
| ENROLL_hindi_3398.wav | 79 |
| REC_0001_2749.wav | 214 |
| REC_0002_3173.wav | 255 |
| REC_0003_469205.wav | 91 |
| **Total** | **639** |

Where present, use supplied mask intervals to select window START times, as in
the historical registration protocol. Those old mask files include historical
energy filtering metadata (e.g. energy_floor=0.06). This provenance is recorded;
they are NOT new inference gates or exhaustive speech truth. No new RMS threshold
is added. Exact digital-zero windows are invalid, not quiet-speech rejection.

The legacy 0.005 RMS rule is reproduced ONLY for the first cached-embedding
parity probe; it is not used in the new registration or operational speech path.

## 3. Normalization: what was actually shown

Selected voiced intervals longer than 160 samples are individually scaled to
RMS .10 before concatenation. Whole-wave RMS normalization precedes the frontend.
For nonzero waveforms, this uses a measured RMS scale, not an amplitude acceptance
threshold. No samples are clipped or deleted by normalization.

- A real cached 3 s enrollment probe: scaling by .1x changes embedding components
  by at most **3.71e-7**; 5x had max difference **0.0** in that probe.
- A separate harmonic/noisy synthetic waveform passes the requested .1x/5x
  **absolute 1e-6** embedding tolerance in unit tests.
- Per-interval tests verify equalized RMS and unchanged sample count.

These tests concern multiplication of an already captured, unclipped waveform.
They do NOT guarantee immunity to clipping, quantization, added music, source
distance, reverberation or impostors. A gain applied to a mixture scales speech
and interference together; it does not improve within-interval SNR or separate
overlapping speakers. Sentence CMN removes a mean feature offset, not every
microphone/distance effect. Tiny <=160-sample interval exceptions are unnormalized
before pooling, so do not extend the simple single-waveform test to arbitrary
mixed-fragment pooling or arbitrarily tiny/subnormal amplitudes.

## 4. Cluster similarities — actual values, not the proposal's rounded claims

All-cluster scores below are an explicitly separate offline diagnostic. The
resolver itself requests only clusters needed by eligible decisions. These extra
diagnostic scores are never fed back to change locked spatial labels.

| Recording / session-cluster | Resemblyzer front | Resemblyzer top | ECAPA front | ECAPA top |
|---|---:|---:|---:|---:|
| REC_0013 wearer narration spk_1 | 0.8999 | 0.8391 | 0.8324 | 0.8231 |
| REC_0015 wearer-dominated spk_1 | 0.8411 | 0.7839 | 0.5936 | 0.6655 |
| REC_0015 other spk_2 | 0.8289 | 0.7888 | 0.3793 | 0.3184 |
| REC_0015 other spk_3 | 0.8025 | 0.7636 | 0.2158 | 0.2459 |
| REC_0019 wearer spk_1 | 0.8026 | 0.7790 | 0.4981 | 0.6760 |
| REC_0020 wearer spk_1 | 0.8168 | 0.7701 | 0.7194 | 0.7186 |
| REC_0003 playback spk_1, session 1 | 0.6172 | 0.5842 | 0.0345 | 0.0271 |
| REC_0003 playback spk_1, session 3 | 0.6389 | 0.6550 | 0.0174 | 0.0290 |
| REC_0008 friend / wearer spk_1 | 0.8168 | 0.7554 | 0.3166 | 0.3565 |
| REC_0008 likely account user beside pendant spk_2 | 0.7910 | 0.6958 | 0.4057 | 0.4416 |

Short clusters have no eligible score, not a fabricated match: REC_0013's first
noise-like spk_1 session, REC_0019 spk_2, two short REC_0003 pools, and REC_0004's
pools. See CLUSTER_SIMILARITIES.csv for every session (spk_1 is not global identity).

The owner-worn pools show useful separation from these non-owner pools. However,
the likely account user BESIDE the friend has Top **0.4416**, below the 0.55 owner
cutoff. Therefore the claim "every account-owner cluster is 0.656–0.828" excludes
this important condition. Ranking above the friend does not authenticate the user.
No threshold/channel was selected by per-row maximum after this replay.

## 5. Uncertain-only policy and locked decisions

- `owner_label == owner`: locked, even if hypothetical voice evidence disagrees.
- `owner_label == other` without short_utterance_review: locked.
- Only uncertain or short-review other is eligible; timestamp overlap blocks it.
- On >=2.5 s clusters: Top >=.55, Front >=.45 and cluster spatial share >=.40 can
  resolve owner. Top <.40 can resolve eligible turns other. Otherwise unchanged.
- Preserve owner_label/spatial_wearer_label; resolver output is separate. No
  existing review flags are removed and changes add experimental_ecapa_resolution.
- Operational evidence scope is requested-clusters-only. Separate diagnostic-all
  scores exist for the requested backend comparison, not a hidden owner veto.

Every locked label was asserted unchanged in the replay. “Confident” here is
the policy's definition, not a measured 93–97% probability. REC_0015 turn 2 remains
a known wearer miss because its other label lacks the eligible short-turn flag.

The pause refinement is a new `brain2/attribution_v4.py` adapter: suppress ONLY
multi_utterance_merged_turn when voiced_owner_fraction >=.85. Other flags remain.
Pure spatial labels stay 58/4/10 over 72 turns, but review load falls A 46->42,
B 45->38. REC_0013's nine speech turns are correct with zero review on both;
REC_0015's mixed turn remains flagged. Old attribution_v3.py was not edited.

### Special cases

- REC_0013 noise-as-words turn: unchanged other/review; identity does not repair STT.
- REC_0015 turn 10: overlap-blocked, remains uncertain. Mixed turn 14 remains
  other/review; its wearer-word boundary is still not independently time labelled.
- REC_0019 all nine returned turns correct after resolution, including its first
  human-labelled other turn; no anomaly exclusion was used.
- REC_0020 all five wearer turns correct; prior low-VAD speech-as-noise is now an
  eligible abstention/resolution, not deleted evidence.
- REC_0003 all 17 speech turns other after eligible negative resolution; noise
  remains separate. No full-audio/frame false-positive rate inferred.
- REC_0004 remains mounting-unknown and unscored.

## 6. Friend-wearer recording: retain distinct targets

Pure physical-wearer scores remain A **14 / 1 / 2**, B **13 / 1 / 3** on 17 turns.
Their raw labels are not changed by the identity layer.

Applying the account-is-wearer tiebreaker outside that assumption gives a
different, descriptive label set. Against physical-wearer truth it is A 14/3/0,
B 13/3/1: low ECAPA scores reject two uncertain friend-wearer turns as non-account.
Do not claim this is improved physical-wearer attribution.

Under the earlier **conditional two-known-human-voices account mapping**:

| Resolver | Correct | Wrong | Uncertain | Wrong account labels accepted |
|---|---:|---:|---:|---:|
| A | 3 | 14 | 0 | 2 |
| B | 3 | 13 | 1 | 4 |

These are not independently annotated biometric rates. They show the policy's
scope problem: nine confident friend-as-wearer labels remain owner because the
rule forbids overriding them, and most account-user-beside turns stay non-owner.
Stronger identity separation alone cannot fix an account decision that never
consults identity for those locked labels. No automatic borrowed-pendant detection
or identity verification is asserted. This does not negate the same-wearer gain;
it limits the product precondition under which that gain is meaningful.

## 7. Files / reproduction / integrity

Root: `D:\projects\brain2v2\ShipV1\.runtime\reviews\batch_six_20261027\evaluation_v4_ecapa_20261027\`

- [All measured results and protected hashes](.runtime/reviews/batch_six_20261027/evaluation_v4_ecapa_20261027/summary.json)
- [All per-turn V3/V4/resolver comparisons](.runtime/reviews/batch_six_20261027/evaluation_v4_ecapa_20261027/ALL_COMPARISONS.csv)
- [All backend/channel cluster scores](.runtime/reviews/batch_six_20261027/evaluation_v4_ecapa_20261027/CLUSTER_SIMILARITIES.csv)
- Per recording: COMPARISON.md, A/B.resolved.json, spatial/ review exports and
  all_cluster_diagnostics.json (explicitly offline research, not locked inference).
- Friend output: review_v4_ecapa_20261027/ and evaluation_005.json under the
  original REC_0008 review folder; evaluations 002/003/004 stay untouched.

```powershell
..\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
..\.venv\Scripts\python.exe -B replay_join_v4_ecapa.py
```

**96/96 tests pass** at implementation verification, including strict loading,
cached embedding agreement, waveform scale tolerance, pause refinement and locked
decision/overlap/dual-channel rules. **523 protected files unchanged**, paid
responses **10 -> 10**. No default-pipeline or MCP change. Model/registration
hashes and inherited source-mask provenance are retained in the new artifacts.

The reused scorer's wearer_total/false_wearer fields are target-relative under
account metric keys. Do not aggregate identity and physical-wearer scopes into
one headline. Independent speaker/session/environment data and named identity
labels are still needed; no liveness/market superiority/production license claim.
