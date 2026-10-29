# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-10-28**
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
| Observations and labels | Settlement-day membership is fixed Local Standard Time. NWS documentation defines the general ASOS daily-high operator as the maximum minute-updated rolling five-minute average. ACIS remains a proxy; station-specific archive parity, CLI QC/revision, and exact Kalshi payout semantics remain unresolved. |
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
| Prospective paired weather-market confirmation stream | `codex/prospective-paired-weather-market-confirmation-v1` | **ACTIVE, NO-GO FOR SCORING** — the public batch API returned 48/48 market keys, but no live C1+B feature-input producer or shadow rows exist, station settlement binding remains open, and the original V1 window cannot meet its 75-date gate. No market result; see `reports/research/prospective_paired_weather_market_confirmation_v1/REPORT.md`. |
| Settlement-aware discrete probability head | branch from corrected benchmark integration | **NEXT CONTROLLED EXPERIMENT** — preserve C1 center and row eligibility; isolate adaptive distribution value before changing location |
| Aviation neighbor METAR V1 | Owner branch `codex/aviation-neighbor-metar-v1-repo`; supplemental audit branch `codex/aviation-neighbor-metar-v1` | **ACTIVE DEVELOPMENT ONLY** — AWC-only history has 0/42,657 exact parent-key overlap. GHCNh confirms exact ICAO source IDs for 61/71 graph stations; eight annual files returned 404, one lacked target elements, and K1YT remains unmatched. A conservative archive-presence candidate is exact ICAO FM15/FM16, source 223, quality 1 (documented as USAF SWO / Good); every target has at least 4 qualifying neighbors represented for each element, but it is not yet owner-frozen and has no historical first-capture timing. Read-only capture output advanced through cycle 5977428 at 23:01:07Z; the 24-hour session is incomplete and no process-liveness claim is made. The 741-row ledger has 367 pre-manifest and 374 post-manifest rows across 65 stations; all eight targets appear, and all 374 post-manifest raw coded times match API `obsTime`. Six graph stations remain unrepresented and two earlier long polling gaps remain under owner audit. The skipped numeric ID 5977426 is consistent with the collector's five-minute epoch-bucket ID formula. Cycle 5977428 recovered one HTTP 504 through a same-group retry; this does not prove forced-interruption resume. Public MADIS documentation does not establish historical first-availability; inspect only with already-authorized archive access. No candidate score or market evaluation. |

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
The neighbor METAR owner branch must complete the 24-hour capture and its
integrity/resume audit. The latest read-only follow-up showed output through
cycle 5977428 at 23:01:07Z; this audit makes no claim about PID liveness or
termination. Of 741 unique capture-ledger rows, 367 predate the 20:42:13Z
session manifest; keep those smoke-run rows separate unless their provenance
is bound. The 374 post-manifest rows span 65 stations and all eight targets,
but six graph stations are not yet represented, and two earlier polling gaps
exceed 20 minutes. The 10 raw METAR time versus API `obsTime` mismatches remain
confined to the pre-manifest subset. Cycle 5977428 recovered an HTTP 504 by
retrying the same group successfully, but that does not prove forced-resume
behavior. The 5977425-to-5977427 ID gap remains consistent with the collector's
five-minute epoch buckets. See
`aviation_neighbor_metar_v1/AWC_CAPTURE_LINEAGE_AUDIT_20261028.md`.

A supplemental GHCNh audit found 61/71 graph IDs with exact ICAO source
identity, eight missing 2026 station files, one station file without target
variables, and K1YT unmatched. Exact ICAO FM15/FM16 source-223 quality-1 rows
offer a documented conservative archive-presence candidate, but the owner must
freeze source/QC selection and resolve a permitted development-time availability
rule before any feature score. Otherwise record `NO_SCORE`. AWC-only history
overlaps none of the frozen development keys. Fresh confirmation still requires
75 complete dates. MADIS documentation says a saved dataset can be retrieved
from its first-ingest time, but the v4.7 release notes describe receipt-time
filtering as real-time only, the documented archive output has no receipt-time
field, and archive access is by request for registered users. Historical
first-availability remains unresolved; inspect a small sample only if the
experiment owner already has authorized archive access. Otherwise retain
`NO_SCORE` for retrospective development.
NWS documentation now establishes the general ASOS daily-high operator, but
does not make raw one-minute records, rounded five-minute METARs, or midnight
`4s` remarks exact substitutes for the CLI high. Station-specific reconstruction,
QC/revision, and payout binding remain open; see
`reports/research/asos_daily_high_operator_audit_v1/REPORT.md` and
`NEXT_ACTIONS.md`.
