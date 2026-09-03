# KLAX Dense Distribution V3 Result

Date: 2026-09-02

Verdict: **PASS_CONDITIONAL_WIDTH_FOR_BOUNDED_KLAX_DENSE_RESEARCH**

## Result

The calibrated conditional-width model achieved 2.769055 F CRPS versus 2.856962 F for the calibrated fixed-width reference. The held-out-date mean difference was -0.087904 F with a 95% date-block interval of [-0.106725, -0.069380].

The date-weighted climatology scored 3.259617 F and deterministic consensus scored 3.968871 F. These are sanity and forecast references, not the V3 model-selection gate.

The conditional model's 50% interval covered 63.4% of decisions with mean width 6.77 F. Its 90% interval covered 91.4% with mean width 18.15 F.

## Stability slices

| Dimension | Group | Dates | Mean conditional - fixed CRPS (F) | 95% date-block CI |
|---|---|---:|---:|---:|
| fold | fold_1 | 30 | -0.1043 | [-0.1553, -0.0594] |
| fold | fold_2 | 30 | -0.1131 | [-0.1800, -0.0521] |
| fold | fold_3 | 30 | -0.1352 | [-0.1648, -0.0998] |
| fold | fold_4 | 30 | -0.0233 | [-0.0378, -0.0084] |
| fold | fold_5 | 30 | -0.0636 | [-0.0755, -0.0526] |
| month | 2026-01 | 1 | -0.3280 | not estimated |
| month | 2026-02 | 28 | -0.0950 | [-0.1470, -0.0499] |
| month | 2026-03 | 31 | -0.1140 | [-0.1767, -0.0545] |
| month | 2026-04 | 30 | -0.1352 | [-0.1646, -0.1004] |
| month | 2026-05 | 31 | -0.0252 | [-0.0399, -0.0105] |
| month | 2026-06 | 29 | -0.0630 | [-0.0750, -0.0515] |
| local_decision_band | early_05_10 | 150 | -0.0933 | [-0.1131, -0.0750] |
| local_decision_band | late_15_19 | 150 | -0.0772 | [-0.0978, -0.0572] |
| local_decision_band | mid_10_15 | 150 | -0.0917 | [-0.1137, -0.0711] |
| threshold_region | core_65_79 | 150 | -0.0777 | [-0.0913, -0.0642] |
| threshold_region | high_80_110 | 150 | -0.0114 | [-0.0181, -0.0054] |
| threshold_region | low_40_64 | 150 | 0.0012 | [-0.0026, 0.0058] |

Every fold and local decision band has a date-block interval below zero. The low 40-64 F region has a small positive point estimate but its interval spans zero, so it is non-definitive rather than clearly degraded. Core and high-temperature regions improve. January contains only one held-out date and receives no interval.

## Interpretation

Cross-model disagreement has a positive width coefficient in all five folds, while decision progress has a small negative coefficient in every fold. The model therefore widens when weather models disagree and narrows modestly later in the decision day. Test scales remain well inside the configured 0.75-12 F bounds.

The 50% intervals over-cover, so the distribution is conservative near its center; 90% coverage is close to nominal. This remains a single-station ten-month result and does not authorize production or market claims.

## Verification and claim boundary

A second clean training run reproduced all four artifact hashes exactly. The independent validator refit both model families and reconstructed every dense target, probability, scale, calibration state, bracket invariant, daily score, aggregate score, and bootstrap verdict.

The ACIS daily maximum remains non-authoritative for Kalshi. ASOS maximum-so-far and ACIS labels are not the same measurement operator, so the production absorbing-state rule is intentionally not applied here. Exact settlement-compatible labels and observations are required before historical Kalshi comparison.

## Next action

Use the accepted dense conditional-width method as the candidate architecture while generalizing observation and label normalization to earlier KLAX history and additional V6 stations. Model selection must be repeated on untouched station/date holdouts before freezing the weather model.
