# Source Register

Only already committed predictions and the frozen local benchmark are used. No new weather, market, or outcome data are collected.

| Input | Frozen identity | Use |
|---|---|---|
| R6 #55 asymmetric logistic predictions | Commit `92b3c69d7976d076fd79ca1ed082db04746cead1`; `reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz`; 2,768,389 bytes; SHA-256 `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46`; 42,657 rows | Frozen B location, scale, selected skew, and exact forecast keys. The scorer loads no candidate label, score, or realized-error fields. |
| Exact-time corrected benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 parent rows; 10,652 exact-time rows | Quote and completion timestamps, six D011 contract boundaries, current normalized midpoint PMF, ACIS-proxy winner outcomes, and exact station/date/time keys. |

The exact-time filter is fixed at `match_type=exact_minute`, all six selected quote epochs equal to the decision epoch, and market completion equal to the decision epoch. The pre-score key census found 9,890 exact #55 matches and 762 midpoint-only rows, all at KLAX. Candidate rows outside the exact-time benchmark are not used.
