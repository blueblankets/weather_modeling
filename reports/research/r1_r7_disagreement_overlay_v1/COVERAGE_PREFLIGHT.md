# Input-Only Coverage Preflight

**Experiment:** `r1_r7_disagreement_overlay_v1` (board task #86)  
**Protocol commit:** `d71d096d291b8a0505b90ce360d39d5fc9360c3d`  
**Result:** PASS; safe to proceed to the single preregistered score.

The preflight used only the frozen forecast parameters, quote timestamps, market
probability mass functions, bracket boundaries, and keys already committed in
the source register. It did not load winner labels, stored scores, or any new
observations. No collection, refresh, or backfill was performed.

## Identity and support checks

- R7 #53: 42,657 rows and unique keys; 7,453,726 bytes; SHA-256
  `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`.
- Market benchmark: 31,412 parent rows; 10,652 exact-time rows spanning 755
  station-dates; 16,518,194 bytes; SHA-256
  `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- Exact candidate matches: 9,890 rows across 727 station-dates and 138 event
  dates. Midpoint-only fallback: 762 KLAX rows.
- Threshold support: 103 of 139 UTC days eligible; 36 default to no trigger.
  Eligible days meet all three frozen requirements: at least 1,000 past rows,
  30 station-dates, and all eight stations. The threshold uses only rows strictly
  earlier than the UTC day minus seven calendar days.
- Triggered: 313 of 9,890 matched rows (3.1648%), spanning 122 of 727 matched
  station-dates. The fixed threshold median is 0.545462 (range 0.540697 to
  0.550360).

## Trigger coverage

| Station | Matched rows | Triggered | Trigger rate |
|---|---:|---:|---:|
| KATL | 1,126 | 12 | 1.07% |
| KAUS | 642 | 15 | 2.34% |
| KBOS | 1,057 | 55 | 5.20% |
| KDEN | 1,640 | 29 | 1.77% |
| KLAX | 2,898 | 161 | 5.56% |
| KMSY | 600 | 5 | 0.83% |
| KPHX | 514 | 13 | 2.53% |
| KSEA | 1,413 | 23 | 1.63% |

| Local-time band | Matched rows | Triggered | Trigger rate |
|---|---:|---:|---:|
| Before 08 | 2,387 | 35 | 1.47% |
| 08–10 | 1,464 | 42 | 2.87% |
| 10–12 | 1,363 | 39 | 2.86% |
| 12–14 | 1,338 | 57 | 4.26% |
| 14 or later | 3,338 | 140 | 4.19% |

| Event month | Matched rows | Triggered | Trigger rate |
|---|---:|---:|---:|
| 2026-02 | 1,458 | 0 | 0.00% |
| 2026-03 | 5,179 | 74 | 1.43% |
| 2026-04 | 1,370 | 135 | 9.85% |
| 2026-05 | 1,205 | 65 | 5.39% |
| 2026-06 | 678 | 39 | 5.75% |

Coverage is uneven by station and month, especially KLAX and April. These are
reported as fixed-rule diagnostics; they do not change the registered threshold,
support requirements, or score gates.
