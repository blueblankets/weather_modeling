# Input-Only Coverage Preflight

**Experiment:** `r1_r7_station_aware_pool_v1` (board task #88)  
**Previous protocol commit:** `35910290da8d66d57ed97bfa77c502941de145e3`  
**Current result:** the previous input-only census passed, but a prescore review
added an exclusive one-score attempt guard. Repeat the input-only preflight
against the updated scorer before outcome scoring.

The preflight read only the frozen #53 forecast parameters and keys, exact-time
quote timestamps, market PMFs, and bracket boundaries. The code excluded
`winner_index`, stored midpoint RPS, and candidate score fields. It reported
`outcome_fields_loaded: false` and `score_fields_loaded: false`. No new
observations were collected, refreshed, or backfilled.

## Identity and PMF checks

- R7 #53: 42,657 unique keys, 7,453,726 bytes, SHA-256
  `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`.
- Market benchmark: 31,412 parent rows; 10,652 exact-time rows across 755
  station-dates, 16,518,194 bytes, SHA-256
  `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- Valid PMFs: 9,890 candidate distributions and 10,652 midpoint distributions.
- Match/fallback census: 9,890 exact candidate matches across 727
  station-dates and 138 event dates; 762 midpoint-only KLAX rows.
- All exact-time quotes and market completion timestamps aligned to their
  decision timestamps. No source hash, row count, key, station, PMF, or fallback
  mismatch was found.

## Past-only fit support

The panel spans 139 UTC decision days. The global rule has sufficient past
support on 103 days; 36 days default to midpoint. Support requires at least
1,000 past matched rows, 30 past station-dates, and all eight stations. Rows
enter training only if their quote time is strictly earlier than the decision
UTC day minus seven calendar days.

| Station | Days with at least 20 past station-dates and global support |
|---|---:|
| KATL | 103 |
| KAUS | 82 |
| KBOS | 99 |
| KDEN | 103 |
| KLAX | 103 |
| KMSY | 83 |
| KPHX | 77 |
| KSEA | 103 |

On other globally supported days, the registered rule uses the global weight
for that station. No labels or scores were used to determine these coverage
counts. They do not alter any threshold, support requirement, or gate.
