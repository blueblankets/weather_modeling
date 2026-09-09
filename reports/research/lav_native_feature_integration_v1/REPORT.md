# LAV native-feature integration v1 — final report

Status: **INDEPENDENTLY AUDITED; ADVANCE TO FRESH CONFIRMATION ONLY**  
Date: **2026-09-09**  
Branch: `codex/lav-feature-integration-v1`

## Result in ordinary language

Adding the four frozen NOAA GFS LAMP/LAV fields to corrected fixed-LST V5
improved the held-out weather forecast distribution by about **3.07% CRPS**.
The equal-station/equal-date score fell from `0.9858505°F` to `0.9556050°F`, a
paired difference of `-0.0302455°F`. The station-stratified date-bootstrap 95%
interval is `[-0.0392176, -0.0212559]`, entirely below zero. Center MAE fell
from `1.3623844°F` to `1.3316183°F`.

All eight stations improved at the point-estimate level. No station materially
worsened. Six station intervals are entirely below zero; KBOS and KPHX improve
at the point estimate but their intervals cross zero. Leaving out any one
station preserves a negative pooled difference.

This is a real pass of the frozen incremental **weather-value** screen, but it
is not fresh confirmation, causal timing certification, tradability evidence,
or model adoption. Every evaluation outcome date had already been exposed to
earlier V5 research. The strongest permissible recommendation is therefore
`ADVANCE_FRESH_CONFIRMATION_ONLY`.

## Frozen comparison

- **C0:** byte-identified corrected fixed-LST V5 operator-residual predictions.
- **C1:** the same station-specific, date-weighted ridge procedure with four
  appended fields: LAV remaining maximum minus the operator base, first
  remaining LAV temperature minus current temperature, forecast age, and a LAV
  missingness flag.
- **Population:** 44,367 held-out decisions and 840 held-out station-dates at
  eight stations. The underlying corrected panel has 111,577 decisions and
  2,169 station-dates.
- **Primary metric:** mean paired CRPS within station-date, then equal weight
  across stations.
- **Uncertainty:** 10,000 station-stratified event-date bootstrap draws, seed
  `20260909`. Intraday rows are never treated as independent events.
- **Outcome use:** no Kalshi price, payout, or market field entered feature
  construction, fitting, selection, or scoring.

The predeclaration, feature artifact, folds, prediction artifact, and acceptance
criteria were committed before candidate outcomes were scored.

## Primary and timing-sensitivity results

| Assumed lag after nominal initialization | C0 CRPS | C1 CRPS | C1 − C0 | 95% interval | Relative change |
|---:|---:|---:|---:|---:|---:|
| 30 min | 0.985851 | 0.955605 | **-0.030246** | [-0.039218, -0.021256] | **-3.068%** |
| 45 min | 0.985851 | 0.955762 | **-0.030089** | [-0.039313, -0.020974] | **-3.052%** |
| 60 min | 0.985851 | 0.956487 | **-0.029363** | [-0.038900, -0.019653] | **-2.978%** |

These are not three labels applied to the same forecast. Increasing the lag can
select the preceding hourly run:

- 30 versus 45 minutes selects a different, one-hour-older run for 11,678 of
  44,367 held-out decisions (26.32%); the remaining maximum changes for 5,096
  rows where both runs are complete.
- 30 versus 60 minutes selects a different, one-hour-older run for 22,566
  held-out decisions (50.86%); the remaining maximum changes for 9,641 complete
  pairs.
- 45 versus 60 minutes changes the run for 10,888 held-out decisions (24.54%);
  4,545 complete pairs change their remaining maximum.

The point gain survives materially different selected LAV cycles at both
stricter lags. That is useful robustness evidence, not proof that any lag equals
historical first receipt.

## Station results

| Station | C1 − C0 CRPS (°F) | Station-date bootstrap 95% interval | C0 center MAE | C1 center MAE |
|---|---:|---:|---:|---:|
| KATL | -0.057755 | [-0.101459, -0.013201] | 1.472270 | 1.399868 |
| KAUS | -0.006520 | [-0.010317, -0.002952] | 1.458516 | 1.445256 |
| KBOS | -0.020188 | [-0.056324, 0.015800] | 1.615632 | 1.608412 |
| KDEN | -0.022333 | [-0.044825, -0.000673] | 1.336512 | 1.322851 |
| KLAX | -0.045173 | [-0.064721, -0.024958] | 1.214516 | 1.156784 |
| KMSY | -0.012241 | [-0.023447, -0.002392] | 1.406790 | 1.396819 |
| KPHX | -0.007201 | [-0.022362, 0.008167] | 1.037869 | 1.037553 |
| KSEA | -0.070553 | [-0.098123, -0.043784] | 1.356972 | 1.285404 |

All eight leave-one-station-out pooled differences remain below zero, ranging
from `-0.033635°F` to `-0.024487°F`. This is not a post-hoc station selection
rule; the family advances unchanged for a future predeclared test.

## Month, decision-time, and missingness diagnostics

Decision-weighted monthly differences at the primary lag are:

| Month | Decisions | C1 − C0 CRPS (°F) |
|---|---:|---:|
| 2026-01 | 57 | +0.090472 |
| 2026-02 | 4,469 | -0.055668 |
| 2026-03 | 11,802 | -0.018307 |
| 2026-04 | 9,065 | -0.031926 |
| 2026-05 | 12,874 | -0.029444 |
| 2026-06 | 6,100 | -0.044748 |

January contains only 57 held-out decisions and is retained as an adverse small
slice, not used to redesign the family. At the 57 civil-local decision times,
55 improve. The strongest decision-time difference is `-0.061325°F` at 09:45.
The only positive values are tiny: `+0.000399°F` at 16:00 and `+0.000228°F` at
17:00. Exact 15-minute results are stored in `metrics.json` and independently
reconstructed in `FINAL_INDEPENDENT_AUDIT.json`.

Primary complete LAV coverage is 43,198 / 44,367 held-out decisions
(`97.3652%`). The broader pre-fold feature surface is 110,408 / 111,577
(`98.9523%`). The 1,169 missing held-out decisions arise from the preserved
March 27–29 model-date omissions; fixed-LST/UTC boundary mapping places 11 of
those decisions on local March 26. They are distributed across all stations.

The missing subset worsens by `+0.075945°F`, but the audit does not find a
punitive missingness coefficient:

- switching the missingness flag from one to zero changes mean CRPS by exactly
  zero on these rows, and its mean raw correction contribution is zero;
- C0 CRPS is only `0.003437°F` worse on missing than complete rows, so an
  unusually difficult baseline weather regime is not the main explanation;
- neutralizing all four LAV-block terms makes the candidate still worse
  (`+0.103929°F` versus C0), while the actual imputed/age block recovers
  `0.027984°F` of that loss;
- C0 and C1 scale choices are effectively identical on this subset.

The reproducible mechanism is therefore the candidate model's joint refit of
its location coefficients/intercept when the extra family is introduced. On a
contiguous period where LAV is entirely missing, the refitted non-LAV location
mapping transfers worse than C0. Training-fold median imputation plus forecast
age partly mitigates the loss; the explicit missingness coefficient does not
cause it. This is a concrete risk to monitor in fresh confirmation.

## Why high correlation still leaves incremental value

The held-out LAV remaining maximum correlates `0.9870101` with the existing
consensus. Its absolute level is therefore mostly redundant. The frozen model,
however, uses LAV's **departure from the operator base**:

- that departure has standard deviation `3.3837°F`, median `-0.9978°F`, and is
  at least 1°F in absolute value on 73.25% of complete held-out decisions;
- it correlates `0.4137` with the eventual label-minus-base residual;
- its fitted coefficient is positive in all 28 primary fold models, with a
  median raw-scale coefficient of `0.2586`;
- its mean absolute direct standardized contribution is `0.5657°F`, far larger
  than the first-hour difference (`0.0729°F`), age (`0.0229°F`), or missingness
  (`0.0024°F`) terms.

Thus the evidence supports a narrow interpretation: station-calibrated LAV
often disagrees with the current operator base by several degrees, and the
ridge uses part of that disagreement as an incremental correction. It does not
show that a second near-duplicate forecast level is generally valuable.

## Availability and source-timing boundary

NOAA/MDL documents hourly LAMP forecasts with hourly projections through 25
hours and describes operational availability at about 40 minutes after the top
of the hour. Those statements establish product cadence and approximate modern
operations, not historical receipt for each 2018–2026 archive object.

The clocks remain distinct:

| Clock | What this experiment knows |
|---|---|
| Parsed model initialization | Exact nominal `HH:30Z` value in each record |
| First required product availability | **Unknown historically**; represented by the frozen +30-minute assumption and +45/+60 sensitivities |
| Completion of every needed horizon | Required valid-hour coverage is verified inside the selected record; historical time when the complete record first became retrievable is not certified |
| Archive timestamp | Preserved as identity metadata; never used as first publication |
| Collector retrieval | Retrospective 2026 collection time; not a historical decision-time clock |
| Third-party ingestion | Unmeasured and unused |
| Kalshi market reaction | Unmeasured; no synchronized event-level book existed |

The separate source-parity audit captured four live NOAA/NOMADS cycles, all
left-censored, and had zero same-logical-record archive overlaps because the
current-month archive counterparts were not yet present. It therefore reports
`PARITY_EVIDENCE_INCOMPLETE`, `HISTORICAL_TIMING_UNCERTIFIED`, and
`MARKET_TIMING_UNMEASURED`. The LAV weather-value result remains explicitly
conditioned on an availability assumption until prospective first-seen receipt,
archive parity/revision, and source-to-market timing evidence resolve that
interval.

## Independent audit

The final audit reconstructed, rather than trusted, the committed metrics. It:

- recalculated all 133,101 lagged prediction scores from locations, scales,
  labels, and the 40–110°F survival grid;
- reconstructed all three grouped bootstraps at the independent event-date
  level and each station interval;
- matched every C0 key, fold, label, location, scale, and score;
- rebuilt all 21 non-LAV features from the corrected training views, appended
  exactly the four frozen LAV fields, and reproduced every C1 location from the
  stored fold models;
- matched C0 training/calibration/embargo/test partitions;
- checked the expected no-fallback hourly run, fixed-LST horizon, coverage, and
  missingness contract on all 334,731 feature rows;
- re-read 24 early/middle/late source records across all eight stations,
  checking station mapping, initialization, lead/valid-time identity, raw
  SHA-256, required horizon values, and remaining maximum;
- reproduced all leave-one-station-out differences and the missing-row
  counterfactuals.

The deterministic scoring rerun was byte-identical for predictions, folds,
metrics, and manifest. The original auditor also reran byte-identically.
Focused tests report 13 passed; the final auditor passes static checks and
compilation.

Exact hashes, commands, reconstructed subgroup results, source samples, and
counterfactuals are in `FINAL_INDEPENDENT_AUDIT.json`.

## Verdict and remaining proof

**Recommendation: `ADVANCE_FRESH_CONFIRMATION_ONLY`.** Merge the evidence and
implementation, but do not adopt LAV as a production feature yet.

Before promotion:

1. resolve the source timing contract with genuinely first-seen receipts and
   live/archive parity, preserving an uncertainty interval where exact history
   cannot be recovered;
2. predeclare a genuinely untouched temporal or geographic confirmation using
   the unchanged four-field family and missingness policy;
3. keep station-date as the independent event unit and explicitly evaluate a
   contiguous source outage;
4. only after weather predictions are frozen, test market reaction and
   executable value with synchronized sequenced books, trades, fees, and
   no-fill treatment.

The fixed-LST measurement-operator, ACIS proxy-label, revision, and event-driven
panel limitations remain unchanged.

