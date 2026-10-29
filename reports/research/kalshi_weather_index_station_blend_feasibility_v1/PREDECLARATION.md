# Kalshi Weather Index Station Blend: Source Feasibility

Status: **SOURCE FEASIBILITY ONLY — NO MODEL SCORE**

Experiment ID: kalshi_weather_index_station_blend_feasibility_v1

## Hypothesis and value path

The public, minute-resolution Kalshi Weather Index may expose a causally usable
temperature blend that adds information beyond the frozen C1+B weather inputs.
The plausible mechanism is not a new numerical weather prediction: it is a
calibrated average across five nearby ASOS stations, with member-level quality
status, source receipt times, and versioned station offsets. In Boston the
published five-station blend includes KBOS and KBED, which also appear in the
active AWC neighbor graph, and KORH, KOWD, and KTAN, which do not appear in that
graph. Substantial duplication is expected.

The overlap screen removes the trailing 1M product suffix from Weather Index
station IDs to compare against the AWC ICAO graph. This is a name-based
crosswalk; the station-ID suffix mapping is not defined in the API
documentation and remains an explicit uncertainty.

If future source evidence supports it, a separate experiment could test a
city-index level/change and target-airport-minus-index summary against frozen
C1+B. Those are not scored or accepted in this source-feasibility task.

## Frozen source scope

- Cities: greater-boston, puget-sound, and la-coastal.
- Capture window: 2026-10-29 05:00 UTC through 2026-11-13 08:00 UTC. The
  first prospective warm-up day precedes the target fixed-LST event dates.
- Target event dates: 2026-10-30 through 2026-11-12.
- Index polling: one request per city per minute, detailed=true, with a
  five-minute inclusive time overlap.
- Calibration polling: once per city at launch and then at least daily.
- Concurrency: one sequential request stream; retry with bounded backoff.
- Aggregate stored-object cap: 500,000,000 bytes.
- Source: public Kalshi API, no credentials or paid service.

## Causal timing contract

Each response records local request-start and full-response-receipt times,
the request URL and parameters, safe HTTP response headers, response bytes,
SHA-256, and parsed field-presence summaries. The original response body is
preserved byte-for-byte.

For any future feature test, a point is eligible only after its index response
was locally received. A member reading's received_at_ms is retained as a
separate source clock; obs_time_ms is retained when present. Neither a source
receipt timestamp nor a response timestamp will be described as the first
public availability time without separate evidence. Calibration eligibility
must likewise respect published_at_ms and local response receipt. Missing
fields, point gaps, status classes, and null values remain explicit. Status
meanings will not be inferred from names.

## Comparator, outcome, and decision

This task does not access labels, payouts, Kalshi prices, market quotes, or
trade outcomes; it has no model comparator or score. AWC capture overlap will
be checked against its committed frozen station graph and receipt fields
without changing or writing to that active worktree.

Source feasibility passes only if live detailed responses and calibration
timelines are retrievable, raw identities and receipt clocks are preserved,
the collector passes resume/idempotence/corruption checks, and the observed
member and timestamp fields are interpretable enough to justify a separate
predeclared modeling experiment. It fails if access is restricted, the public
response does not expose member-level data, or capture cannot be kept
integrity-checked within the storage/rate limits. A pass does not establish
forecast skill, market value, or tradability.

Any later scoring requires a new experiment ID and committed predeclaration
before scores are opened. That registration must bind unchanged C1+B rows and
folds, exact station/date eligibility, event-date-blocked uncertainty, a
settlement/source gate, a limited feature search, station safeguards, and
explicit market-price/trade-use flags. No candidate is promoted by this task.

## Official source documentation

- [Get Weather Index](https://docs.kalshi.com/api-reference/live-data/get-weather-index)
- [Get Weather Index Calibrations](https://docs.kalshi.com/api-reference/live-data/get-weather-index-calibrations)
