# Source Register

| Input | Frozen identity | Use |
|---|---|---|
| Corrected exact-time benchmark | Commit 79768185f2a97ed9381e2f9e6b3c033eff791c9a; reports/research/weather_vs_kalshi_root_cause_audit_v1/decomposition_rows.csv.gz; 16,518,194 bytes; SHA-256 0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77; 31,412 parent rows | Current normalized midpoint PMFs, six contract ladder boundaries, quote/completion epochs, exact station/date/time keys, and ACIS-proxy winner_index used only by the locked scorer. |
| Derived exact-time subset | Same immutable benchmark bytes; 10,652 rows, 755 station-dates, eight stations, 149 calendar dates; 2026-01-31 through 2026-06-29 | Filter: match_type=exact_minute; each of six selected_quote_epochs equals decision_epoch; market_completion_epoch equals decision_epoch. |
| Derived prior-PMF feature | Same immutable benchmark bytes; computed in memory from preceding exact-time row within station/event date | Eligible only when the previous decision is strictly earlier and 15–30 minutes before, and all six bracket type/floor/cap fields exactly match. No other data source is used. |

## Key and coverage contract

The unique join/evaluation key is (station, event_local_date, decision_time_utc). The committed benchmark has 31,412 unique keys; the exact-time subset has 10,652 unique keys and all eight stations.

The input-only preflight found 8,089 eligible prior-PMF pairs across 562 station-dates. The other 2,563 exact-time rows fall back to their current midpoint. There are 6,738 eligible rows with nonzero PMF movement. All counts are independently recomputed by the frozen scorer and fail closed on mismatch.

## Availability and limits

The previous quote snapshot is earlier than the current decision and has its own exact quote timestamps in the source artifact. This establishes ordering within the stored benchmark, not the real-time availability of the historical data feed to a trader. The winner_index is an ACIS proxy and the midpoint vector is informational; this experiment makes no settlement-lineage, executable-price, fee, fill, or profit claim.

No new weather, market, or outcome data were collected.
