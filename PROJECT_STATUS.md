# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-09-11**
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
| Raw/native forecasts | GFS, GEFS, HRRR, HRRR supplemental, RAP, NBM, and LAV evidence exist at differing coverage levels. LAV is complete at 2,304/2,304 archived objects; gaps remain explicit. |
| Canonical forecast adapter | V6 completed and independently verified 96 months from 2018-07 through 2026-06. Reuse it; do not regenerate it for ordinary feature work. |
| Local cloud mirror | 201,745 canonical non-script objects; 13,686,309,628 bytes (12.75 GiB). |
| Observations and labels | Settlement-day membership is fixed Local Standard Time. ACIS remains a proxy; exact measurement-operator and revision semantics remain unresolved. |
| Intraday panel | Corrected eight-station V5 panels use fixed-LST valid-time membership and retain 57 civil-local decisions per day from 05:00 through 19:00. |
| Operational cadence | Intended live inference is event-driven after an accepted observation, newly available forecast run, or other material input update. This is not implemented as the canonical training/evaluation surface yet. |
| Weather comparator | V5 operator-residual plus conditional-width work is the current retrospective comparator, not a production model. |
| Market evaluation | The broad eight-station informational benchmark is audited after a one-degree weather-bracket mapping repair. It diagnoses weather probability failure but cannot establish prospective fills. |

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
  fresh confirmation. The integrated baseline still records the old Innovation
  V2 source gap, but an isolated recovery branch has since restored the 32
  records and completed all 393 rows. Corrected NBM remains a source-coverage
  NO-GO.
- NOAA GFS LAMP/LAV collection is terminally complete and integrity-validated at
  2,304/2,304 source objects. Historical first-receipt timing is not certified.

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
- `codex/lav-feature-integration-v1` at audit commit `e5aa14c`:
  corrected V5 plus the frozen four-field LAV family improves equal-station/
  equal-date CRPS by `0.0302455°F` (3.068%), with 95% interval
  `[-0.0392176, -0.0212559]` and point improvement at all eight stations. The
  result is availability-assumed and outcome-exposed; advance the unchanged
  family to genuinely fresh confirmation only after its timing contract is
  resolved.
- `codex/lav-vs-kalshi-benchmark-v1` at predeclaration `08c2545`:
  only 19 exact-time complete-ladder decisions per lag survive across two KLAX
  dates. C1 descriptively improves RPS over C0 at +30/+45/+60, while Kalshi's
  normalized candle-BBO midpoint distribution is substantially better than
  both. Coverage and market evidence fail promotion/execution gates; overall
  `NOT_TESTABLE_FOR_PROMOTION`.
- `codex/weather-vs-kalshi-root-cause-audit-v1` based on V2 commit `4d4e985`:
  V2's weather-to-contract mapping was shifted down one degree. The narrow
  repair improves C1 RPS from `0.09592` to `0.08820` but leaves a `0.03166`
  Kalshi gap (`[0.02787, 0.03560]`). The repaired failure is mixed: center
  errors dominate large misses, while the static distribution is independently
  material and at least as important late. This is informational, not
  execution evidence.

These conclusions are valid only for their frozen scopes. The listed audit
branches are not merged into `main` as of this status date.

## Active work

| Work | Branch/worktree state | Status |
|---|---|---|
| LAV source timing / market-latency resolution | `codex/source-parity-market-latency-audit-v1` at committed `0794992` | **EVIDENCE INCOMPLETE** — live/archive overlap, uncensored first receipts, and synchronized market reaction remain unmeasured |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/feature-priority-audit-v1` | `a438e80` | worker report complete; retain as hypothesis prioritization, not performance evidence |
| `codex/luna-max-weather-research-audit-v1` | `c25f5ec` | research/audit branch; integrate only audited conclusions |
| `codex/wethr-causal-source-audit-v1` | `a59773e` | source feasibility context; paid Wethr access is not the current collection plan |
| `codex/fixed-lst-innovation-v2-recovery` | `1a01013` | all 32 missing records recovered and complete 393-row rerun audited; H inconclusive, G/HG rejected |
| `codex/lav-feature-integration-v1` | `e5aa14c` audit checkpoint | frozen weather-value screen passes; merge evidence, then resolve timing and obtain fresh confirmation |
| `codex/lav-vs-kalshi-benchmark-v1` | `08c2545` predeclaration plus sealed scoring | two-date candle benchmark complete; descriptive only, not executable or promotion-grade |
| `codex/weather-vs-kalshi-root-cause-audit-v1` | audited decomposition checkpoints through `488f5e7` | benchmark defect repaired; remaining mixed center/distribution failure quantified on 31,412 rows |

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

Resolve the LAV source-timing contract, then predeclare genuinely untouched LAV
confirmation without changing the four-field family. Corrected-window NBM
source coverage, fresh Residual V1 confirmation, and the ASOS five-minute
operator limitation remain separate dependencies. See `NEXT_ACTIONS.md`.
