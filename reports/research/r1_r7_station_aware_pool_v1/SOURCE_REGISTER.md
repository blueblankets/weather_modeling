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
`scripts/research/evaluate_r1_r7_station_aware_pool_v1.py`, 43,482 normalized
bytes, SHA-256
`670d0dc507be29dcd67d658e720813a1afc1a314c085cb5090ee0b7d21c2bfc5`.
Its `--preflight-only` mode checks inputs, PMFs, and fit support without loading
winner labels or score fields.

The input-only preflight passed on protocol commit
`35910290da8d66d57ed97bfa77c502941de145e3`: all frozen identities and row
counts matched, all 9,890 candidate and 10,652 midpoint PMFs validated, and
fit-support coverage matched the registered rule. It reported
`outcome_fields_loaded: false` and `score_fields_loaded: false`. See
`COVERAGE_PREFLIGHT.md`; no collection, refresh, or backfill occurred.
