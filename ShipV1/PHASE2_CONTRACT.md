# Phase 2 — semantic proposals, deterministic trust and provenance

Phase 1 is user-verified. Phase 2 is terminal/MCP first. HTTP, phone simulator and
Android are not implemented here. No model calls occur on ingest/index/retrieval.

## Separate stages

1. `signals.snapshot`: one current attributed session and ONE explicit A/B candidate.
2. `signals.extract`: supplied semantic proposals or cached/explicit paid Vertex
   text extraction. An LLM proposes meaning, never wearer/identity labels. Raw paid
   outputs/usage are saved before parsing; errors are replayable without rebilling.
3. `memory_store.index`: verify exact quotes, session/candidate and original spans;
   gate using CURRENT corrected source turns; upsert deterministic item ids.
4. Read-only MCP: list_open_tasks, search_memories, get_item_provenance. All read
   paths independently re-evaluate current evidence; no extraction/network calls.

## Schema

`memories`: episodic, decision, preference, semantic. `important_now`: dated_task,
someday_task, goal, followup. Both tables have id, candidate, session_id, kind,
content, status, lifecycle, data. The JSON data retains recording_id, evidence
segment ids, exact quote substrings, whole-turn source_spans, source snapshots,
immutable extraction artifact id/path and provider/model provenance. These are
turn-time citations, not invented word-level alignment.

`status` is evidence trust: accepted or needs_review. `lifecycle` is independent:
pending -> done/superseded/dismissed. Only explicit CLI human actions change
lifecycle; transitions are audited in item_event and terminal states cannot be
overwritten. Re-extraction never resets a terminal lifecycle. No execution/reminder
delivery or external side effect is attached to a task.

Ids include candidate/session/kind/subject/content/exact evidence. Identical
extraction/import produces zero duplicates; paraphrased proposals may be distinct
items. There is no claimed semantic deduplication across extractions/sessions.

## Hard gate

EVERY evidence turn must currently exist in the correct session/recording/candidate,
match its cited snapshot, be accepted, have definite owner/other label and not be
noise. Any review/rejected/uncertain/overlap/noise or changed/missing source makes
the item needs_review. Subject owner requires owner evidence; subject other
requires other evidence. Followup requires accepted other-speaker evidence. The
extractor, not keyword matching, determines whether an actual promise is to the
owner. The gate does not prove that semantic interpretation correct.

Corrections invalidate old accepted items immediately on reads/provenance/status
even before another extraction. New approval does NOT silently promote a prior
review item: extract/index again against the corrected evidence. Stored status is
the indexing-time decision; public reads always apply this current gate.

Accepted here means **source evidence passed the attribution gate**, NOT
independently verified real-world fact, calibrated biometric identity or semantic
accuracy. An utterance such as a hypothetical task must not become a real task:
the extraction prompt explicitly excludes tests, hypotheticals, ads, questions and
quoted media as commitments, but no model is guaranteed to interpret all cases.
Supplied JSON is equally a proposal, never bypasses the gate. A/B stay separate.

## Dates

date_text is verbatim evidence. due_date is null unless a literal YYYY-MM-DD is
present in the quoted evidence and is a valid calendar date. No relative-date
arithmetic without wall-clock/timezone/sleep-day semantics. list_open_tasks with
due_before excludes undated items; callers must separately list undated work and
must not claim a complete "this week" schedule from old wall-clock-unknown audio.

## Verification scope

The local paid path uses existing google-genai/auth and configured Vertex account,
with --paid explicitly required on a cache miss. Signal responses live in
.runtime/signal_calls/, separate from the 10 preserved transcription responses.
No automatic spend/retry and no stronger-model install. Local supplied-proposal
verification is NOT proof of paid Vertex semantic extraction quality. Phase 2
needs user live validation before Phase 3 begins.
