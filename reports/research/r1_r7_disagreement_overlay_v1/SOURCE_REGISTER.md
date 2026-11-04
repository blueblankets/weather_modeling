# Source Register

Only previously committed artifacts are used; this experiment performs no external acquisition, refresh, or backfill.

| Input | Frozen identity | Use |
|---|---|---|
| R7 #53 predictions | Commit `ac17457c97db5069acb16c74c2d8aba00fff6a4a`; `reports/research/researcher7_prequential_width_v1/scored/predictions.csv.gz`; 7,453,726 bytes; SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`; 42,657 unique keys | `prequential_location_f`, `candidate_scale_f`, and exact forecast keys only. Candidate labels and score columns are excluded. |
| Corrected market benchmark | Commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`; `reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz`; 16,518,194 bytes; SHA-256 `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`; 31,412 parent rows | Exact quote/completion timestamps, D011 boundaries, normalized midpoint PMF, ACIS-proxy `winner_index`, and exact station/date/time keys. Exact-time filter leaves 10,652 rows. |

The exact-time filter is `match_type=exact_minute`, each selected quote epoch equals `decision_epoch`, and market completion equals `decision_epoch`. Expected support is 9,890 exact #53 matches across 727 station-dates and 138 event dates; 762 unmatched rows are KLAX midpoint fallbacks.

The scorer is `scripts/research/evaluate_r1_r7_disagreement_overlay_v1.py`, 36,501 Git-blob bytes, SHA-256 `f38db0b8bcee5b0ad068be12ccf5e96b5d67a1fa9a25c838bc0aa545f4eb8129`. Its `--preflight-only` mode verifies source identities and computes trigger coverage from existing forecast/market PMFs without loading outcome labels or score fields.

The input-only preflight passed on protocol commit `d71d096d291b8a0505b90ce360d39d5fc9360c3d`; it verified the identities and row counts above, reported `outcome_fields_loaded: false`, and found no fail-closed mismatch. Detailed support and trigger counts are in `COVERAGE_PREFLIGHT.md`. No source collection, refresh, or backfill occurred.
