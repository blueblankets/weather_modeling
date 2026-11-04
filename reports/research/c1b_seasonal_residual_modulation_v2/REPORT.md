# C1+B annual-cycle residual modulation v2

Status: **NO ADVANCE**. This was a frozen, retrospective ACIS-proxy
development comparison using existing files only. It used no Kalshi prices,
payouts, or newly collected data.

## Result

The 33-feature seasonal candidate lowered equal-station/date CRPS by
`0.005825°F` relative to the 29-feature C1+B baseline. The synchronous
seven-day block-bootstrap 95% interval was `[-0.010143, -0.001473]°F`, so the
pooled change was below zero. The estimated improvement was about 0.64% of the
baseline CRPS, short of the frozen `0.01°F` minimum effect.

| Metric | C1+B baseline | Seasonal candidate | Candidate minus baseline |
|---|---:|---:|---:|
| Equal-station/date CRPS (°F) | 0.905067 | 0.899241 | -0.005825 |
| Equal-station/date MAE (°F) | 1.325593 | 1.319004 | -0.006589 |
| Empirical central 90% coverage | 0.872817 | 0.873993 | +0.001177 |
| Mean central 90% width (°F) | 5.227859 | 5.215924 | -0.011935 |

The nominal 90% intervals covered fewer than 90% of outcomes in both arms.
The candidate's small coverage increase came with a slightly narrower interval.

| Frozen advance gate | Requirement | Observed | Result |
|---|---|---|---|
| Pooled CRPS effect | At most -0.010000°F | -0.005825°F | Fail |
| Pooled 95% interval upper bound | Below zero | -0.001473°F | Pass |
| Stations with improved point CRPS | At least 6 of 8 | 5 of 8 | Fail |
| No wholly adverse station interval | No station interval entirely above zero | KPHX: [0.000204, 0.011712]°F | Fail |

The pooled signal is therefore insufficient for advancement. The model is not
adopted, and this result does not establish settlement skill or an edge over
Kalshi.

## Station results

Negative deltas favor the candidate. Intervals are synchronous circular
seven-day date-block-bootstrap 95% intervals within each station.

| Station | CRPS delta (°F) | 95% interval (°F) | Point result |
|---|---:|---:|---|
| KATL | -0.013658 | [-0.029576, 0.002958] | Improved |
| KAUS | -0.032729 | [-0.054374, -0.010249] | Improved |
| KBOS | -0.004874 | [-0.009690, -0.000533] | Improved |
| KDEN | +0.003669 | [-0.004815, 0.012102] | Worse |
| KLAX | +0.007412 | [-0.000406, 0.015446] | Worse |
| KMSY | -0.001789 | [-0.005728, 0.002227] | Improved |
| KPHX | +0.006044 | [0.000204, 0.011712] | Worse; interval wholly adverse |
| KSEA | -0.010677 | [-0.022554, 0.000914] | Improved |

## Secondary diagnostics

These subgroup summaries are descriptive diagnostics with no separate
uncertainty adjustment or adoption gate. Each value is the equal mean of the
eight station-level decision-mean CRPS deltas in that subgroup.

| Season | CRPS delta (°F) | Stations improved |
|---|---:|---:|
| DJF | -0.016376 | 7/8 |
| JJA | -0.006758 | 5/8 |
| MAM | -0.000512 | 3/8 |
| SON | -0.001261 | 3/8 |

| Local hour | CRPS delta (°F) | Local hour | CRPS delta (°F) | Local hour | CRPS delta (°F) |
|---:|---:|---:|---:|---:|---:|
| 05 | -0.015736 | 10 | -0.008838 | 15 | +0.001266 |
| 06 | -0.014431 | 11 | -0.012886 | 16 | +0.003556 |
| 07 | -0.010595 | 12 | -0.014798 | 17 | +0.004037 |
| 08 | -0.004650 | 13 | -0.007440 | 18 | +0.001196 |
| 09 | -0.004958 | 14 | +0.000330 | 19 | +0.002028 |

The hourly pattern is more favorable in the morning and slightly adverse from
14:00 onward in this sample. This is an exposed historical subgroup observation,
not evidence for a time-specific rule; no time-specific model was fit.

## Eligibility and feature missingness

The 22 test months cover 2023-01 through 2024-10. Across eight stations, 305,520
physical Stage-1 rows were present in the test partitions and 266,760 met the
frozen core eligibility rule (87.3%). Eligible rows required finite label,
consensus, and running-maximum values plus a declared label availability later
than the decision time. The baseline and candidate used exactly the same
266,760 keys, with 266,760 predictions per arm and no duplicate or unpaired
keys. All 176 station-month folds passed the pre-fit coverage gates. Each
station contributed 575–606 distinct test dates; the smallest station-month
test support was four dates.

Feature missingness below is weighted over eligible test decisions. Missing
feature values followed the frozen V5 training-fold imputation procedure.

| Input feature | Missing rows | Missing fraction |
|---|---:|---:|
| HRRR observation residual | 144,430 | 54.14% |
| HRRR observation-residual innovation | 205,867 | 77.17% |
| GFS observation residual | 11,808 | 4.43% |
| GFS observation-residual innovation | 12,338 | 4.63% |
| Annual sine and cosine | 0 each | 0.00% |
| HRRR residual × annual sine/cosine | 144,430 each | 54.14% |

The label cutoffs constrain target-label availability only. They do not prove
that each historical HRRR observation residual or other feature had been
received by its decision time. Stage-1 and B-sidecar availability assumptions
remain unverified as-of inputs.

## Method and protocol history

The baseline had 29 features: the frozen 25-feature C1 representation plus the
four B-sidecar features. The candidate added only annual sine, annual cosine,
and HRRR observation-residual interactions with each harmonic. Phase used the
station-local Gregorian event date, with 366 days in leap years and 365
otherwise; February 29 used day-of-year 60 in the 366-day cycle.

For each monthly test start `D`, training rows had event date `< D-74 days` and
labels available by local midnight at `D-67`. Calibration used
`[D-67, D-7)` and labels available by local midnight at `D`. The seven-day
calendar gaps were preserved on both sides of calibration. Every arm used the
same station-month rows and the frozen V5 training-only preprocessing,
date-weighted ridge alpha grid, calibration-selected logistic scale grid,
one-degree survival grid, eight-degree residual clip, and operator maximum
floor. The primary comparison averaged within station-event-date and then
equally across stations. Uncertainty used 10,000 synchronous circular
seven-calendar-day resamples with seed `20261103`.

The first registered scope, task #52, covered 2023-01 through 2025-08 with a
30-day calibration block and a 15-date minimum for both calibration and test.
Its no-fit census failed: 53 of 256 station-month folds missed those gates,
including zero eligible test dates for several stations in 2025. No model fit
or score occurred under that v1 protocol. The separate v2 scope shortened the
test period to 2023-01 through 2024-10 and used a fixed 60-day calibration
block. Before the v2 score, all 176 folds passed the 365-training-date,
15-calibration-date, four-test-date, and 500-total-test-date-per-station gates.

## Reproducibility and limits

The scorer and input identities were frozen in commit
`f926733ecaa66527e388bc349d154e9f88c87dd9` before fitting. The preflight read
608 station-month partitions and did not fit or score a model.

| Identity | SHA-256 |
|---|---|
| V2 config | `d16aaf7527aed5942b44df5e991b92fa7000dc3e919025651e27eb8c880d7493` |
| V2 scorer | `e14c3ae1c30335d0159316d9a738b383a91155ccaf1ec4fec73b59a622b4f0eb` |
| Stage-1 panel manifest | `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325` |
| Selected Stage-1 partition inventory | `342d7b719bbb8c697ba62aceb3cd76d78683e381f7ce864fe7f1165adee3a16a` |
| B-sidecar manifest | `d091a7ce37c7f80214270b67c69d4da1f5f313aab84ab769919ed2a5bdcb18e8` |
| B-sidecar data | `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |

All prediction, fold, and metric files matched the scored manifest hashes. The
prediction file contains 266,760 unique keys in each arm; every key is paired.
The result is retrospective, uses an ACIS weather-proxy outcome, and reuses a
historical archive already studied in related work. It contains no Kalshi
quotes, payouts, exact settlement labels, executable prices, or prospective
fills. The seasonal feature set is not promoted and must not be retuned on
these exposed dates.

| Output | SHA-256 |
|---|---|
| No-fit preflight | `7ccdd1d79171466b28bbc7dee5cc2c9bc3151c6abc117141945cc1263e1128c8` |
| Prediction rows | `82c5aab7b974ebb28f428e29c7420cfa02c004f661e38f4f1f0c5a7c4e2dc10f` |
| Fold/model audit | `04f5b2d4e75454be4a663635ac7d899d7195e276cf5e56b287ab420f6185556b` |
| Metrics | `cdac481347a126b3e095cd8a5c6ffecddf67afd900ad3fa99d40307c5c6091a2` |
| Scored manifest | `5a0951a66b4e882c63fcef8ac4189aee8df8b5c43d07db49a217162aa8180fcb` |
