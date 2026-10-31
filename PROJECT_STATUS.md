# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-10-31**
Integrated baseline: documentation authority and fixed-LST settlement-window repair

This file answers what is true now. Branch results are labeled separately from
work integrated into `main`.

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
  fresh confirmation. Innovation V2 source recovery and the complete 393-row
  replay are now complete on an audited exposed branch; H is inconclusive and
  G/HG are rejected, so there is no promotion or fresh confirmation. Corrected
  NBM remains a source-coverage NO-GO.
- The canonical Kalshi bracket mapping now follows `S(k)=P(T>=k)` exactly. The
  authoritative corrected C1 informational RPS is `0.08820`; Kalshi is
  `0.05654`, leaving a `0.03166` gap. The audit identifies mixed center and
  distribution failure and does not establish execution evidence.
- Two adaptive discrete-distribution candidates on the corrected C1 population
  reduced pooled bracket RPS but failed the predeclared KMSY safety gate; the
  soft-prior successor also exceeded the tail-regression limit. Independent
  audits reproduced both results. A proposed local-time/GEFS-bin refit was
  stopped before fitting as a duplicate. These exposed dates do not support
  another adaptive-head retuning cycle.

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
- `codex/fixed-lst-innovation-v2-recovery` at `1a01013`:
  recovered the 32 missing first-party source records and independently audited
  the complete 393-row exact-05 replay. Primary H is inconclusive
  (`-0.000477` CRPS; 95% CI `[-0.001516, +0.000569]`); G and HG are rejected.
  This exposed branch result is not a promotion or fresh confirmation.
- `codex/settlement-aware-discrete-head-v1` at `333b7c2`: the 49-field,
  center-preserving adaptive settlement head improved pooled bracket RPS by
  5.99%, but KMSY worsened by `+0.01459` (95% CI `[+0.00992,+0.01895]`) and
  tail RPS worsened by `+0.01195`; the independent audit passed and the frozen
  station/tail gates rejected the candidate.
- `codex/settlement-distribution-representation-v2` at `775863a`: the
  soft-prior successor improved pooled bracket RPS by 10.97%, but KMSY worsened
  by `+0.00690` (95% CI `[+0.00302,+0.01086]`) and tail RPS rose by `+0.00475`,
  beyond the frozen `+0.001` limit. Its independent audit passed; the candidate
  was rejected without retuning.
- `codex/conditional-discrete-residual-shape-v1` at `2b609b7`: a proposed
  two-regime residual-PMF refit was rejected before fitting as a duplicate of
  the two scored adaptive heads. No candidate was scored on this branch.
- `codex/nws-upperair-profile-source-v1` (task #25; source-only): the bounded
  metadata receipt capture completed with an aggregate integrity `PASS` across
  168 unique accepted snapshots and 74 poll receipts, including five retryable
  failures and no missing snapshots or terminal failures. No profile values
  were persisted. KFFC/KLIX 12Z headers were first locally captured around
  14:21Z after multi-hour polling gaps, so this does not establish first-public
  availability or accepted C1+B inputs. There is no immediate feature score;
  any follow-up requires a values-preserving receipt capture and the task #21
  accepted-event handoff. The completion marker and earlier interrupted session
  records remain a documented audit limitation.

These conclusions are limited to their frozen exposed populations. The branch
results are not merged into `main`; they do not establish prospective execution
value or exact settlement-source skill.

## Active work

| Work | Branch/worktree state | Status |
|---|---|---|
| Additional forecast collector | `codex/additional-forecast-collector-v1` at `1c45151` | **ACTIVE** — source inventory, resumable framework, and LAV adapter/plan committed; required live/interruption/endurance evidence not yet reported |
| Event-driven C1+B producer | `codex/event-driven-c1b-shadow-producer-v1` at `3a6c755` | **BLOCKED** — downstream validator/scorer is committed, but no clean handoff of the upstream raw-source 29-feature builder is available; no real model-input events have been emitted |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/fixed-lst-innovation-v2-recovery` | `1a01013` | independently audited; integrate complete source recovery and no-promotion result |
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

Repair corrected-window NBM source coverage, obtain fresh Residual V1
confirmation, and finish the additional-forecast collector acceptance tests.
Do not fit another adaptive discrete head on the same exposed corrected-C1
population. Any successor needs genuinely new causal information or untouched
confirmation, while retaining the station and one-sided-tail safeguards. The
completed NWS source screen does not advance to a scored feature test: the
capture retained metadata only, and task #21 still needs a clean source-builder
handoff to validate accepted event inputs. The ASOS five-minute operator
limitation remains a separate settlement gate. See `NEXT_ACTIONS.md`.
