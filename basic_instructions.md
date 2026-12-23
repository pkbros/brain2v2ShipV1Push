# Basic Instructions — New Project Bootstrap

> Copy this file into the new project repo as `basic_instructions.md`.
> It captures the engineering workflow that kept Brain2 v1 organized and fast.
> Adapt names, paths, and thresholds; keep the principles.

---

## 1. Project Memory (never lose context)

Maintain three living documents at repo root. Every agent and every session reads them first.

| File | Purpose | Update rule |
|---|---|---|
| `TRACKER.md` | Single source of truth: what is done, what is in progress, what is next. Dated task log + decisions log (append-only). | Updated whenever the plan changes or a milestone lands. |
| `MANUAL.md` | User manual: setup, command reference, walkthroughs, troubleshooting. | Updated after every milestone that changes behavior. |
| `<spec>.md` | Product + engineering plan: vision, architecture, phases, out-of-scope. | Rewritten only on deliberate pivots (fresh copy, never silent edits). |

Rules:

- **TRACKER.md is the session handoff.** A new session starts by reading it (plus recent output files) and ends by updating it. If a status lives only in chat, it does not exist.
- **Decisions log is append-only.** Each entry: date, decision, rationale. Never rewrite history — supersede it with a new dated entry.
- **Manual and code must agree.** If a command changes, the manual changes in the same session.

---

## 2. Build Order (separate systems, chain later)

1. Build each stage as a **standalone system** with its own CLI entry, inputs, and outputs. Debug each in isolation.
2. Only after every stage is solid, add **one orchestrator** that chains them. Never auto-chain early — it hides which stage broke.
3. Pipeline stages communicate through **staged files** (versioned JSON on disk), never through hidden in-memory state. Files are inspectable, replayable, and diffable.

---

## 3. Data Discipline

- **Staged files are additive and immutable.** New stages may read old files and write new ones; they never modify or delete upstream artifacts. Debugging always has the original evidence.
- **Every stored record carries provenance.** Source file/segment/conversation IDs travel with the data from extraction to query. Any output must be able to answer "where did you hear that?"
- **Ingestion is idempotent.** Re-running any step on the same input stores zero new rows and changes zero old ones. Test this explicitly.
- **LLM does meaning, code does determinism.** Anything depending on semantics (triage, ownership, dedup judgment) goes to the model; anything that must be exactly right (status transitions, filtering, thresholds, audit trails) is plain code. Never write regexes for things that need understanding; never let the model do arithmetic or state changes unsupervised.
- **Small tables feed the model whole; big tables retrieve.** If the working set fits in context (e.g. open tasks), feed it fully with projected columns only (never `SELECT *`). Add retrieval (FTS first, vectors only with measured need) when data proves the full feed doesn't fit.

---

## 4. Configuration (one switchboard)

- **All tuning lives in `.env`, documented by `.env.example`.** Every key lists its options in comments. The committed `.env.example` is the full control panel; `.env` itself is never committed.
- **CLI takes paths and actions only.** No `--model`, `--threshold`, `--backend` flags. One source of truth for tuning = no flag-vs-env drift.
- **Config is read at call time**, not import time, so load-order never matters.
- **Design for the fallback path.** Every external service (cloud API, heavy model) gets a deterministic local fallback or a clear fail-fast error. The test suite runs on the fallback path.

---

## 5. Constraints (earn every dependency)

- Default stack: **stdlib > tiny dep > heavy dep**. Every dependency must justify its weight in the manual or tracker.
- **Terminal-first until the pipeline is solid.** No GUI, server, or app until the core works end to end from the command line.
- **Lazy heavy imports.** The CLI must start and show help without torch/GPU libraries installed; heavy modules import inside the functions that need them.
- **Batch expensive work.** Network calls, model inference, and radio use happen in batches during idle conditions — never per-fragment in a hot loop. Measure cost per run (API minutes, tokens) and log it.

---

## 6. Verification (evidence before claims)

- **Verify by execution, not by reading.** New code ships with a runnable check: unit script for logic, live run for integrations. Paste the observed output, not the expected output.
- **Keep verification scripts in `Temp\opencode\`** (outside the repo) unless a check is meant to be permanent — then it becomes a real test file.
- **Reproduce-then-fix for bugs.** Capture the failing input/output first, write the smallest failing check, then change code. Record root cause in TRACKER (one line: symptom → cause → fix → proof).
- **No regression without proof.** After any pipeline change, re-run the milestone checks (old + new) and report counts (e.g. "34/34 green").
- **Know the residual.** When a fix reaches the limit of the stack (model quality, sensor physics), write down what remains, what causes it, and what the next lever would be — instead of polishing further. Diminishing returns are a decision, documented.

---

## 7. Working Agreements (agent + human)

- **Plan mode vs build mode.** Planning writes no files and runs nothing; it ends with a concrete sequence plus explicit questions. Building starts only on the human's signal.
- **Questions before tradeoffs.** When options genuinely branch (architecture, scope, hardware), ask with options + recommendation instead of guessing. Two to three questions max per round.
- **Todo lists for multi-step work.** Any task with 3+ steps gets tracked and marked complete in real time — never batched at the end.
- **Small, reviewable changes.** One concern per edit; helpers stay near their callers; dead code is deleted, not commented out.
- **Honest status.** Report what was measured (scores, counts, observed behavior). Flag doc debt, deferred items, and kill criteria explicitly. A false "all clear" is worse than a missing feature.
- **Kill criteria upfront.** For any experiment (sensor test, model swap, new dependency): define pass/fail numbers *before* running. If it fails, the fallback plan is already written.

---

## 8. Session Startup Checklist

1. Read `TRACKER.md` (status), the spec doc (direction), and list recent output files.
2. State the current phase and the immediate next run in one short paragraph.
3. Do the work in plan→build order; update `TRACKER.md` (+ `MANUAL.md` if behavior changed) before finishing.
4. End with: what changed, what was measured, what is next, what is blocked.
