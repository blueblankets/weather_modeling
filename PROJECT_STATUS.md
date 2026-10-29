# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-10-29**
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
| Observations and labels | Settlement-day membership is fixed Local Standard Time. NWS documents the public ASOS daily maximum as a rolling five-minute average updated each minute; ACIS remains a proxy, and exact event rule, product/version, revision, and exchange-receipt semantics remain unresolved. |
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
- `codex/asos-cli-version-audit-v1`: historical CLI/payout version audit is
  **PARTIAL / NO-GO** for exact label promotion. Among 1,132 captured payouts,
  the latest publicly archived CLI ordered against the recorded settlement
  field matches all 1,132. The three formerly unresolved CCA transmission
  dates are now resolved from hash-matched product headers. Across all four
  CCA cases, two precede and two follow settlement. The KMSY 87°F full-day
  CLI / 88°F payout discrepancy is
  explained by an 88°F CCA issued before the recorded settlement; a later
  KLAX CCA changed 63°F to 62°F after settlement. Captured rules lack exact
  CLI/version binding at KAUS, KDEN, and KLAX, and exchange-side receipt or
  adjudication telemetry is unavailable. NWS documentation establishes the
  general ASOS daily maximum as a rolling five-minute average updated each
  minute; raw one-minute archive maxima and
  rounded five-minute METAR values are not automatic substitutes. NCEI
  identifies the Page-2 field as average 1-minute dry-bulb temperature; its
  untransformed maximum is not the rolling five-minute CLI/DSM operator. No
  Page-2-to-DSM reconstruction is validated. This is exposed historical source
  evidence, not model or market-edge evidence.
  See the branch report and machine-readable reconciliation.

These conclusions are valid only for their frozen scopes. The cited branch
results remain separate from `main` as of this status date.

## Active work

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
| `codex/asos-cli-version-audit-v1` | branch result | partial/no-go; exact settlement label pathway remains unbound |

## Important limitations

- The public ASOS daily-maximum operator is documented as the rolling
  five-minute average updated each minute over the fixed-LST day. NCEI
  identifies the Page-2 element as average one-minute dry-bulb temperature;
  its raw maximum and rounded five-minute METAR values are not automatic
  substitutes for CLI/DSM. A Page-2-based reconstruction is not validated.
- Event-specific source/version rules and exchange-side receipt/adjudication
  remain unresolved at KAUS, KDEN, and KLAX; archived corrections can change
  public CLI values after settlement.
- ACIS remains a useful weather proxy but is not universally identical to the
  exact contract settlement source/version.
- Captured payouts and `settlement_ts` are historical API evidence, not
  exchange-side adjudication/receipt telemetry. The CLI version audit resolves
  the public CCA transmission chronology but does not close station-specific
  source rules or identify the exact version Kalshi received or consulted.
- Existing intraday panels sample every 15 minutes. They do not yet materialize
  a decision at every accepted observation update.
- Most recent feature and source experiments use already exposed dates. New
  promotion decisions require an exposure ledger and untouched confirmation.

## Next dependency

Recover the 32 source records needed for the complete Innovation V2 ledger,
repair corrected-window NBM source coverage, obtain fresh Residual V1
confirmation, and finish the additional-forecast collector acceptance tests.
Close the ASOS CLI source/version and five-minute operator limitations before
certifying exact settlement labels. See `NEXT_ACTIONS.md`.
