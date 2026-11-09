# ShipV1 stage contracts — version 1

Every stage artifact has `schema_version`, `stage`, content-addressed `id`,
`inputs` (upstream IDs/settings/code hash) and `data`. Existing artifacts are
immutable. Paths returned by a CLI are inputs to the next CLI. All JSON is UTF-8.

| CLI stage | inputs | output data |
|---|---|---|
| `import WAV` | 48 kHz stereo PCM16, optional sibling telemetry CSV | recording_id/content hash, read-only source path, sample count, unknown wall time, capture health |
| `vad IMPORT` | import artifact | recall-first spans with original start_ms/end_ms/tier, Silero probabilities |
| `sessions VAD` | source-time speech spans | isolated sessions, context_group/part_index, exact source/merged maps |
| `detect IMPORT BUNDLE A-or-B` | original stereo + frozen bundle | ONE candidate's frame scores, threshold, lookahead, training/holdout provenance, unscored tail |
| `transcribe IMPORT SESSIONS` | independent session audio and maps | shared normalized transcript artifacts, original words, speaker clusters, audibility and piecewise source spans |
| `join IMPORT TRANSCRIPT DETECTOR [--speech VAD]` | transcript + selected candidate + optional source-time VAD probabilities | independent attribution; V2 speech-weighted share with raw share preserved when VAD supplied, legacy V1 otherwise |
| `join-v3 IMPORT TRANSCRIPT DETECTOR VAD` | cached source-matched artifacts | separate experimental spatial V3; V1/V2 implementation unchanged |
| `voiceprint IMPORT TRANSCRIPT VAD GALLERY` | source audio, cached session transcript/VAD, registered centroid | front/top turn and session-cluster similarity evidence; no identity verdict from clusters alone |
| `fuse-voiceprint JOIN_V3 VOICEPRINT` | one candidate's spatial V3 + shared voice evidence | additive account-identity hypothesis; original wearer labels preserved, voice changes review flagged |
| `ecapa-enroll` | fixed four read-only enrollment sources and local checkpoint | new 192-dim registration + versioned parity/provenance metadata; no model training |
| `ecapa-evidence IMPORT TRANSCRIPT VAD GALLERY` | source/VAD, local ECAPA registration | separate all-cluster diagnostic; not a locked-spatial identity veto |
| `ecapa-resolve JOINED ECAPA_EVIDENCE` | V4 pause-refined spatial evidence and requested cluster scores | uncertain/short-other resolution only; original wearer labels and all prior flags preserved |
| `diff JOIN_A JOIN_B` | two joined outputs over the same transcript | disagreements for manual review; never alters either pipeline |
| `index IMPORT SESSIONS JOIN...` | final stage artifacts | rebuildable SQLite/FTS projection; human corrections overlaid, never overwritten |
| `mcp` | local SQLite projection | read-only tools with candidate tags and exact source citations |

Candidate switch is an orchestration choice, not a threshold/model tuning flag.
Tuning lives in `.env`, documented in `.env.example`. To add a provider/detector,
implement the same stage contract and update explicit orchestration registration.
No downstream stage should import the implementation of an upstream model.

## Important semantics

- IDs are content-based, not SD filenames, Gemini labels or mutable wall times.
- `speaker_raw` is only a session-local cluster. It is NOT a stable person ID.
- `owner_label`: owner/other/uncertain/noise, or human-confirmed overlap.
  Argon owner presence cannot independently establish simultaneous overlap.
- `owner_share`: duration-weighted detector-positive fraction, NOT probability.
- `status`: accepted/needs_review/rejected. Accepted means no current triage
  flag or a human approval; it is not an accuracy guarantee.
- Source citations are a LIST of spans; a bounding interval may contain removed
  pauses and must never replace the piecewise map for ownership or evidence.
- A and B are different derivations of the SAME captured words. Two matching
  hits are not two independent sources.
- Default MCP retrieval excludes unresolved and rejected items. Full sessions
  expose unresolved evidence explicitly so the user can inspect/correct it.
- No extraction taxonomy in V1. The transcript is the evidence store; summary
  remains an unverified transcription artifact, not separately indexed fact.

## Replacement / replay rules

Stage keys include their local implementation hash and upstream IDs/settings.
Changing a stage creates a new revision and invalidates dependent stage keys.
Paid call keys are separate and include actual request content: an attribution
change must not trigger retranscription. Identical content reuses paid responses.
Imported source files must remain available and unchanged for replay.

Correction records are append-only overlays keyed by segment ID and candidate
or all candidates. Re-indexing the same transcription keeps corrections.
Different segmentation yields different segment IDs: cross-revision migration
needs explicit human reconciliation, not nearest-time guesses.

The orchestration manifest records all artifact paths and the selected candidates.
It contains no automatic winner. Manual session comparisons are separate records.

## V2 join additions (2026-10-27)

Normal orchestration passes its cached `speech.vad` path. V2 validates matching
recording ID, 32 ms probability windows and source duration, and writes a separate
`attribution.join_v2` artifact namespace including VAD ID/hash and configured rules.
No peer candidate is read. Coverage still means actual detector coverage, not
speech-weight support. `raw_owner_share` preserves the unweighted fraction;
`owner_share` becomes an uncalibrated VAD-weighted/tapered fraction.

Low-VAD `noise` classifications keep original transcript/audio and carry a review
flag; overlapping timestamps force uncertain, never a guessed physical identity.
Additional diagnostics include maximum VAD, voiced disagreement, approximate
voiced frame duration, exact cropped voiced duration and zero-weight fallback.
No-VAD calls preserve legacy V1 semantics. `replay_join_v2.py` reuses cached stages
and writes new review folders without transcribing, fitting or indexing results.

## Experimental V3 and voice identity (2026-10-27)

V3 adapter uses its own module/stage namespace (`attribution_v3.join`) so the
unchanged V2 code/hash and old replay stay reproducible. This research profile is
explicitly selected; default orchestration remains V2. Voice evidence is cached
by source/transcript/VAD, gallery/checkpoint hashes, package version and settings.
Pooling is session-local; duration eligibility is not identity verification.

`owner_label`/`spatial_wearer_label` stay physical-wearer predictions. Registered
voice evidence and `fused_owner_label` are separate experimental account targets.
They cannot share truth indiscriminately when somebody else wears the pendant.
Front is primary, top diagnostic; no optimistic max-channel selection. The
proposed spatial prior assumes wearer=account, and its borrowed-pendant failure
must remain visible. No registered-identity verification or automatic production
acceptance is implied by a high cosine. `account_identity_verified` is false.

The offline replay writes `evaluation_v3_voiceprint_20261027/`, friend
`review_v3_voiceprint_20261027/` and `evaluation_004.json`; it does not index into
MCP. Full schemas/results and conditional-identity caveat are documented in
JOIN_V3_VOICEPRINT_REPORT.md. Original human CSVs and V1/V2 evaluations remain RO.

## Experimental V4 ECAPA additions (2026-10-27)

New modules are ecapa.py (strict local neural loader/frontend),
ecapa_enrollment.py (versioned registration), attribution_v4.py (pause-flag adapter),
ecapa_voiceprint.py (normalized evidence with explicit scope) and
ecapa_resolution.py (eligible decisions only). Old V3/Resemblyzer code is unchanged.

Operational evidence lists selected speaker clusters; diagnostic-all-clusters is
a separate research scope. Locked spatial labels are unchanged and do not consume
voice scores. The resolver assumes wearer=account; a borrowed pendant violates
that precondition. Its result is NOT proof of account identity. Top is primary
with a Front cross-check; unknown duration/score or timestamp overlap blocks
positive resolution. Existing review flags remain and changed labels add review.

The V4 replay never indexes results. New model/reference metadata and test/report
paths are in ECAPA_VOICEPRINT_REPORT.md; original masks/gallery/evaluations and
human annotations are preserved. Gain normalization is not speech gating.
