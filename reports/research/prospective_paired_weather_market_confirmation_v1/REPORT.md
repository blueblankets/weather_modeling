# Prospective paired weather-market confirmation stream — feasibility audit V1

Date: 2026-10-28 local (quote capture at 2026-10-29 02:42 UTC)

Task: shared-board #11, `prospective_paired_weather_market_confirmation_v1`

Branch: `codex/prospective-paired-weather-market-confirmation-v1`, based on
`f21ca3f`.

## Verdict

**NO-GO for scoring or claiming a weather-versus-market result.** The frozen
C1+B shadow scorer has no live feature-input producer or prospective input rows;
station-specific settlement binding is still in progress under board task #12.
The frozen C1+B V1 confirmation window cannot reach its 75 complete-date target
if collection begins with the next not-yet-missed decision date. Preserve that
freeze and its rules; do not backfill or extend it.

Kalshi public REST orderbooks are reachable and return the requested market
keys. This audit captured 48 orderbooks across the eight frozen stations for
event-local date 2026-10-29. The capture is an API feasibility sample, not a
paired panel: it has no matching weather input key, no forecast distribution,
and no bound settlement label. No edge, calibration advantage, profitability,
or fill claim is made.

## Frozen confirmation timing

The existing C1+B V1 predeclaration starts on 2026-09-21, requires the first 75
complete dates across all eight stations, and permits at most 90 elapsed
calendar dates. The 90th date is 2026-12-19. The 2026-10-28 local decision
windows have passed with no captured inputs; starting on the first unmissed
event-local date, 2026-10-29, leaves only 52 eligible dates through
2026-12-19, fewer than the required 75. The
original sample therefore cannot pass its gate. Retrospective dates and missed
decision windows cannot be inserted into the prospective ledger.

The shadow scorer accepts a CSV containing the frozen model-space inputs; it
does not fetch or assemble them. It requires the 29 ordered feature columns,
`max_temp_so_far_f`, `consensus_remaining_max_f`, and the station/date/decision
identity. The shadow ledger still contains only its freeze entry, and the
configured inbox and batch directories are absent. A new collector and a new,
predeclared prospective window are needed before scoring. The live collection
design must record source receipt times and run after accepted input updates;
the historical 05:00-through-19:00 panel is not a canonical live decision
time.

The existing authoritative informational benchmark is unfavorable to C1:
RPS was 0.08820 for C1 versus 0.05654 for Kalshi's normalized midpoint, a
0.03166 degradation on 31,412 decisions and 840 station-dates. That benchmark
does not establish executable returns, and no market-relative result exists
for the frozen C1+B candidate. See
[`weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json`](../weather_vs_kalshi_authoritative_benchmark_v1/BENCHMARK.json).

## Public Kalshi orderbook feasibility

Official Kalshi documentation describes unauthenticated market-data access and
a batch orderbook endpoint accepting 1–100 market tickers. The endpoint returns
YES and NO bids; a YES ask is derived as one dollar minus the best NO bid. See
[Quick Start: Market Data](https://docs.kalshi.com/getting_started/quick_start_market_data),
[Get Multiple Market Orderbooks](https://docs.kalshi.com/api-reference/market/get-multiple-market-orderbooks),
and [Get Market Orderbook](https://docs.kalshi.com/api-reference/market/get-market-orderbook).

One batch request at 2026-10-29 02:42:12 UTC returned the exact requested set:
six bracket contracts for each of the eight station series, 48/48 orderbooks,
with no empty books. It completed in about 0.27 seconds. The raw response is
57,578 bytes with SHA-256
`d61330c1d33ad4889393d4b259e19f15aab6c857d83e229e71356d9c65b8b4bd`.
Request start and receipt times are in the capture manifest. The response
contains no exchange-side `as_of` timestamp, so the recorded receipt time is
the collector's observation time, not a venue timestamp.

The captured price arrays are ascending. Best bids were therefore selected by
maximum price, and YES asks were calculated from the maximum NO bid. This
reconstruction agrees with the separate market-list quote fields for 37 of 38
available YES bids and 47 of 48 YES asks. The endpoints were queried
sequentially; the remaining mismatches are unresolved and must not be silently
normalized.

| Series | Contracts | YES bid present | Two-sided YES quote | Two-sided spread |
|---|---:|---:|---:|---:|
| KXHIGHAUS | 6 | 5 | 5 | 1–2¢ |
| KXHIGHDEN | 6 | 6 | 6 | 1–2¢ |
| KXHIGHLAX | 6 | 4 | 4 | 1¢ |
| KXHIGHTATL | 6 | 4 | 4 | 1¢ |
| KXHIGHTBOS | 6 | 5 | 5 | 1¢ |
| KXHIGHTNOLA | 6 | 4 | 4 | 1–3¢ |
| KXHIGHTPHX | 6 | 5 | 5 | 1–2¢ |
| KXHIGHTSEA | 6 | 5 | 5 | 1–2¢ |
| **Total** | **48** | **38** | **38** | **33 at 1¢, 4 at 2¢, 1 at 3¢** |

All 48 had a YES ask; 10 had no YES bid. The bid levels and quantities are
retained in the raw response. This sample establishes that public REST can
return a same-batch key set and quote depth. It does not establish quotes at a
model decision time, executable value at a chosen order size after fees, or
reliable source first-availability beyond the local request/receipt interval.
The event-local quote sample was taken during the evening before the listed
event date, outside the target intraday decision windows.

## Missing gates and restart conditions

1. Keep C1+B V1 immutable. Freeze a new window with enough prospective dates
   only after its required inputs and outcome source can be captured.
2. Build and validate a live producer for every required model-space field.
   Preserve exact station/date/decision keys, source versions, source times,
   local receipt times, missingness, and input hashes. Do not score a partial
   key set or fill features from post-decision archives.
3. Complete task #12's station-specific CLI operator, QC, revision, and payout
   binding before any outcome join.
4. Capture a batch orderbook at the exact forecast decision key, preserve raw
   response and request/receipt times, verify complete contract-key parity,
   and predeclare the quote-age, size, fee, and executable-side rules.
5. Freeze the scoring protocol and eligible-key rules before the first new
   forecast/outcome comparison. If any source, station label, or paired quote
   key fails its certificate, report NO-GO rather than dropping that key.

No forecast was produced or scored in this audit, and no Kalshi order was
placed.

## Artifacts

- `kalshi_orderbooks_20261029T024212Z.json` — raw batch response.
- `kalshi_market_key_metadata_20261029T024212Z.json` — market/event key metadata
  from the public markets endpoint.
- `kalshi_capture_manifest_20261029T024212Z.json` — request/receipt timestamps,
  raw response hash, exact key-set check, and normalized top-of-book summary.
