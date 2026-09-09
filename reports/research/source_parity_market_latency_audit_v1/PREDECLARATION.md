# Source parity / market latency audit v1 — frozen predeclaration

Frozen: 2026-09-09 UTC

This document is committed before the new audit collects or compares enough
live/archive overlap to form a source-admission conclusion. Its thresholds and
sample rules must not be relaxed after mismatches are observed.

## 1. Independent gates

The audit evaluates three distinct questions and never collapses them into a
single PASS:

1. **Scientific parity** — do live/current and historical/archive paths encode
   the same scientific LAV records at matching keys?
2. **Historical timing** — is original historical first receipt certified well
   enough to reproduce causal as-of selection?
3. **Market lead** — when the production-shaped record is ready, is there still
   an executable Kalshi state before observable repricing?

Scientific parity can pass while historical timing remains uncertified. A source
can be useful for fair-value research while failing or remaining unmeasured on
market lead.

## 2. LAV source identity

- family: `noaa_lamp_lav`;
- product: `gfs_lamp_station_alphanumeric_guidance`;
- historical host: `lamp.mdl.nws.noaa.gov`;
- historical pattern:
  `https://lamp.mdl.nws.noaa.gov/lamp/Data/archives/lmp_lavtxt.YYYYMM.HH30z.gz`;
- live/current root:
  `https://nomads.ncep.noaa.gov/pub/data/nccf/com/lmp/prod`;
- live/current standard file pattern: `lmp.tHH30z.lavtxt.ascii`;
- canonical variable: `temperature_2m`, source field `TMP`, unit `degF`;
- canonical station set: the exact 20 entries in
  `configs/intraday_data_foundation_v1_stations.txt`.

The historical frozen plan identity is
`b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`.

## 3. Hypotheses

### H-A: LAV scientific parity

For identical product/station/model-initialization/valid-time/variable/level/lead
keys, normalized live/current LAV records and the later historical archive
records are equal at LAV's published precision, including missingness.

### H-B: LAV revision behavior

A logical live LAV identity either remains byte/scientifically stable or any
later content change is explicitly detectable and does not silently replace the
first-seen payload in the audit ledger.

### H-C: historical timing

Archive metadata alone is insufficient to certify historical first receipt.
Historical timing remains `HISTORICAL_TIMING_UNCERTIFIED` unless independent
evidence establishes original operational availability for the sampled records.

### H-D: market lead

A market-lead claim is allowed only if synchronized order-book/trade data show
that production-shaped LAV information is feature-ready before an executable
Kalshi state has repriced, under the criteria below.

### H-M: MADIS parity feasibility

MADIS may enter a causal backtest only if an exact live product can be mapped to
an exact historical representation with compatible network/station identity,
variables, QC state, precision, duplicate/correction semantics, and qualified
availability. Similar-looking feeds are not accepted as substitutes.

## 4. LAV logical matching key

Normalized scientific comparison uses the full key:

```text
source_product
station
model_initialization_utc
valid_time_utc
variable = temperature_2m
level = 2m
forecast_lead_minutes
```

Row order is never a key. Archive packaging filename and compression are lineage,
not scientific keys.

## 5. Precision and equality rules

- Initialization and valid timestamps must match exactly after UTC
  normalization.
- Forecast lead minutes must match exactly.
- Station and product identity must match exactly.
- `TMP` values are compared exactly after the production fixed-width decoder.
  No numeric tolerance is permitted beyond the value actually published by LAV.
- Missingness must match exactly.
- The source missing sentinel `999` maps to null. `99` remains a valid Fahrenheit
  value.
- Packaging/header/order/compression differences are not scientific mismatches
  when the normalized keyed records are exactly equal.
- A source value outside configured physical bounds is not silently clipped. It
  must be an exact known anomaly or a hard parser/material mismatch.

## 6. Mismatch classes

Every mismatch is assigned exactly one primary class:

1. `PACKAGING_ONLY`
2. `DETERMINISTIC_FORMAT_OR_PARSER`
3. `PUBLISHED_PRECISION`
4. `MISSINGNESS`
5. `TIMING_OR_IDENTITY`
6. `LATER_CORRECTION_OR_REVISION`
7. `DIFFERENT_UNDERLYING_PRODUCT`
8. `UNEXPLAINED_MATERIAL`

Counts are reported at logical-cycle, station-run and keyed-value level. Material
mismatches additionally report whether they can alter selected run, engineered
feature, row eligibility, or a future model input.

## 7. LAV parity sample rules

### Bounded smoke

The initial smoke may retain currently available standard bulletins and compare
them with a current-month archive counterpart if one exists. A file already
available on the first poll is marked `left_censored=true` for timing. Such a
sample can test scientific-format compatibility but cannot establish publication
latency.

### `PARITY_PASS_PROVISIONAL` minimum

Provisional parity requires all of the following, without post-hoc sample
dropping:

- at least 12 live/current logical cycles;
- at least 3 UTC calendar dates;
- at least 4 distinct UTC cycle hours;
- all 20 canonical stations represented in every accepted complete cycle;
- all published standard horizons compared at every matching station/cycle;
- zero unexplained material mismatches;
- deterministic mismatch handling, if any, proven by focused tests;
- one bounded regression exercising a known historical anomaly or explicit
  whole-model-date gap so anomaly/missingness classification is not merely
  theoretical.

Timing may be left-censored in this provisional scientific-parity designation.
Long-run revisions and historical first receipt may remain incomplete, as the
verdict name explicitly states.

### `PARITY_PASS` minimum

Final parity additionally requires:

- at least 24 genuinely first-seen live cycles whose pre-availability polling
  proves the initial transition from unavailable to available;
- at least 7 UTC calendar dates and 8 distinct UTC cycle hours;
- later historical/archive representations of those same cycles after archive
  rollover/finalization;
- all 20 stations and all matching horizons;
- revision checks under the same logical identity;
- zero unexplained material mismatches and a documented disposition of every
  correction/revision.

If the provisional minimum is not met, the audit does **not** emit a parity PASS;
it reports `PARITY_EVIDENCE_INCOMPLETE` as a non-admission state rather than
weakening the threshold. `PARITY_FAIL_REPAIRABLE` is reserved for a proven,
deterministically reconstructable path difference. `PARITY_FAIL` is reserved for
a material non-reconstructable scientific difference.

## 8. Live receipt timing definitions

For each logical cycle, the append-only ledger records:

- `expected_identity`;
- `first_poll_time_utc`;
- every relevant HTTP response/status and response identity;
- `first_observed_available_time_utc`;
- `download_started_time_utc` and `download_complete_time_utc`;
- raw byte length and SHA-256;
- `parse_complete_time_utc`;
- `feature_ready_time_utc`;
- parsed model initialization and valid-time range;
- parser program SHA-256 and git commit;
- local wall-clock timestamp plus a monotonic-clock elapsed value;
- retry/interruption history;
- every later content version under the same logical identity.

`feature_ready_time_utc` is the time after the retained payload has been fully
downloaded, parsed with the audit's production-equivalent LAV decoder, and passed
required station/horizon validation. It can never precede raw receipt.

If the first poll is already HTTP 200, first availability is left-censored and
that event is excluded from empirical publication-latency quantiles.

Prospective polling, when used, targets only the next expected logical file at a
30-second interval, with one concurrent source request and a maximum 60-minute
bounded watch. This audit does not increase polling frequency after seeing a
result.

## 9. Historical timing and sensitivity rules

Historical archive `Last-Modified` is never interpreted as original first
receipt.

If at least 20 uncensored live events exist, empirical latency is summarized with
median, p90, p95, maximum and sample count. A conservative causal simulation uses
`p95 + 120 seconds` as the primary measured delay. The 120-second safety margin
is frozen here and is not chosen from model outcomes.

If fewer than 20 uncensored events exist, no stable historical latency
distribution is claimed. The audit instead reports a stress grid of fixed delays
after parsed model initialization:

```text
15 minutes
30 minutes
45 minutes
60 minutes
```

For the current 57-point 05:00–19:00 civil-local research surface, the audit
reports how often these defensible delays select a different latest LAV cycle and
how often they change source eligibility. This is a source-surface sensitivity
only; no weather model is fit or scored.

A present-day live latency distribution cannot prove that 2018–2026 latency was
identical. That limitation remains explicit even if scientific parity passes.

## 10. Market data admissibility

An event is market-timing-usable only if the same time window has contemporaneous
records containing:

- contract/market identity;
- best executable bid and ask;
- depth at the displayed executable prices when available from the feed;
- trades;
- event ordering or sequence numbers sufficient to establish order;
- local capture/receipt timestamp;
- exchange event timestamp when provided;
- market status/trading availability;
- exact applicable fee schedule or fee calculation context.

One-minute candles, midpoint-only series, daily summaries, and later reconstructed
books are inadmissible for `MARKET_LEAD_PASS`/`FAIL`.

If the repository lacks synchronized admissible data for the source-arrival
events, the verdict is exactly `MARKET_TIMING_UNMEASURED`; candles are not used as
a substitute.

## 11. Market response windows and lead criteria

For each usable source event the frozen windows are:

- 0–1 minute after `feature_ready_time_utc`;
- 1–5 minutes;
- 5–15 minutes.

The last executable state at or before feature readiness is retained. The first
subsequent top-of-book or trade-state change is retained without claiming LAV
caused it.

`MARKET_LEAD_PASS` requires at least 20 usable first-seen source events spanning
at least 3 UTC dates, with continuous synchronized market data from 1 minute
before through 15 minutes after feature readiness. At least 80% of usable events
must retain an executable top-of-book state through
`feature_ready_time_utc + 5 seconds` before the first subsequent observable
market sequence change, and the median such executable stale-state window must be
at least 10 seconds. These thresholds are timing gates only, not a profitability
claim.

`MARKET_LEAD_FAIL` is emitted only when the same minimum usable sample exists and
the pass criterion fails because the market generally changes before/by feature
readiness or does not preserve the buffer. Otherwise the result is
`MARKET_TIMING_UNMEASURED`.

No apparent profit is claimed unless spread, exact fees, displayed depth and
no-fill treatment are all available. This audit does not fit a trading model or
place orders.

## 12. MADIS feasibility rules

MADIS credentials are used only when exposed through safe local configuration.
The preferred local configuration contract is:

```text
MADIS_USERNAME=<non-secret username>
MADIS_PASSWORD_FILE=<path to an ignored file containing only the password>
```

The password itself must not be placed in an environment listing, command-line
argument, report, manifest, hash input or git artifact.

For a bounded MADIS sample the exact live product and proposed historical product
must agree on network/provider, station identity, variable, units/precision, QC
semantics and report type. Observation time and first ingest/availability are
separate clocks. Delayed observations, duplicate reports and corrections must be
representable rather than collapsed.

If exact mapping or qualified historical availability cannot be established,
MADIS is classified `RESEARCH_ONLY` or `LIVE_ONLY`; a causal backtest is not
constructed by joining semantically similar feeds.

Research-restricted/non-full-distribution data are not promoted to real-money
trading use without written MADIS permission. Public/full-distribution sources
remain separately identifiable.

## 13. Required focused tests

The framework must prove:

1. first-seen time cannot be overwritten;
2. changed payloads under one identity are preserved as revisions;
3. interruption/resume does not duplicate or discard evidence;
4. matching uses the full scientific key, never row order;
5. packaging-only differences are not scientific mismatches;
6. value/missingness/identity/revision mismatches are separated;
7. archive timestamp cannot become historical first receipt;
8. feature-ready cannot precede raw receipt;
9. market events before feature-ready cannot count as a usable post-ready window;
10. missing admissible market book data returns `MARKET_TIMING_UNMEASURED`.

## 14. Stopping rules

- The initial LAV smoke stops after bounded current-source capture and any
  immediately available current-month archive comparison; it does not wait for
  days of new data in an agent session.
- No scientific-parity PASS is emitted below the frozen minimum sample.
- No historical-timing certification is inferred from archive metadata.
- No market-lead PASS/FAIL is emitted below the frozen usable market sample.
- No MADIS credential is requested interactively by this audit if safe local
  configuration is absent; the exact missing configuration is reported instead.
- No tolerance, sample subset, mismatch class, latency lag, timing buffer, or
  stopping rule is changed after viewing mismatch outcomes.

