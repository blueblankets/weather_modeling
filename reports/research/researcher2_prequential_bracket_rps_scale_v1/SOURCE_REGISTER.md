# Source Register

Only existing committed predictions and a frozen local benchmark are used. No new weather, market, or outcome data are collected.

| Input | Frozen identity | Use |
|---|---|---|
| Researcher 7 #53 OOF predictions | Commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`; `reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`; 7,453,726 bytes; SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`; 42,657 keys | Frozen center, base scale, and exact forecast keys. The scorer does not use `label_f` or saved row-level metrics. |
| Corrected six-bracket benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 keys; 840 station-dates | D011 contract strike boundaries and ACIS-proxy winner outcomes for past-only fitting/evaluation; corrected C1 and normalized midpoint vectors for evaluation only. |

The benchmark key census is frozen at 29,979 exact candidate matches, 1,433 unmatched KLAX rows using C1 fallback, and 12,678 #53 candidate-only keys. The scorer verifies those counts before fitting or scoring.
