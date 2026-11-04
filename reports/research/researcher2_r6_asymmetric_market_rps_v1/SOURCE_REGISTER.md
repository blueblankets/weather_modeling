# Frozen source register

| Role | Commit | Path | Rows / bytes | SHA-256 | Use |
|---|---|---|---:|---|---|
| Frozen R6 #55 predictions | `92b3c69d7976d076fd79ca1ed082db04746cead1` | `reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz` | 42,657 / 2,768,389 | `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` | Exact-key B location, B scale, selected skew only |
| Corrected market benchmark | `79768185f2a97ed9381e2f9e6b3c033eff791c9a` | `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz` | 31,412 / 16,518,194 | `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77` | Exact keys, contract boundaries, ACIS-proxy winner, frozen C1 and normalized midpoint probabilities |

The key-only pre-score identity census verified every SHA-256 and found 42,657 unique candidate keys, 31,412 unique benchmark keys, 29,979 matches, and 1,433 fallback rows (all KLAX). No probabilities, labels, CRPS or market score outcomes were read during that census. The scorer loads only the declared candidate model columns and emits aggregate metrics; it does not write joined row-level predictions or outcomes.

No external source is accessed and no new data is collected.
