# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-11-05**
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
| RRFSv1 temperature source feasibility | `codex/rrfs-operational-temperature-feasibility-v1` | **ACTIVE, SOURCE-ONLY** — pre-implementation parallel evidence remains: the 2026-10-29 00Z TMAX cycle has contiguous f01-f32 coverage, all 32 fields decoded with finite grids/eight station points aligned, and all NOMADS/S3 payload pairs byte-identical (53,474,931 indexed bytes per endpoint); NCO confirms RRFS/REFS operational start at 12Z on 2026-11-03; three post-transition production cycles from the observed `/prod/rrfs.YYYYMMDD/CC/` layout pass field/decode/grid checks. One 2026-11-04 00Z/f006 production field from the operational S3 bucket is byte-identical with NOMADS (1,628,963 bytes; SHA-256 `24100c63302eefee59bdc3002bb32725ff9340be77df8db3db1c8804bf2112c4`) and decodes to the expected TMAX period with all eight grid points aligned. Two 2026-11-04 06Z production fields from operational S3 and NOMADS are byte-identical: f006 (1,651,747 bytes; SHA-256 `b5cea7f581bef2e7ed08ffd01f9bf8a19cab96e66d1764b539b4ec157cbd5942`), locally retrieved at 10:10Z about 50 minutes before its 11-12Z interval; and f007 (1,649,323 bytes; SHA-256 `da4036153289d4b6aad25824803120a18c419ab70760acd6b1d5470e2b7634b6`), retrieved at 10:51Z about 69 minutes before its 12-13Z interval. Both pass the same decode/grid checks. Their manifest SHA-256 values are `b17ab8fbdd68bb9943ea59f2056d3fc76552419406aef87a0bed5d170557f188` and `36818bd6a1902dcfa598e6422d1e38e3a4ed2130de095cf6fd36a0f63136374c`, respectively. These are two fields from one cycle and do not prove first-public or consumer-accepted timing. One Nov 4 00Z cycle captured f06-f32, the union covering all eight fixed-LST target windows, at 02:54-02:57Z before the earliest 05Z target start. These are research-side request/response receipts, not first-public timestamps or consumer-accepted input receipts; recurring event-time availability, the C1+B producer handoff, score, and model value remain open |
| GOES ABI fractional snow cover source feasibility | `codex/rrfs-operational-temperature-feasibility-v1`, task #99 | **BOUNDED PREFLIGHT NO-GO** — FAA-coordinate audit found 35/144 good station-pixels and zero positive FSC values; historical download receipts do not establish causal first-public timing. No model score. See the indexed source report. |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/settlement-distribution-representation-v2` | `775863a` | independently audited; reject bounded soft-prior candidate on KMSY/tail gates; integrate negative result |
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
- RRFS/REFS entered operations at 12Z on 2026-11-03. Three post-transition
  production cycles pass identity/decode/grid checks; a Nov 4 00Z cycle
  covers the complete fixed-LST windows for all eight stations and was locally
  retrieved before the earliest target interval began. Nov 4 06Z/f006 and f007
  fields were also retrieved from both production mirrors at 10:10Z and 10:51Z,
  about 50 and 69 minutes before their 11-12Z and 12-13Z intervals. These are
  research-side source receipts, not source first-public or production
  consumer-acceptance evidence; the earlier 12Z/f01 retrieval was still about
  12h32 after its valid time. The f006/f007 samples share one cycle.
  Repeated cycle-to-cycle event availability and model value remain unverified.
- The separate 2026-11-04 18Z index-availability observer was stopped at the
  user's direction relayed in shared-board message #1531, before its 21:00Z
  cutoff. Its partial ledger contains no
  target index; the last HTTP 404 observations were at 18:34Z and later S3
  attempts failed DNS through 18:51Z. This incomplete run does not establish
  later absence, first-public time, or consumer acceptance.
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
