# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-09-11**
Integrated baseline: documentation authority and fixed-LST settlement-window repair

This file answers what is true now. Branch results are labeled separately from
work integrated into `main`.

## Parallel experimentation infrastructure (branch, not integrated)

As of 2026-10-28, `codex/multi-agent-experiment-safety-v1` adds a lightweight
local SQLite task board, machine-readable experiment preregistration, protected
input/candidate checks, and a **mock-only** sealed-evaluator contract with
version rotation. The project-science snapshot below remains dated 2026-09-11;
this infrastructure changes no model, label, benchmark, historical claim, or
live trading permission. See `WORKFLOW.md` for the startup and audit gates.
The board is coordination rather than evidence, and a real sealed holdout is
**not provisioned**. A separately authorized, credential-isolated GCS/CI
evaluator is the outstanding integration dependency; no paid deployment was
initiated.

## Objective

Build a point-in-time, settlement-aligned intraday probability distribution for
Kalshi daily-high temperature contracts. Freeze weather predictions before
comparing them with executable Kalshi prices. Production promotion ultimately
requires prospective execution evidence.

No production-approved weather model or verified executable trading edge exists
yet.

## Current system

| Layer | Current state |
|---|---|
| Raw/native forecasts | GFS, GEFS, HRRR, HRRR supplemental, RAP, and NBM evidence exist at differing coverage levels. Gaps remain explicit. |
| Canonical forecast adapter | V6 completed and independently verified 96 months from 2018-07 through 2026-06. Reuse it; do not regenerate it for ordinary feature work. |
| Local cloud mirror | 201,745 canonical non-script objects; 13,686,309,628 bytes (12.75 GiB). |
| Observations and labels | Settlement-day membership is fixed Local Standard Time. ACIS remains a proxy; exact measurement-operator and revision semantics remain unresolved. |
| Intraday panel | Corrected eight-station V5 panels use fixed-LST valid-time membership and retain 57 civil-local decisions per day from 05:00 through 19:00. |
| Operational cadence | Intended live inference is event-driven after an accepted observation, newly available forecast run, or other material input update. This is not implemented as the canonical training/evaluation surface yet. |
| Weather comparator | V5 operator-residual plus conditional-width work is the current retrospective comparator, not a production model. |
| Market evaluation | Corrected C1 informational benchmark is authoritative at RPS 0.08820 versus Kalshi 0.05654 on 840 station-dates; historical midpoint evidence cannot establish prospective fills. |

## Current scientific conclusions

### Integrated or independently established

- Full-history V6 adapter output is complete and reusable.
- V5 is a mixed-intraday model; it is not a 05:00-only model.
- Exact 05:00 local has been used as a bounded experimental slice and must not
  be generalized to the complete intraday system.
- Legacy Open-Meteo rolling-ridge inputs used post-decision full-day information
  and are a hard drop as a causal benchmark. The exact audit is on an isolated
  branch and requires integration into the new documentation index.
- Deterministic NBM produced useful pooled MAE signal but failed its frozen
  adoption gate because only KDEN improved materially and separate source-
  certificate gates failed. KDEN remains an exploratory station-specific lead,
  not an adopted feature.
- The audited settlement-window repair replaces DST-changing civil-day
  membership with fixed 24-hour Local Standard Time membership while preserving
  civil-local decision clocks, selected cycles, availability gates, and labels.
  It changed 21,749 of 137,712 decision states across 954 station-dates. The
  corrected V5 location and width gates pass, but score changes are small and do
  not establish a new predictive gain.
- The corrected current-run Residual V1 result narrowly passes its old mechanical
  gate only on exposed retrospective dates. It is not promoted and still needs
  fresh confirmation. Full Innovation V2 remains blocked by 32 missing source
  records for one ledger row; corrected NBM remains a source-coverage NO-GO.
- The canonical Kalshi bracket mapping now follows `S(k)=P(T>=k)` exactly. The
  authoritative corrected C1 informational RPS is `0.08820`; Kalshi is
  `0.05654`, leaving a `0.03166` gap. The audit identifies mixed center and
  distribution failure and does not establish execution evidence.

### Audited branch results pending integration

- `codex/settlement-running-lower-bound-audit-v1` at `f6de1e2`:
  the raw V5 running maximum is not settlement-consistent. No tested nontrivial
  candidate is mathematically safe as a hard probability floor. Physically
  reconstructed maxima may be soft features only.
- `codex/residual-innovation-fresh-confirmation-v2` at `8b192fb`:
  exact-05 HRRR residual innovation improved pooled CRPS by only 0.108%, with a
  confidence interval crossing zero. Do not promote the universal exact-05
  feature. KSEA is exploratory; KLAX degraded. GFS residual arms were worse in
  this formulation.

These conclusions are valid only for their frozen scopes. Neither branch is
merged into `main` as of this status date.

## Active work

### New isolated modeling evidence (2026-11-04, not integrated)

- Task #40, `codex/time-gated-residual-interactions-v1` at `3511a6f`:
  four time-gated residual-center interactions on frozen B were rejected
  (CRPS delta −0.003160 F, 95% date-bootstrap CI crossing zero).
- Task #42, `codex/researcher5-nonlinear-c1b-v1`:
  a separately owned nonlinear center experiment reports a frozen B OOF
  development gain; independent upstream-source and untouched confirmation
  still required. No main/production model change.
- Task #45, `codex/researcher4-online-width-v1`:
  frozen B-center, chronological out-of-fold, hierarchical uncertainty-width
  experiment advanced **for fresh confirmation only** on 42,657 matching
  decisions, with CRPS delta −0.013605 F and station/date 95% CI
  [−0.016771, −0.010486]. Eight station point means improve, but midday
  decisions worsen, one KDEN fold worsens and 90% interval coverage remains
  inadequate. An opt-in shadow-only adapter is available, with default live
  behavior unchanged. Neither exact settlement skill nor trading edge is shown.
- Task #47, `codex/researcher4-width-prospective-v1`:
  separate downstream integration of the **unmodified** #45 shadow width and
  immutable C1+B forecast for future #21 accepted events. Producer ledger,
  frozen model input and C1/B predictions are hash-verified and independently
  reconstructed; delayed exact or ACIS proxy labels remain source segregated.
  The 75-complete-eight-station-date successor confirmation scorer and
  opt-in watcher/monitor are implemented and synthetic-tested. **No genuine
  accepted #21 event and no source-certified #11 outcome exists locally**;
  readiness audit verifies zero captured future model predictions and zero
  fresh CRPS confirmation. Model defaults stay unchanged.
  Subsequent operational bridge work adds an integrated foreground
  `run_researcher4_width_service_v1.py` once/watch runner, real committed
  #21 producer/scorer cross-component temporary-fixture tests, durable
  shared-root journal/source-version binding, crash-released single-writer
  lock, restart late-capture diagnostics, delayed #11 certificate scanning,
  per-cycle validated ledger index, daily/label score snapshots and immutable
  final cohort selection. Existing #21 source-ready certificate and #11
  event-specific exact outcome proof still do not exist.

The active critical path remains the accepted raw-source 29-field event
producer (#21), followed by prospective paired forecast/outcome/quote
confirmation (#11). Past weather scores are exposed proxy-label evidence.

| Work | Branch/worktree state | Status |
|---|---|---|
| Additional forecast collector | `codex/additional-forecast-collector-v1` at `1c45151` | **ACTIVE** — source inventory, resumable framework, and LAV adapter/plan committed; required live/interruption/endurance evidence not yet reported |
| Settlement-aware discrete probability head | branch from corrected benchmark integration | **NEXT CONTROLLED EXPERIMENT** — preserve C1 center and row eligibility; isolate adaptive distribution value before changing location |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/feature-priority-audit-v1` | `a438e80` | worker report complete; retain as hypothesis prioritization, not performance evidence |
| `codex/luna-max-weather-research-audit-v1` | `c25f5ec` | research/audit branch; integrate only audited conclusions |
| `codex/wethr-causal-source-audit-v1` | `a59773e` | source feasibility context; paid Wethr access is not the current collection plan |

## Important limitations

- Fixed-LST membership repairs the climate-day boundary but does not resolve the
  one-minute Page-2 versus five-minute ASOS climate-extremum operator.
- The raw one-minute Page-2 maximum and final CLI/settlement maximum use
  different operators and revision semantics.
- ACIS remains a useful weather proxy but is not universally identical to the
  exact contract settlement source/version.
- Existing intraday panels sample every 15 minutes. They do not yet materialize
  a decision at every accepted observation update.
- Most recent feature and source experiments use already exposed dates. New
  promotion decisions require an exposure ledger and untouched confirmation.

## Next dependency

Recover the 32 source records needed for the complete Innovation V2 ledger,
repair corrected-window NBM source coverage, obtain fresh Residual V1
confirmation, and finish the additional-forecast collector acceptance tests.
The ASOS five-minute operator limitation remains a separate settlement gate. See
`NEXT_ACTIONS.md`.
