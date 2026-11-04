# Source Register

Only previously committed artifacts are used. This experiment performs no external acquisition, refresh, or backfill.

| Input | Frozen identity | Use |
|---|---|---|
| R7 #53 predictions | Commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`; `reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`; 7,453,726 bytes; SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`; 42,657 unique keys | `prequential_location_f`, `candidate_scale_f`, and exact forecast keys only. Label and stored score fields are excluded. |
| Corrected market benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 parent rows | Exact quote/completion timestamps, six D011 boundaries, normalized midpoint PMF, ACIS-proxy `winner_index`, and exact station/date/time keys. The exact-time filter leaves 10,652 rows. |

The frozen exact-time filter is `match_type=exact_minute`, all six selected quote epochs equal `decision_epoch`, and market completion equals `decision_epoch`. Expected key-only match support is 9,890 #53 rows and 762 midpoint-only KLAX rows, across 727 matched station-dates and 138 event dates. No forecast probability, midpoint probability, winner, or score is needed for the pre-score coverage census.

The committed key-only census is recorded in [`COVERAGE_PREFLIGHT.md`](COVERAGE_PREFLIGHT.md). It passed with the expected identities and counts and loaded no outcome, forecast probability, midpoint probability, or RPS fields.

The scorer is `scripts/research/evaluate_r1_r7_prequential_market_weather_pool_v1.py`, 37,401 Git-blob bytes, SHA-256 `67ce8dd4c657c913522a6997ee1720bb5411debba65ecba06fb0b17c35ac78a7`. Its `--preflight-only` mode reads input identities, keys, and quote timestamps only; it does not load labels, midpoint probability values, or score fields. The scorer normalizes Windows CRLF line endings when checking its committed identity.
