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

### Branch-only exact-minute market-prior screen

- `codex/causal-market-prior-exact-minute-v1` computed a single global linear
  pool of normalized exact-time Kalshi midpoints and frozen C1 probabilities.
  On its forward test dates (2,416 decisions, 408 station-dates, 8 stations,
  2026-04-16 through 2026-06-29), candidate RPS was `0.0563580` versus market
  `0.0563235`; paired difference `+0.0000344`, date-bootstrap 95% interval
  `[-0.0000737, +0.0001491]`. Positive weather weight was selected in two of
  five blocks. The scorer's numeric verdict is **INCONCLUSIVE on the pinned
  benchmark labels**.
- A required pre-score settlement-source/version gate was not completed. The
  upstream historical audit is PARTIAL/NO-GO: exact CLI/latest-version rule
  binding is absent at KAUS, KDEN, and KLAX; CCA correction order remains
  unresolved at KAUS, KMSY, and KSEA; exchange-side receipt/adjudication is not
  bound. Therefore project status for contract-market interpretation is
  **NO_SCORE**. These metrics are retained as a diagnostic only and support no
  edge or no-edge inference. Historical LAV first-receipt timing is also
  uncertified. See the report and
  `reports/research/causal_market_prior_exact_minute_v1/LINEAGE_REVIEW_ADDENDUM.md`
  on the isolated branch; neither is integrated into `main`.
- A source-only follow-up retrieved and hash-bound two current API reads for all
  4,530 frozen market tickers and 755 event tickers. Every current market result
  was finalized and agreed with the frozen six-contract winner label; no market
  or event record changed between reads. The batched response omitted
  `is_provisional` on every market, and neither a rule-version history tied to
  the frozen quote time nor an exchange adjudication receipt ID was available.
  A later review treats the absent provisional field and adjudication receipt
  as provenance limitations, not stand-alone blockers for payout-target RPS.
  The pre-score lineage gate was missed and current rules do not bind to quote
  time, so **NO_SCORE** remains. A text-only follow-up parsed a place string
  and matching event date for all 4,530 rules; explicit station CLI, source URL,
  and latest-version wording appeared in 441 events at five stations. This
  current text does not resolve historical rule identity. See
  `reports/research/causal_market_prior_exact_minute_v1/OUTCOME_SOURCE_AUDIT.md`
  and `RULE_TEXT_AUDIT.md` on the isolated branch; raw captures remain outside
  Git.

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
