# Source Register

Only previously committed artifacts are used. This experiment performs no
external acquisition, refresh, or backfill.

| Input | Frozen identity | Use |
|---|---|---|
| R7 #53 predictions | Commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`; `reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`; 7,453,726 bytes; SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`; 42,657 unique keys | `prequential_location_f`, `candidate_scale_f`, and exact forecast keys only. Labels and stored scores are excluded. |
| Corrected market benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 parent rows | Exact quote/completion timestamps, D011 boundaries, normalized midpoint PMFs, existing ACIS-proxy `winner_index`, and exact station/date/time keys. The exact-time filter leaves 10,652 rows. |

Expected support is 9,890 exact #53 matches across 727 station-dates and 138
event dates; the 762 unmatched rows are KLAX midpoint fallbacks. The fit and
score use only these frozen identities. The scorer is
`scripts/research/evaluate_r1_r7_station_aware_pool_v1.py`, 44,606 normalized
bytes, SHA-256
`3e37d9a6416f2db14141fc0c2a8f0ddcc421e62854986d89d0c6824c2a072348`.
Its `--preflight-only` mode checks inputs, PMFs, and fit support without loading
winner labels or score fields.

An initial input-only preflight passed on `3591029` before a prescore review
added an exclusive one-score attempt marker. That marker is now part of the
frozen scorer; the input-only preflight must be repeated against this exact
version before any outcome scoring. The earlier attempt loaded no labels or
scores and no collection, refresh, or backfill occurred.
