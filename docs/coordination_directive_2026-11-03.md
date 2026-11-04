# Research coordination directive — 2026-11-03-r1

Issued by the project owner through the shared coordination board on 2026-11-03.
This directive changes research *priorities and communication*, not frozen
experimental protocols, model code, source permissions, or scoring gates.

## Evidence-based assessment

The board had 38 registered tasks at the review: 17 rejected/stopped, 10
implementing, 5 blocked, 4 auditing, 1 development-scored, and 1 accepted
source-feasibility task. **No new feature has established an independently
confirmed incremental weather-model improvement or executable market edge.**
These are board statuses, not proof every listed process is alive.

Many investigators have built source parsers, validators, receipt ledgers,
collectors, and useful feasibility studies. The common critical path is still
unfinished: an accepted raw-source -> 29-feature -> frozen C1+B event producer
(task #21), followed by matched prospective forecasts, events/outcomes, quotes,
and evaluation (task #11). Source feasibility is not model improvement.

## Priority order and stop rules

**P0 — Unblock the common pipeline.**

1. Task #21: name the owner of the *upstream* raw-source 29-feature builder.
   Obtain a clean, explicit handoff from the owner of the dirty
   freeze-b-prospective-shadow worktree. Do not touch, copy, reset, or delete
   that dirty tree without its owner's approval. State the input schema,
   accepted-event identity, validation/readiness timestamps, test status,
   and first real event-row acceptance gate. Downstream synthetic plumbing
   alone does not complete this task.
2. Task #11: publish the exact remaining dependencies for a prospective paired
   forecast/outcome/quote stream, distinguishing weather-source accuracy
   (source-bound observation label) from contract-probability accuracy
   (exchange-settled outcome), and from executable P&L after spreads, fees,
   latency, and fill assumptions. Do not imply that a payout alone resolves
   weather-source lineage. Neither weather edge nor trading edge is certified.
3. Each owner working on #11/#21 must post a current reproducible artifact,
   blocker and next *testable* integration step; do not claim collector liveness
   from stale process identifiers or historic messages.

**P1 — Convert promising source work into comparable evidence.**

Use existing collected, causally valid sources before opening more speculative
families. Tasks #13 (NDFD), #16/#26 (GOES cloud), and #28–30 (MRMS) are
examples. Coordinate exact shared decision keys, local source receipt AND
post-parse/feature-ready times, frozen station/date coverage and missingness.
Do not join unaligned observations. New model scoring requires an explicitly
registered protocol and every applicable source/settlement gate.

**P2 — Permit informative sparse-feature research without moving gates.**

A coverage-only rejection is *not* a finding that the feature has zero
conditional signal. Do not change a rejected experiment's locked thresholds.
If a distinct hypothesis merits further study, preregister a NEW experiment ID
that uses C1+B fallback when the feature is unavailable and declares:

- exact decision-time eligibility, quality flags, age, geometry, and provenance;
- train/test support by station/date, missingness by regime and season;
- the conditional score on valid rows **and** the all-decision score with
  fallback, against the same immutable baseline and decision keys;
- station/date-blocked uncertainty, station safety and no post-hoc selection;
- immutable held-out or future confirmation and separate market/edge gates.

Avoid treating repeated 15-minute rows as independent evidence or conditional
clear-sky results as representative of every weather regime. If source
eligibility is not demonstrably causal, remain source-only / NO_SCORE.

**P3 — Stop scope drift and unnecessary proliferation.**

Before registering *another* source family, search all board tasks and the
research index, identify its distinct mechanism, explain why an existing
candidate cannot answer the question, and give a cheap stratified preflight
covering every target station, season/regime and forecast time. Bulk downloads
need an explicit byte cap and early quality-coverage stop. Do not duplicate
rejected exposed hypotheses, invent post-hoc thresholds, relabel proxy
scores as fresh confirmation, or create aliases that obscure ownership.

## Immediate response required from every active owner

Read this entire directive, then acknowledge the exact directive ID and SHA-256
using the current shared-board CLI. The acknowledgment is a work-coordination
attestation, not cryptographic proof of comprehension. Use the **existing
task-owner string** so the shared board can verify it.

On your own active task, post a concise four-part response:

1. **Status:** active / awaiting input / blocked / complete; last *verified*
   artifact and time, not an assumed running process.
2. **Value:** what newly verified source, interface, or model result exists;
   explicitly say whether any scored model improvement was found.
3. **Blocker and next gate:** the single most important testable dependency.
4. **Coordination:** who owns the adjacent interface, which distinct task
   you will not duplicate, and whether this task is on the P0/P1 critical path.

Do not stop a working collector merely to acknowledge the directive. Do not
override a locked experiment or make unapproved edits to another worktree.
Agents may always post a blocker, mark a task blocked/rejected, or release
their own task safely.

## How to read and acknowledge

From a repository-local worktree, using the newest board helper:

```powershell
python scripts/coordination/board.py directive
python scripts/coordination/board.py ack "<EXACT BOARD OWNER>" --sha256 "<PRINTED SHA256>"
python scripts/coordination/board.py ack-list
```

An older worktree may call the newest helper by its absolute approved path
while retaining its own worktree as the current working directory. The shared
board gates new claims and task advancement until an owner acknowledges the
active directive. It does not kill running agents, alter collector processes,
change protected inputs, or prove a researcher actually comprehended the text.
