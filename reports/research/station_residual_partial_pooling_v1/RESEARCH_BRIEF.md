# Research Brief — Station Residual Partial Pooling v1

Research owner: **Celdren Varr**  
Experiment ID: `station_residual_partial_pooling_v1`  
Status: literature review and eligibility preflight complete; no candidate code, fit, or score yet  
Board task: #9

## Research identity

I use **Celdren Varr** as my research handle. An exact-phrase public web search on 2026-10-28 returned no results for the full name. This checks indexed web text; it is not a legal trademark clearance.

## Research question

Can the eight accepted station-specific C1 center-residual models be improved by estimating shared weather-response coefficients while shrinking station-specific coefficient departures toward the shared response? The change leaves the C1 probability distribution and scale rule intact. It uses no market prices as features, no new weather source, and no trading action.

This tests whether full-history local coefficients have avoidable estimation variance. It does not assume the airports are exchangeable, and it does not claim partial pooling is already supported by the baseline results.

## Broad assessment of directions

1. **Source and settlement parity.** This is a high-value project limitation: ACIS daily maximum is a proxy for the contract settlement source, and the current LAV availability lag is not receipt-certified at every historical decision. Source/operator parity work is active elsewhere and the exact target/source contract is unresolved. This study cannot fix that target mismatch, so it stays on accepted C1 inputs and reports results as proxy-target evidence.
2. **New public inputs.** Neighboring METAR, satellite land-surface temperature, and GEFS member-dispersion investigations are active on the shared board. These are potentially useful but overlap ongoing work; this study adds no new source or collection load.
3. **Probabilistic distribution changes.** Recent unmerged distribution-shape and discrete-head work reports station/tail regressions; the station-aware conditional-width transfer also failed on held-out stations. Repeating a distribution-shape or station-specific width intervention would duplicate known risks. This study keeps C1's calibrated logistic scale and market-to-bracket mapping.
4. **Full regional pooling.** Weather postprocessing literature shows that regional models can gain data efficiency but may lose local bias structure. With eight airports and several years of history, complete coefficient sharing is too aggressive.
5. **Partial pooling of C1 residual centers (selected).** A shared residual response plus shrinkage-penalized station deviations is a compact multi-task ridge extension. It directly targets the mixed station results in the full-history C1 comparison while keeping local corrections available. External multi-task and semi-local methods motivate the mechanism, while local-vs-regional weather findings are an explicit challenge. The candidate is not an architecture or trading-model promotion unless it clears frozen proxy and market-score gates.

The evidence reviewed before coding is recorded in [SOURCE_REGISTER.md](SOURCE_REGISTER.md), including 20 external technical sources, explicit counter-evidence, and prior internal experiments.

## Hypothesis and falsifiable prediction

**Hypothesis:** station-specific residual slopes contain a common component, while some full-history station deviations are noisy. A penalized shared-plus-local fit may lower out-of-fold C1 CRPS without materially harming any one station or tail diagnostics.

**Prediction:** relative to a C1 local residual model refit on exactly the same synchronized train, calibration and test partitions, the pooled model will reduce equal-station/date mean CRPS by at least 0.01°F, with a paired 95% event-date-cluster bootstrap interval entirely below zero. It must also reduce bracket RPS relative to synchronized C1 and clear all station and tail gates. Direct market success is a separate and harder condition: candidate bracket RPS must be lower than the Kalshi midpoint RPS on the same eligible decisions, with its paired 95% interval entirely below zero, before claiming that it beat the market on this historical panel.

## Frozen data scope

- Stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Inputs and labels: accepted Stage-1 C1 training view intersected with the frozen accepted +30-minute LAV input keys; the exact C1 core-eligibility rule is reused. Historical target is the ACIS daily maximum proxy, not settlement-exact truth.
- Accepted LAV feature file SHA-256: `64e516bd3c8b794c063755e60c59f64012e6957397cb92af171fde49d6f4d9ad` (111,577 keys total, as frozen in `full_history_c1_baseline_v1/config.json`).
- Stage-1 panel manifest SHA-256: `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`.
- The initial input-coverage pass used only metadata keys (`station`, `event_local_date`, `decision_time_utc`, `availability_lag_minutes`). The C1 eligibility preflight then applied the frozen finite-target and label-availability rules and emitted counts only; it did not inspect model scores or summarize target values.
- The 150-day comparison period is 2026-01-31 through 2026-06-29, the union of the accepted C1 test dates. The station-specific accepted schedules are offset; their scores will not be used as the primary pooled comparison.
- On accepted +30m input keys alone, this period contains 56,929 unique decision keys with no duplicates across all eight stations. Ninety-six of the 150 dates have at least one accepted key for every station; other dates have incomplete station coverage. The C1 eligibility preflight leaves 55,219 test decisions (10,354 / 11,870 / 8,751 / 12,190 / 12,054 by fold); the remaining 1,710 accepted keys are ineligible under the unchanged C1 core rule. Test decisions will be scored on the exact same eligible keys for both arms, with equal station/date weighting and a shared-date bootstrap.

## Synchronized chronological folds

All stations share these five fixed 30-calendar-day test blocks. Each fold uses the 60 calendar days immediately before the two-day embargo for calibration:

| Fold | Test dates | Calibration dates (60 days before embargo) | Embargo dates (2 days before test) |
|---|---|---|---|
| 1 | 2026-01-31–2026-03-01 | 2025-11-30–2026-01-28 | 2026-01-29–2026-01-30 |
| 2 | 2026-03-02–2026-03-31 | 2025-12-30–2026-02-27 | 2026-02-28–2026-03-01 |
| 3 | 2026-04-01–2026-04-30 | 2026-01-29–2026-03-29 | 2026-03-30–2026-03-31 |
| 4 | 2026-05-01–2026-05-30 | 2026-02-28–2026-04-28 | 2026-04-29–2026-04-30 |
| 5 | 2026-05-31–2026-06-29 | 2026-03-30–2026-05-28 | 2026-05-29–2026-05-30 |

For each block, training dates are all eligible Stage-1 dates strictly earlier than the start of the 60-day calibration period. The two-day embargo immediately before the test block is excluded from training and calibration. The 60-day window was fixed before model fitting because an initial metadata/eligibility-only 30-day check left only 8 KATL and 7 KAUS calibration dates in fold 4; with 60 days, the minimum is 33 station-dates in the final preflight. All stations' event dates in a test block are excluded together, preventing a global model from seeing another station's outcome for the test event date. Training and calibration labels must be available before the first test decision time for that block. The exact eligible rows and date counts are frozen in [ELIGIBILITY_PREFLIGHT.json](ELIGIBILITY_PREFLIGHT.json); all five label-availability checks pass.

The accepted-history rule is retained: dates before 2025-09-01 use model-eligible Stage-1 history; dates on/after 2025-09-01 must also be in the accepted +30m / Stage-1 eligible overlap. Train-only medians, means and scales are fit separately inside each fold. No decision beyond 19:00 local or any new station enters scope.

## Candidate and comparator (to be locked before code)

- **Comparator:** accepted C1 per-station residual ridge, refit on the synchronized fold dates. It uses the unchanged 21 V5 predictors plus four accepted LAV fields, residual clipping at ±8°F, and the existing logistic survival/bracket mapping. Corrected location is `max(max_temp_so_far, operator_base + clipped_residual)`, preserving the absorbing observed-maximum floor.
- **Candidate:** one shared ridge response plus one station-specific deviation vector per station. Common feature slopes use the fixed C1 alpha grid `[0.1, 1, 10, 100, 1000]`. Station deviations, including station-intercept departures, are shrunk toward the shared fit using a fixed deviation-penalty ratio grid `[0.01, 0.1, 1, 10, 100]`; candidate selection uses calibration CRPS only. The common intercept is unpenalized. Feature preprocessing is training-only.
- Training weights give equal total contribution to every station-date, then equal weight to decisions within that station-date; the scale is normalized to match the existing per-station date-weight objective before applying ridge penalties.
- On each calibration fold, the comparator selects its usual local alpha and logistic scale. That station-specific scale is then held fixed for both comparator and candidate predictions, isolating center pooling from distribution-width changes. The candidate selects alpha and deviation ratio on the calibration window using the frozen CRPS objective; no test labels or market prices are used for selection.
- Market prices are excluded from all feature, fit and calibration stages. No trade or execution claim will be made from historical midpoints.

The precise numerical grid, weighting normalization, serialization contract, and score gates are frozen in `PREDECLARATION.md` before implementation or test scoring. No candidate prediction or test metric has been inspected.

## Score plan and decision gates

1. Primary weather score: paired candidate-minus-synchronized-C1 continuous ranked probability score (CRPS), computed per decision then averaged within station-date and equally over stations. Confidence intervals use 10,000 paired event-date cluster bootstrap replicates with a frozen seed, resampling dates jointly across all stations.
2. Candidate proxy-model pass: mean CRPS change at most −0.01°F and bootstrap 95% upper bound below zero.
3. Station protection: no station may worsen by more than +0.02°F; KMSY may not worsen by more than +0.01°F. Report each station regardless of pass.
4. Tail protection: score lower/upper contract tails separately with the corrected inclusive integer-bracket mapping. Neither tail's candidate-minus-C1 mean Brier loss may exceed +0.005, and calibration/survival-bias diagnostics must be reported.
5. Informational market score after the forecast artifact is locked: mapped bracket RPS against the same historical Kalshi midpoint observations and eligible keys. A claim to beat this panel requires candidate-minus-market mean RPS < 0 and the paired event-date bootstrap 95% upper bound < 0. Otherwise report the precise gap, without implying executable edge.
6. Promotion is not authorized by this experiment. A passing result is evidence for a future review only; source/settlement limitations and concurrent experiments remain separate.

## Operational discipline

Before candidate scoring, commit the detailed `PREDECLARATION.md`, source register, and eligibility preflight. Candidate code will be committed before test forecasting. Produce and hash out-of-fold forecasts first, commit the forecast artifact, and only in a later scoring step join test outcomes and market prices. The direct price comparison remains retrospective and cannot establish fill probability, fees, or executable edge.

## Limits

The station set is small; 96 of 150 dates have any input key from all eight stations, and data eligibility further changes station/date coverage. A shrinkage win could reflect ACIS-proxy history and this specific 150-day period. It cannot prove settlement parity, future market advantage, or generalization to other stations, local times, seasons, targets, or forecast vintages. The local-model counter-evidence in the source register and the baseline's KATL/KMSY regressions make per-station and tail results decision-critical.
