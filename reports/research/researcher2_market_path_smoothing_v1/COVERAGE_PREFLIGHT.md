# Input-only coverage preflight

No winner labels or row-level RPS values were loaded. The preflight used only the hash-pinned benchmark quote keys, timestamps, normalized midpoint PMFs, and contract ladder definitions.

Source: commit 79768185f2a97ed9381e2f9e6b3c033eff791c9a, reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz; 16,518,194 bytes; SHA-256 0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77.

Exact-time population: 10,652 rows, 755 station-dates, all eight stations, 149 calendar dates (2026-01-31 through 2026-06-29). The rule requires match_type=exact_minute, all six selected quote epochs equal decision_epoch, and completion epoch equal decision_epoch.

Eligible prior PMF pairs: 8,089 rows across 562 station-dates; 2,563 rows fall back to the current midpoint. Eligible gaps range 15–30 minutes (median 15); 6,738 pairs have nonzero PMF movement.

| Station | Eligible pair rows | Station-dates |
|---|---:|---:|
| KATL | 834 | 69 |
| KAUS | 488 | 35 |
| KBOS | 666 | 76 |
| KDEN | 1,227 | 85 |
| KLAX | 3,131 | 131 |
| KMSY | 461 | 29 |
| KPHX | 304 | 46 |
| KSEA | 978 | 91 |

The mechanism has usable within-event coverage at all eight stations. This is a coverage preflight only; it provides no evidence that smoothing improves outcomes. No new weather, market, or outcome data were collected.
