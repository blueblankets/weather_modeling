# Event-driven frozen C1+B shadow producer v1

Status: **DOWNSTREAM EVENT INTERFACE IMPLEMENTED — UPSTREAM FEATURE BUILDER NOT INTEGRATED**

## Purpose

The adopted C1 and C1+B coefficients, transforms, and model-space schema remain
frozen. The existing scorer consumes complete model-space rows in batches; it
does not turn newly accepted weather records into decision-time inputs. This
branch adds an immutable, source-receipt-gated event envelope and runner so an
upstream causal feature builder can request both distributions for each new
station-date update. It validates and scores the complete model-space event; it
does not construct the 29 weather features from raw observations or forecasts.

This is an inference and provenance component. It does not fit a model, change
features or coefficients, read labels or market data, or score forecast skill
or trading value. A separate source builder must produce the 29 model features
using the same frozen definitions. Its exact artifact, byte count, hash, and
code hash are carried with each event. No committed, accepted event-time feature
builder is integrated with this runner yet. A separate active repo-local
worktree contained untracked source collector/feed artifacts during this cycle;
this branch did not read, copy, or edit them and requires a clean owner handoff
before using them.

## Event contract

Each inbox file is one immutable event. Its key is `(station,
event_local_date, decision_time_utc)`. The event ID is the SHA-256 of canonical
event JSON with `event_id` omitted. Input values must exactly match the frozen
schema's required operators and ordered features. Optional numeric features may
be `null`; the frozen scorer performs its already-declared median fill.

The event date is fixed LST, not the DST-changing civil date. The producer
recomputes the fixed-LST date from the decision timestamp and versioned station
offsets. Every source artifact is project-relative and verified against its
declared byte count and SHA-256. All local receipt times, known availability
times, observation times, and forecast cycle times must be no later than the
decision timestamp. No event may include a market, quote, price, payout, or
outcome field.

## Processing

The runner serializes writes with a process lock, validates the frozen model,
schema, source hashes, and event key, then creates a deterministic single-row
CSV accepted by the existing pure scorer. The scorer emits identical-key C1
and C1+B distributions and appends its existing model ledger. A second
hash-chained event ledger binds the accepted event, source receipts, canonical
model input, scorer batch, and output distribution. Replaying the same event
is idempotent; a different payload for an already-used decision key is a hard
error. Replay verifies the event JSON, source files, canonical input, batch,
prediction bytes, and both ledgers. The watch mode processes complete JSON
files atomically moved into the inbox; it does not run on partial writes.

## Frozen artifact byte identity

The freeze manifest binds the model and input-schema bytes at SHA-256
`d9087bdb1c26267c9b62dde48e78cf3f8eeb28f1501165e27f27079de3cab64c` and
`7a244bfbe7a16ce54916ca8f20479b19e255c21c3241b573bd4ab564052accfb`.
Windows checkout normalization made the tracked LF copies fail those raw-byte
hashes. The branch preserves the exact manifest-bound files under
`frozen_assets/` with Git text conversion disabled for those two copies; the
canonical model files were not changed. The runner verifies these copies against
the existing freeze manifest before scoring.

The focused smoke test uses one synthetic fixture row and redirects both model
and event ledgers to a temporary directory. It checks complete C1 and C1+B
probability distributions, late-receipt rejection, exact replay idempotence,
and conflicting-key rejection. It does not produce a real shadow observation
or evaluate forecast skill.

## Gates and limits

An event runner cannot recover input updates missed before it starts. An
upstream feature builder must write only after its cited source artifacts are
accepted and available. The producer will not fabricate source receipts or
backfill missed prospective decisions. The original C1+B v1 75-date window is
already too short to qualify for its predeclared confirmation gate; any new
confirmatory window requires a separate protocol frozen before its outcomes
are opened. Settlement-source/version and same-key executable-quote gates
remain owned by the prospective confirmation work. Until the upstream builder
is available through a clean handoff, this branch is a downstream interface
checkpoint, not an end-to-end live producer. No forecast-skill or market-edge
claim, or live order, is permitted in this task.
