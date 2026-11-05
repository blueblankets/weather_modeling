# Project Status

Status: **CANONICAL CURRENT STATE**
As of: **2026-11-04**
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
- R6 task #70 tested a training-free hard floor at the raw V5 running maximum
  on the exposed #55 distribution. The source/operator gate failed: 15.51% of
  decisions had ACIS final labels below that maximum, and RPS-weather CRPS
  worsened by `0.04833°F` (95% date-block CI `[+0.03787, +0.05904]`). This
  reinforces D004 for the proxy target but does not establish exact settlement
  operator parity; do not impose the raw maximum as a hard floor.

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
- `codex/c1b-seasonal-residual-modulation-v2` at `f926733`: the existing-data
  annual-cycle C1+B candidate lowered retrospective ACIS-proxy CRPS by
  `0.00583°F` (95% date-block interval `[-0.01014, -0.00147]`) over
  2023-01–2024-10. It failed the frozen `0.01°F` effect-size gate, improved
  only five of eight stations, and KPHX had a wholly adverse station interval.
  Do not promote or retune on those exposed rows; this is not a Kalshi-edge
  result. Task #52's earlier v1 protocol was blocked at no-fit preflight for
  insufficient label support.
- `codex/settlement-aware-discrete-head-v1` at `333b7c2`: the adaptive integer
  head reduced pooled bracket RPS from `0.08820` to `0.08292`, but failed the
  frozen station guard because KMSY regressed by `+0.01459` (95% CI
  `[+0.00992, +0.01895]`); tail-winning rows also regressed by `+0.01195`.
  Independent reconstruction passed and the candidate was rejected. Do not
  proceed to a center change on top of it or retune the exposed rows.
- `codex/settlement-distribution-representation-v2` at `775863a`: the bounded
  soft-prior successor reduced overall bracket RPS to `0.07852`, but failed the
  frozen KMSY guard (`+0.00690`, 95% CI `[+0.00302, +0.01086]`) and tail
  materiality limit (`+0.00475` versus `+0.001`). The independent audit passed
  and the candidate was rejected. Its ablation identified mean tilting as the
  regression source; unshifted integer-bin encoding reproduces C1 without a
  gain. Both results are exposed retrospective evidence, not executable-edge
  evidence.

These conclusions are valid only for their frozen scopes. These branches are
not merged into `main` as of this status date.

### New owner-scored existing-data results

- Task #66 is a supplementary weather-CRPS comparison of saved #53 against the
  independently audited full-history C1 predictions. On 42,657 exactly matched
  decisions (814 station-dates, eight stations), CRPS fell from `0.92775°F` to
  `0.88866°F` (delta `-0.03909°F`, 95% date-block CI
  `[-0.04635, -0.03194]`). All eight station point estimates improved and
  coverage was 100%; therefore the C1 fallback had zero rows. R2 had already
  announced and scored the same #53/C1 fallback policy on market-matched keys;
  #66 is not an independent model advance. R2 reports C1-relative RPS
  `-0.004959`, but the candidate remains `+0.026705` RPS worse than midpoint
  and tail outcomes regress `+0.004348`. No executable-edge claim is supported.
  Historical availability is partly assumed and #48 chronology review remains
  pending. See the #66 report plus R2's
  `researcher2_r7_market_rps_fallback_v1/REPORT.md`.

- R7 task #59, `codex/researcher7-prequential-width-skew-v1` at `7955c0e`:
  the frozen no-fit #48 center + #45 width + #55 skew composition lowered
  exposed CRPS to `0.873262°F` from #53 `0.888662°F` and the #55 secondary
  `0.883676°F`, but failed the predeclared central-90 coverage safeguard.
  Coverage was `88.4614%` versus `90.4658%` for #53, worsening nominal-90
  calibration error by `1.0728` percentage points against a `1.0000`-point
  limit. Reject this exact composition and do not retune it on the exposed
  folds. R1 task #69 therefore stopped at NO_SCORE; no market RPS was run.

- R2 task #67, `codex/researcher2-r6-asymmetric-market-rps-v1` at `c7ff797`:
  #55 with exact C1 fallback scored `0.082924` RPS versus C1 `0.088204`
  (delta `-0.005280`, 95% CI `[-0.007319, -0.003191]`) on exposed market keys,
  but remained `+0.026384` worse than midpoint (95% CI
  `[+0.022984, +0.029985]`). Open-tail outcomes regressed `+0.015346` over
  4,832 decisions. No market beat or executable edge was shown.

- R5 task #68, `codex/researcher5-hrrr-cloud-moist-path-v1` at `dbc233c`:
  the frozen same-cycle HRRR cloud/dewpoint path lowered B CRPS by
  `0.008979884°F` (95% date CI `[-0.011148654, -0.006894345]`) but missed its
  preregistered `0.010°F` practical-gain gate. Only six of eight station points
  improved, and historical issue/feature-ready timing remained assumed. Reject
  this candidate without station rescue or retuning; frozen B remains.

- R5 task #71, `codex/researcher5-hrrr-thermal-curvature-v1` at `6b441bf`:
  the preregistered hourly issued-HRRR temperature curvature lowered exposed
  family-B CRPS by `0.007413°F` (95% station/date CI
  `[-0.009224, -0.005700]`), but failed the frozen `0.010°F` practical-gain
  gate. KDEN and KSEA point estimates were adverse, with nine of 28 folds
  regressing. The saved-output audit passed, but historical first receipt and
  exact settlement timing remain uncertified. Reject this candidate and stop
  retuning the exposed curve family; see its branch report.

- R1 task #73, `codex/r1-r7-composite-market-rps-v1` at the frozen protocol
  commit `0fda9ed`: the existing-data HRRR cycle-to-cycle remaining-maximum
  correction scored `0.9137568663°F` versus family B `0.9137202436°F` on 42,657
  exact decisions (delta `+0.0000366226°F`, 95% date-bootstrap CI
  `[-0.0001529164, +0.0002235764]`). Only four of eight station points
  improved; the preregistered effect-size and interval gates failed. No market
  screen was run. Do not retune these exposed dates. Historical 45-minute
  availability remains uncertified; see
  `reports/research/r1_hrrr_cycle_revision_center_v1/REPORT.md`.

- R1 task #77, `r1_online_width_market_rps_v1`: **NO_SCORE** at key-only
  preflight. Frozen #45 and family-B forecasts have the same 42,657 keys, but
  cover only 29,979/31,412 (95.44%) authoritative market rows; 1,433 KLAX keys
  across 34 station-dates are missing. The locked protocol allowed no fallback
  or panel shrinkage, so no market outcome values or RPS scores were used.
  This does not change #45's weather result and says nothing about its market
  value. See `reports/research/r1_online_width_market_rps_v1/REPORT.md`.

- R1 task #78, `r1_online_width_c1_fallback_market_rps_v1`: the exact
  31,412-key policy scored with C1 fallback on the prespecified 1,433 missing
  KLAX keys. Candidate RPS was `0.087711` versus `0.088533` for B with the same
  fallback, a statistically negative delta of `-0.000823` (95% CI
  `[-0.001147, -0.000501]`) that missed the frozen `-0.001` practical gate.
  Candidate remained `+0.031171` RPS worse than the midpoint (95% CI
  `[+0.026968, +0.035663]`), with zero of eight station gains versus market
  and an adverse open-tail delta of `+0.024329`. Reject this market policy; do
  not retune the exposed candidate. No execution edge was shown. See
  `reports/research/r1_online_width_c1_fallback_market_rps_v1/REPORT.md`.

- R1 task #79, `r1_r5_hrrr_path_market_rps_v1`: the saved #51 HRRR path
  candidate plus exact C1 fallback scored `0.086859` RPS versus `0.088533` for
  B with the same fallback (delta `-0.001674`, 95% date-bootstrap CI
  `[-0.002145, -0.001210]`). It remains `+0.030320` worse than normalized
  midpoint (`0.056540`; 95% CI `[+0.026154, +0.034782]`), loses at all eight
  stations, and fails the market open-tail gate. Reject this fixed market
  policy; do not retune #51 on the exposed panel. The weather-only #51 result
  remains exposed development evidence, not fresh confirmation. No execution
  edge was shown. See `reports/research/r1_r5_hrrr_path_market_rps_v1/REPORT.md`.

- R1 task #85, `r1_r7_prequential_market_weather_pool_v1` at `5ae388b`: the
  past-only R7 #53-to-midpoint pool scored `0.05708615` RPS versus midpoint
  `0.05718719`, delta `-0.00010104` (95% date-cluster CI
  `[-0.00024426, +0.00003831]`). It misses both the `-0.001` practical gate
  and the interval gate. The separate 9,890-row matched-only delta is
  `-0.00009957` (95% CI `[-0.00024808, +0.00004397]`). Six of eight station
  means improve and the open-tail delta is `+0.00021986`, but neither changes
  the primary failure. The #53-only policy with midpoint fallback is
  `+0.02250331` RPS worse than midpoint after the aggregate-only metric-label
  correction. Do not retune this pool on exposed rows. This result overlaps
  #66 and is correlated with #82, #83, and #84; it does not establish market
  edge, settlement parity, or source-ready timing. No new data were collected.
  See the report and `AMENDMENT_001_METRIC_LABEL_CORRECTION.md` under
  `reports/research/r1_r7_prequential_market_weather_pool_v1/`.

- R1 task #86, `r1_r7_disagreement_overlay_v1` at `400c214`: the frozen
  high-disagreement #53 overlay worsened all-row exact-time midpoint RPS by
  `+0.00398222` (95% date-cluster interval `[+0.00221569, +0.00591153]`),
  worsened matched-only RPS by `+0.00420323`, and improved zero of eight
  station means. The frozen trigger fired on 313/9,890 matched rows; its
  triggered-only diagnostic was also adverse. Reject this overlay and do not
  retune it on the exposed panel. The input-only preflight and single score
  used committed files only; no new data were collected. Evidence remains
  correlated ACIS-proxy development and establishes no executable edge. See
  `reports/research/r1_r7_disagreement_overlay_v1/`.

- R1 task #88, `r1_r7_station_aware_pool_v1` at `9d9d8a5`: the fixed continuous
  station-shrunk #53 pool changed all-row midpoint RPS by only `-0.00002943`
  (95% date-cluster interval `[-0.00016711, +0.00010553]`). Matched-only delta
  was `-0.00002162` with a CI crossing zero, and only three of eight station
  means improved. The frozen gate failed; do not retune this estimator on the
  exposed panel. The #53-only policy with midpoint fallback remains `+0.02250331`
  worse than midpoint. Score and preflight used committed files only; no new
  data were collected. A diagnostic label correction used saved aggregate
  means only; no row-level data were reloaded or score rerun. See
  `reports/research/r1_r7_station_aware_pool_v1/`.

## Active work

| Work | Branch/worktree state | Status |
|---|---|---|
| Additional forecast collector | `codex/additional-forecast-collector-v1` at `1c45151` | Existing implementation preserved; no new collection or collector run in Researcher 1's current user-directed scope |
| Adaptive discrete probability head | `codex/settlement-aware-discrete-head-v1` and `codex/settlement-distribution-representation-v2` | **REJECTED** by station/tail safeguards; do not treat as the next experiment |
| R6 task #72 operator-aware center | `codex/researcher6-operator-aware-center-v1` | One frozen existing-data weather score in progress under R6; no source collection |
| R1 task #89 conditional #72 market-RPS screen | `codex/r1-r6-operator-aware-market-rps-v1` | Predeclared and claimed; no score until #72 passes its weather gate and existing inputs pass key-only preflight |

## Completed isolated work awaiting audit or integration

| Branch | Head | Decision state |
|---|---|---|
| `codex/settlement-running-lower-bound-audit-v1` | `f6de1e2` | audited; integrate negative result |
| `codex/residual-innovation-fresh-confirmation-v2` | `8b192fb` | audited; do not promote universal exact-05 residual |
| `codex/feature-priority-audit-v1` | `a438e80` | worker report complete; retain as hypothesis prioritization, not performance evidence |
| `codex/luna-max-weather-research-audit-v1` | `c25f5ec` | research/audit branch; integrate only audited conclusions |
| `codex/wethr-causal-source-audit-v1` | `a59773e` | source feasibility context; paid Wethr access is not the current collection plan |
| `codex/c1b-seasonal-residual-modulation-v2` | #58 at `79f2dd0`; #66 artifacts in current branch | #58 no-advance; #66 supplementary CRPS comparison overlaps R2's same-policy market screen; not independent advancement |
| `codex/settlement-aware-discrete-head-v1` | `333b7c2` | independently reconstructed; rejected on KMSY and tail safety |
| `codex/settlement-distribution-representation-v2` | `775863a` | independently audited; rejected on KMSY and tail safety |
| `codex/researcher7-prequential-width-skew-v1` | `7955c0e` | #59 rejected on frozen central-90 coverage safeguard; exposed development only |
| `codex/researcher2-r6-asymmetric-market-rps-v1` | `c7ff797` | #67 improves C1-relative RPS but fails midpoint gate; exposed development only |
| `codex/r1-r7-composite-market-rps-v1` | `f8410aa` | #69 closed NO_SCORE because #59 failed candidate eligibility; no market rows loaded |
| `codex/researcher5-hrrr-cloud-moist-path-v1` | `dbc233c` | #68 rejected under fixed practical CRPS gate; availability history assumed |
| `codex/researcher6-physical-max-censor-v1` | `d6c48d9` | #70 rejected; raw-max hard floor contradicts exposed ACIS labels and worsens CRPS |
| `codex/r1-r7-composite-market-rps-v1` | #73 at `0fda9ed` | HRRR cycle-revision correction rejected by frozen weather gate; no market screen |
| `codex/r1-r7-composite-market-rps-v1` | #82 at `c649fb2` | Exact-time midpoint temperature calibration **NO ADVANCE**; execution exceeded the one-score allowance, so retain only as a development diagnostic; do not retune on the exposed panel |
| `codex/r1-r7-weather-market-pool-v1` | #85 at `5ae388b` | R7 #53 weather-to-midpoint pool is inconclusive and does not advance; exposed, correlated development only |
| `codex/r1-r7-station-aware-pool-v1` | #88 at `9d9d8a5` | Station-aware #53 pool did not advance; all-row effect was tiny and interval crossed zero; no retuning on exposed panel |
| `codex/researcher5-hrrr-thermal-curvature-v1` | #71 at `6b441bf` | Rejected under the frozen practical CRPS gate; no retuning on exposed folds |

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
- This goal's current model work follows the 2026-11-04 user direction to use
  existing data only. Researcher 1 will not collect, refresh, or launch sources
  in this scope. The v2 seasonal result used no new collection or market prices.

## Next dependency

Keep #53 as an exposed weather-skill lead only; do not retune its rows or call
it a market edge. R1 #85 and #88 did not establish a useful market adjustment,
and #86's high-disagreement overlay was harmful. The full intraday-residual
queue item overlaps the already rejected/no-go #4, #40, #49, and #71 feature
families; a repeat on the same exposed panel is not justified. R6 #72 is the
only current owner-scored weather candidate. R1 #89 has frozen one conditional
screen against existing market rows if #72 passes. No data collection or
source refresh is part of this assignment. The ASOS five-minute operator
limitation remains a separate settlement gate. See `NEXT_ACTIONS.md`.
