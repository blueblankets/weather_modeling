# Event-driven frozen C1+B shadow producer v1

Status: **DOWNSTREAM INTERFACE CHECKPOINT — NOT AN END-TO-END SOURCE PRODUCER**

## Objective and scope

Board task **#21** (`event_driven_c1b_shadow_producer_v1`) builds a replayable
event interface around the already-frozen C1 and C1+B distributions. The runner
accepts a complete model-space snapshot, verifies its event key, source artifact
hashes and receipt times, writes one deterministic scorer row, and binds the
result in an append-only event ledger.

The runner does **not** build the 29 weather features from raw source updates.
No committed, accepted event-time builder is connected to this branch. A
separate repo-local worktree contained untracked source collection/feed code
during this cycle. It was left untouched; a clean handoff is needed before that
work can become a dependency. Until then, this is a downstream consumer
checkpoint, not the full task acceptance.

## Frozen model and source identities

The event schema exactly follows the frozen C1 baseline's 25 ordered features
and C1+B's 29 ordered features. The frozen model is
`full_history_c1_b_shadow_v1`, with training cutoff 2026-06-29 and prospective
boundary 2026-09-21. The manifest-bound artifacts are:

| Artifact | SHA-256 | Role |
|---|---|---|
| Frozen model | `d9087bdb1c26267c9b62dde48e78cf3f8eeb28f1501165e27f27079de3cab64c` | Frozen C1 and C1+B coefficients and transforms |
| Model input schema | `7a244bfbe7a16ce54916ca8f20479b19e255c21c3241b573bd4ab564052accfb` | Ordered 29-feature model-space contract |
| Frozen scorer | `b4d12b612624a83cd60e5c5291d0ec8446b6cdf37ecb74b1b911effabf062140` | Existing pure no-fit probability scorer |
| Freeze manifest | `11c6322c8771b0319436d17e6fb457103d7d1a1ffa210084f22a6ae13959a131` | Byte identities and freeze verdict |

The model and schema hash checks exposed a Windows line-ending issue: the
manifest binds exact CRLF bytes, while the ordinary tracked JSON checkout is LF.
This branch contains exact manifest-bound copies under `frozen_assets/` with Git
text conversion disabled for those copies. The canonical model files were not
changed, and the runner verifies both copies against the existing manifest
before inference.

## Validation and coverage

Focused command: `python -m pytest tests/test_produce_event_driven_c1_b_shadow_v1.py -q`

Result: **2 passed**. The tests use one synthetic fixture event, redirect the
scorer and producer ledgers into a temporary directory, and check:

- exact frozen model-space field order;
- rejection when an observation is received after the decision;
- complete, bounded and monotone 71-threshold distributions from both arms;
- idempotent replay and rejection of a conflicting payload for the same
  station/date/decision key.

No real source update was processed. Temporary scorer batches and ledgers were
removed after the test. There are zero live event rows, no forecast-skill score,
and no market comparison in this task. The smoke is plumbing evidence only.

## Kalshi relevance and gates

The interface can produce the already-frozen C1 and C1+B probability surfaces
after an upstream builder supplies a causally available vector. It adds no new
weather information and does not address the authoritative historical
informational RPS gap: C1 `0.08820` versus Kalshi midpoint `0.05654` (difference
`0.03166`, on the benchmark's exposed 840 station-dates). It establishes no
executable edge.

The original C1+B v1 prospective window cannot now reach its frozen 75-complete-
date gate. Do not backfill it. A new protocol must be frozen before outcomes are
opened, and it must include per-event settlement-source/version binding and
same-decision executable quotes. No labels, market data, paid services, or live
orders were used here.

## Verdict and next action

**Partial interface pass; full task remains blocked on a cleanly handed-off
causal feature builder.** Event timing and artifact identities are validated
only as supplied by the event envelope; this branch does not independently
reconstruct the features from source bytes. Once the source builder is
committed/handed off, connect it to this schema, run one production-shaped smoke
on a genuinely received update, and coordinate with board task #11 before
starting any fresh prospective confirmation window.

Branch: `codex/event-driven-c1b-shadow-producer-v1`, based on
`392209f8e69b4a2e01093180af1d79dc76b13c3c`. No model promotion or canonical
integration is claimed.
