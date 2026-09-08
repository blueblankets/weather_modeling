# V5 versus legacy rolling ridge

## Result

**Numerical verdict: the retained rolling ridge wins. Causal-benchmark verdict: NO-GO because its forecast issue times cannot be verified.**

On 647 exactly matched held-out station-dates across six stations, at the earliest retained V5 decision (05:00 local), V5 conditional-width CRPS was **1.2177°F** versus **0.8229°F** for the probabilized legacy rolling ridge. The V5-minus-ridge difference was **+0.3948°F**, with a station-stratified date-bootstrap 95% interval of **[+0.2843, +0.4989]°F**.

For center accuracy on the same rows, V5 MAE was **1.6056°F** and rolling-ridge MAE was **1.0513°F** (V5 minus ridge **+0.5543°F**).

Negative differences favor V5. This is a matched weather-forecast comparison, not a trading or profitability test.

## Station detail

| Station | Dates | V5 CRPS | Ridge CRPS | Difference | V5 MAE | Ridge MAE |
|---|---:|---:|---:|---:|---:|---:|
| KATL | 88 | 1.4933 | 0.7449 | +0.7484 | 1.9446 | 1.0101 |
| KBOS | 109 | 1.4586 | 0.8563 | +0.6023 | 2.0318 | 1.2329 |
| KDEN | 119 | 1.2733 | 1.1451 | +0.1282 | 1.6571 | 1.3843 |
| KLAX | 148 | 1.1084 | 0.7106 | +0.3979 | 1.3847 | 0.8699 |
| KPHX | 79 | 0.7270 | 0.6375 | +0.0895 | 0.9840 | 0.7092 |
| KSEA | 104 | 1.2456 | 0.8429 | +0.4027 | 1.6314 | 1.1012 |

## Intraday updating diagnostic

When the ridge's one daily distribution is held static across all 36,609 matched intraday decisions, V5 CRPS is **0.9849°F** versus **0.8258°F**, a difference of **+0.1592°F** with 95% interval **[+0.0631, +0.2447]°F**. This secondary result includes V5's advantage from observations arriving through the day and is not an equal-information comparison.

## What was compared

The legacy model is the retained 120-day rolling ridge over GFS, ICON, GEM, ECMWF, and HRRR daily-high inputs. Its point forecast was converted to a logistic temperature distribution using a scale chosen separately for each station and fold from only that fold's earlier calibration dates. The ridge center was never refit, and test labels were not used to choose its width.

## Important limitation

The retained legacy prediction artifact does not bind each daily model input to a point-in-time forecast issue or availability identity. Treat it as a descriptive, potentially optimistic research comparator, not a production-safe causal benchmark.

The repository's upstream backfill program requests the four global-model daily maxima from Open-Meteo's historical archive endpoint by target-date range; it does not request or retain a specific model initialization. A prior project audit separately classifies 100% of the relevant legacy forecast corpus as temporally unverifiable. This does not prove numerical leakage, but it prevents a causal 05:00-as-of claim.

Therefore this result can tell us whether the retained rolling-ridge predictions contain useful forecast information. It cannot certify that the old pipeline could have produced every forecast at 05:00 local without hindsight. A production successor must rebuild these five model inputs with exact issue-time and availability identities.
