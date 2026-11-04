# Source Register

Only committed predictions and the frozen local benchmark are used. No new weather, market, or outcome data are collected.

| Input | Frozen identity | Use |
|---|---|---|
| Researcher 6 #55 asymmetric logistic predictions | Commit `92b3c69d7976d076fd79ca1ed082db04746cead1`; `reports/research/researcher6_asymmetric_logistic_v1/scored/predictions.csv.gz`; 2,768,389 bytes; SHA-256 `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46`; 42,657 keys | Frozen B location, base scale, skew, and exact forecast keys. The scorer loads no label, saved score, or realized-error fields. |
| Corrected six-bracket benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 keys; 840 station-dates | Contract boundaries and ACIS-proxy winner outcomes for embargoed fitting and evaluation; corrected C1 and normalized midpoint vectors for evaluation only. |

The key census is frozen at 29,979 exact matches, 1,433 unmatched KLAX benchmark keys using the exact C1 fallback, and 12,678 candidate-only keys. The scorer verifies those counts before fitting or scoring.
