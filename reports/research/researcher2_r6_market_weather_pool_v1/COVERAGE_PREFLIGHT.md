# Input-only Coverage Preflight

**Task:** #83  
**Status:** Completed before outcome scoring and before protocol commit.  
**Inputs read:** three-key identities and local-time band from the benchmark; quote/completion epochs and match type; three-key identities and saved `selected_skew` from #55. No outcome label, market probability value, candidate bracket probability, score, or realized error was read.

## Frozen scope and alignment

- Benchmark SHA-256: `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- Candidate SHA-256: `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46`.
- Exact-time rows after `match_type`, six-quote epoch, and market-completion epoch checks: **10,652**.
- Station-dates: **755**; date range: **2026-01-31 through 2026-06-29**.
- All eight target stations and all five local-time bands are represented.
- #55 exact matches: **9,890**; midpoint-only rows: **762**, all **KLAX**.
- All seven frozen `selected_skew` values appear across the matched rows, but skew representation varies sharply by station. No station-specific fitting is proposed.

## Rows by station

| Station | Exact-time rows | #55 matches | Midpoint-only |
|---|---:|---:|---:|
| KATL | 1,126 | 1,126 | 0 |
| KAUS | 642 | 642 | 0 |
| KBOS | 1,057 | 1,057 | 0 |
| KDEN | 1,640 | 1,640 | 0 |
| KLAX | 3,660 | 2,898 | 762 |
| KMSY | 600 | 600 | 0 |
| KPHX | 514 | 514 | 0 |
| KSEA | 1,413 | 1,413 | 0 |

## Seasonal and decision-time coverage

| Month | Rows |
|---|---:|
| 2026-01 | 50 |
| 2026-02 | 1,817 |
| 2026-03 | 5,338 |
| 2026-04 | 1,503 |
| 2026-05 | 1,243 |
| 2026-06 | 701 |

| Local-time band | Rows |
|---|---:|
| Before 08 | 2,589 |
| 08 to 10 | 1,596 |
| 10 to 12 | 1,503 |
| 12 to 14 | 1,434 |
| 14 or later | 3,530 |

This is an imbalanced January–June panel, with March providing half of the exact-time rows. It supports only the frozen retrospective scope; it does not represent a full year or future seasons. The saved skew grid serves as the pre-existing model-regime coverage check, not an independent weather-regime classification.
