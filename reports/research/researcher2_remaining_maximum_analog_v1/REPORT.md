# Remaining-maximum analog distribution: exposed development result

**Experiment:** `researcher2_remaining_maximum_analog_v1`  
**Board task:** #87  
**Owner:** Researcher 2  
**Branch:** `codex/researcher2-remaining-maximum-analog-v1`  
**Predeclaration commit:** `0e825d127cf97ac2db8748f1e34c2029d32f1f74`  
**Frozen registry commit:** `0fa2c25`  
**Verdict:** **REJECT** on the exposed development panel.

## Question

Does a conditional empirical distribution of historical remaining-high increments improve the frozen R7 #53 intraday temperature distribution? This was an existing-data weather-only experiment. It did not use Kalshi prices, market probabilities, or trade outcomes, so it cannot establish that the candidate beats the market.

## Method and data

The candidate used the existing fixed-LST Stage-1 panel and the frozen #53 predictions. For each query it selected 50 labeled prior station-dates at the same station and civil-local 15-minute slot, within a circular 45-day season window and strictly before the query date minus seven calendar days. Selection was by nearest difference in `consensus_remaining_max_f - max_temp_so_far_f`. Each selected historical residual (`label_max_temp_f - max_temp_so_far_f`) was added to the current observed maximum to form an empirical terminal-high distribution. Negative increments were retained and the observed maximum was not a hard floor. A DST repeated-slot date could contribute only once, using its closest feature-gap record and later UTC as an exact tie-break. No search or post-score tuning was allowed.

The identical evaluation population contained 42,657 rows, 814 station-dates, all eight stations, and 28 station-fold groups across five overlapping outer folds from 2026-02-03 through 2026-06-29. The panel has 768 hash-verified partitions and 1,332,318 rows. Input-only support was at least 476 feature analogs per query before requiring a finite target label. In the locked run, all rows had 50 usable distinct analog station-dates; there were no fallbacks.

All labels and dates are exposed ACIS-proxy development evidence. Historical label publication time is not certified by the archive; the seven-day event-date embargo is an assumption. The ACIS target is not proven identical to each Kalshi station's settlement observation. The predeclared baseline CRPS reproduction check passed its `1e-6` tolerance. The candidate distribution file was written and hashed before opening #53 test-label and saved-CRPS columns.

## Primary result

Scores are equal-weighted within station-date and then across stations. The 95% interval uses 4,000 paired station-date bootstrap replicates, resampled within station (seed `20261105`).

| Metric | Frozen #53 | Analog candidate | Candidate minus #53 |
|---|---:|---:|---:|
| Mean integer-grid CRPS (°F) | 0.888662 | 0.936726 | **+0.048064** |
| Central-90 coverage | 90.425% | 93.675% | +3.250 pp absolute coverage-error degradation |
| 99th-percentile row CRPS (°F) | 4.902716 | 5.976576 | +1.073860 |

The paired station-date 95% interval for CRPS change was `[+0.017447, +0.078808]`°F. Only 3 of 8 station means improved, and the worst station worsened by `+0.149031`°F. The practical improvement threshold was `-0.005`°F, so every advance gate failed. The interval is wholly positive, supporting rejection on this panel rather than an inconclusive label.

## Station results

| Station | Station-dates | #53 CRPS | Candidate CRPS | Delta (°F) |
|---|---:|---:|---:|---:|
| KATL | 90 | 1.009104 | 0.928236 | -0.080867 |
| KAUS | 60 | 0.952891 | 0.915001 | -0.037890 |
| KBOS | 120 | 1.072524 | 1.181178 | +0.108654 |
| KDEN | 120 | 0.935004 | 1.070149 | +0.135146 |
| KLAX | 124 | 0.874607 | 0.964386 | +0.089779 |
| KMSY | 90 | 0.757653 | 0.906684 | +0.149031 |
| KPHX | 90 | 0.647405 | 0.623823 | -0.023582 |
| KSEA | 120 | 0.860112 | 0.904354 | +0.044242 |

## Time and month breakdown

| Local decision band | Rows | Delta CRPS (°F) |
|---|---:|---:|
| 05–09 | 14,978 | +0.133394 |
| 10–14 | 14,939 | +0.070044 |
| 15–19 | 12,740 | -0.044433 |

| Event month | Rows | Delta CRPS (°F) |
|---|---:|---:|
| 2026-02 | 3,702 | +0.017773 |
| 2026-03 | 11,631 | +0.039348 |
| 2026-04 | 8,751 | +0.120235 |
| 2026-05 | 12,617 | +0.034007 |
| 2026-06 | 5,956 | +0.086288 |

Late-day improvement does not rescue the candidate: it is a post-score subgroup in this exposed evaluation and cannot be used to create a time-gated variant here. The overall and early/midday losses, overcoverage, and p99 tail degradation are materially unfavorable.

## Interpretation and decision

The fixed nearest-neighbor representation did not improve the full distribution on the declared scope. It is rejected; do not retune K, season radius, local-time grouping, tie rules, or time bands against these dates. The late-day subgroup is diagnostic only. The result does not change the canonical model and supplies no market-RPS or execution evidence.

The proposed information was the historical residual distribution conditional on current maximum and remaining-high consensus. It was available in the existing panel under the declared date cutoff, but archive publication timing remains unverified. Even a successful weather CRPS result would have required a separately frozen Kalshi bracket translation and fresh confirmation; this candidate failed before that step.

## Reproducibility artifacts

| Artifact | SHA-256 |
|---|---|
| Pre-score registry used by scorer | `9192db75dc3401814d24f3481f7f381897b94b8885d4bfd20d55e257eb97d798` |
| Candidate distribution predictions (`CANDIDATE_PREDICTIONS.csv.gz`) | `7663f1170204cd188cc3e4b4255f20c340b9fa6298b0f7a8ddac89f3c60f60c6` |
| Scored predictions (`predictions.csv.gz`) | `33b59624017bd7cd929adc3b9904c932c803afc7576f147b1dbb3f2b008f0538` |
| Metrics (`metrics.json`) | `7435e1cae8cd43f87a28f86df34f8146032c723e746af461b7565e3a186d357b` |
| Scorer | `c2f688e39cd1de2376218d793265aba40a39945a553264854e87ca6fda27a8c0` |
| Input-only preflight | `d92c23b56d0943c8b88d2d396a4043d641276cf16649d96975c8bc51233bed17` |

No test suite was added or run. The scorer was syntax-parsed, its frozen input identities were checked before scoring without opening outcomes, and the one predeclared evaluation completed. No new data was collected.
