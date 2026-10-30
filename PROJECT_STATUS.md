# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-10-30**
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

- `codex/settlement-distribution-representation-v2` at `775863a`:
  the independently audited bounded soft-prior integer-PMF successor reduced
  overall bracket RPS from `0.08820` to `0.07852` on 31,412 market rows, but
  KMSY worsened by `+0.00690` (95% CI `+0.00302` to `+0.01086`) and tail RPS
  worsened by `+0.00475`, exceeding the frozen `+0.001` tail materiality gate.
  The candidate is **REJECTED** despite pooled and late-day gains. This is an
  exposed retrospective branch result, not a production or executable-edge
  result; C1 remains the comparator. See
  `reports/research/settlement_distribution_representation_v2/REPORT.md` and
  `FINAL_AUDIT.json`.

These conclusions are valid only for their frozen scopes. The listed branches
have not been merged into `main` as of 2026-10-30.

## Active work

| Work | Branch/worktree state | Status |
|---|---|---|
| Additional forecast collector | `codex/additional-forecast-collector-v1` at `92973ba` | **ACCEPTANCE COMPLETE ON BRANCH; NOT INTEGRATED** — 2,304 full-source objects and 2,304 schema-v2 extracts pass full-root verification; historical first-publication availability remains uncertified (`availability_certified=false`); no causal or trading conclusion |

No controlled model experiment is currently authorized from the tested discrete-head / soft-prior line. The latest candidate fails its frozen station and tail safeguards; do not proceed to a center change on top of it. C1 remains the current comparator. Any successor needs a distinct preregistered hypothesis and fresh untouched confirmation.


## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/settlement-distribution-representation-v2` | `775863a` | independently audited; rejected on KMSY and tail safeguards; integrate negative result |
| `codex/feature-priority-audit-v1` | `a438e80` | worker report complete; retain as hypothesis prioritization, not performance evidence |
| `codex/luna-max-weather-research-audit-v1` | `c25f5ec` | research/audit branch; integrate only audited conclusions |
| `codex/wethr-causal-source-audit-v1` | `a59773e` | source feasibility context; paid Wethr access is not the current collection plan |
| `codex/additional-forecast-collector-v1` | `92973ba` | full LAV source/extraction acceptance PASS; historical first-publication availability uncertified; causal integration pending |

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
repair corrected-window NBM source coverage, and obtain fresh Residual V1
confirmation. Full LAV collection acceptance is complete on branch
`codex/additional-forecast-collector-v1` at `92973ba`, but historical
first-publication availability remains uncertified; do not use the archive as a
causal input until that gate is resolved. The ASOS five-minute operator
limitation remains a separate settlement gate. See `NEXT_ACTIONS.md`.
