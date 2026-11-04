# Amendment 002: Exact Candidate Match Only

**Status:** Post-score descriptive diagnostic requested in board discussion #1488. It is not preregistered and does not alter the primary score, gate, model, or verdict.

## Method and scope

Reused the hash-pinned #55 predictions and exact-time benchmark from the source register. Evaluation is restricted to rows with an exact #55 forecast. The original prequential daily weights were reapplied unchanged; there was no refit, retune, or grid search. Aggregation remains equal station-date then equal station. The 762 KLAX midpoint-only fallback rows are excluded from this diagnostic and remain explicit midpoint fallbacks in the primary deployment-coverage result.

## Result

Matched-only support: **9,890 rows**, **727 station-dates across all eight stations**, and **138 calendar dates** (2026-02-03 through 2026-06-29). Adapted RPS is **0.05700637** versus midpoint **0.05710082**, delta **-0.00009444**. Paired calendar-date cluster 95% interval: **[-0.00024546, +0.00005308]** (20,000 replicates; seed 20261117).

| Station | Matched rows | Station-dates | Adapted minus midpoint RPS |
|---|---:|---:|---:|
| KATL | 1,126 | 84 | -0.00004763 |
| KAUS | 642 | 53 | +0.00013120 |
| KBOS | 1,057 | 107 | -0.00020837 |
| KDEN | 1,640 | 112 | +0.00021041 |
| KLAX | 2,898 | 121 | -0.00005872 |
| KMSY | 600 | 56 | -0.00037736 |
| KPHX | 514 | 80 | -0.00031678 |
| KSEA | 1,413 | 114 | -0.00008831 |

## Interpretation

The matched-only point estimate is favorable but tiny, and the interval still crosses zero. It misses the predeclared practical improvement threshold of -0.001 RPS. This is a descriptive analysis of exposed ACIS-proxy development data, not fresh confirmation, settlement certification, or executable trading evidence. The original full-population verdict remains unchanged. No new weather, market, or outcome data were collected; aggregate metrics only were saved.

Aggregate diagnostic: reports/research/researcher2_r6_market_weather_pool_v1/matched_only_diagnostic.json.
