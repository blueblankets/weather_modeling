# Causal exact-minute market prior plus frozen C1 update V1

Verdict: **INCONCLUSIVE on the pinned benchmark labels**

**Eligibility correction (2026-10-29):** post-score review found that the required
settlement-source/version gate was not completed before this run. The numeric
verdict describes the scorer's gates against the saved benchmark labels only;
project status for contract-market interpretation is **NO_SCORE**. See
`LINEAGE_REVIEW_ADDENDUM.md`. This exposed historical diagnostic is not a
contract-aligned market result or trading result.

## Population and identities

- Exact-minute decisions: 10,652
- Station-dates / stations: 755 / 8
- Event dates: 2026-01-31 through 2026-06-29
- Input SHA-256: `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`
- Candidate code commit: `ada3ad45b986f66044a65d292d0c3f34f552beb4`

## Forward test results

| Model | RPS | Mean entropy | Mean probability on winner | Top-bracket accuracy |
|---|---:|---:|---:|---:|
| Market midpoint | 0.056324 | 0.9138 | 0.5264 | 0.6641 |
| Frozen C1 | 0.079549 | 1.1254 | 0.3973 | 0.5361 |
| Market + C1 pool | 0.056358 | 0.9212 | 0.5248 | 0.6636 |

Candidate minus market RPS: **+0.000034**, calendar-date bootstrap 95% interval [-0.000074, +0.000149].

### Block weights

| Block | Test date range | Training dates | Lambda | Test rows | Candidate minus market RPS |
|---:|---|---:|---:|---:|---:|
| 1 | 2026-04-16–2026-04-30 | 68 | 0.00 | 472 | +0.000000 |
| 2 | 2026-05-01–2026-05-15 | 83 | 0.00 | 697 | +0.000000 |
| 3 | 2026-05-16–2026-05-30 | 98 | 0.00 | 533 | +0.000000 |
| 4 | 2026-05-31–2026-06-14 | 113 | 0.05 | 520 | +0.000317 |
| 5 | 2026-06-15–2026-06-29 | 128 | 0.05 | 194 | +0.000067 |

### Station safeguards

| Station | Candidate minus market RPS | 95% date-bootstrap interval | Station-dates |
|---|---:|---:|---:|
| KATL | -0.000030 | [-0.000328, +0.000215] | 40 |
| KAUS | -0.000002 | [-0.000395, +0.000388] | 33 |
| KBOS | +0.000104 | [-0.000194, +0.000414] | 63 |
| KDEN | -0.000077 | [-0.000353, +0.000190] | 56 |
| KLAX | +0.000131 | [-0.000187, +0.000450] | 75 |
| KMSY | +0.000071 | [+0.000000, +0.000239] | 28 |
| KPHX | +0.000019 | [-0.000332, +0.000311] | 51 |
| KSEA | +0.000059 | [-0.000137, +0.000258] | 62 |

### Frozen time and winner-type slices

| Slice | Rows | Station-dates | Candidate minus market RPS |
|---|---:|---:|---:|
| 08_to_10 | 376 | 185 | +0.000073 |
| 10_to_12 | 341 | 195 | -0.000066 |
| 12_to_14 | 378 | 214 | +0.000090 |
| 14_or_later | 722 | 271 | -0.000013 |
| before_08 | 599 | 215 | +0.000052 |
| interior winners | 2,015 | 340 | +0.000059 |
| tail winners | 401 | 68 | -0.000001 |

### Gates

- FAIL: `pooled_ci95_upper_below_zero`
- PASS: `no_station_ci95_entirely_above_zero`
- PASS: `no_station_point_degradation_above_0_005`
- PASS: `tail_point_degradation_at_most_0_005`
- FAIL: `positive_lambda_in_at_least_four_blocks`

## Limitations

These historical dates have appeared in earlier benchmark and root-cause work, so this is development evidence and cannot confirm or promote a model. The weather PMFs inherit the 30-minute lag assumption; historical LAV first-receipt timing is not certified. Midpoint probabilities do not establish executable value, fills, or profit. Row-level predictions and labels are not included.
