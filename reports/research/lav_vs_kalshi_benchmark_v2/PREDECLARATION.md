# Recovered-candle LAV versus Kalshi benchmark v2 — predeclaration

Frozen: 2026-09-11 UTC  
Branch: `codex/lav-vs-kalshi-benchmark-v2`  
Parent: V1 final commit `5572f193cf3cf2e9c479a3b260086c059e09afa6`

## Correction and scope

V1 used only the bounded two-date KLAX V4 capture. The recovered
`kalshi_1min` archive covers all 840 station-dates and all 44,367 primary-lag
weather decisions. V1 remains immutable historical evidence; V2 supersedes its
coverage conclusion.

Before this V2 seal, the eight relevant candle files were inspected only for
filenames, sizes, hashes, headers, station/date/series identities, bracket
metadata, timestamps, row counts, duplicate keys, and coverage. The full
per-decision quote and payout values have not been scored. The two KLAX dates
opened in V1 remain disclosed prior exposure.

`all_weather_data.zip` is excluded because it is a compressed copy of the same
19 extracted candle CSVs, not a second dataset.

## Frozen matching rule

For a weather decision at `t`, build a forward market state without using any
pre-`t` candle:

1. Starting at `t`, advance through retained candle timestamps.
2. Find the earliest time `s` at which every one of the event's six contracts
   has at least one candle in `[t,s]`.
3. At `s`, select each contract's latest candle in `[t,s]`.
4. The completion delay is `s-t`; the oldest-quote age is
   `s-min(selected contract timestamps)`.

Primary: require completion delay <=15 minutes. This intentionally gives
Kalshi up to 15 minutes of future information relative to the frozen weather
decision. It is named `FORWARD_COMPLETE_15M`.

Expanded: use the identical construction with completion delay <=60 minutes,
named `FORWARD_COMPLETE_60M`. Report mutually exclusive completion-delay bins:
exact 0, >0–5, >5–15, >15–30, and >30–60 minutes. Primary and expanded results
must never be pooled or substituted for one another.

A V1-style exact-same-minute result is retained as a reference subset. No
backward carry, interpolation, quote imputation, terminal quote, or partial
contract ladder is allowed.

Duplicate `(bracket_ticker,end_period_ts)` rows are collapsed only when every
field is identical. Conflicting duplicates fail closed.

## Contract and outcome rules

Every admitted event must expose exactly six contracts forming one exhaustive,
mutually exclusive integer-Fahrenheit partition:

- `less` with cap `c`: `T < c`, weather mass `1-S(c-1)`;
- `between` with floor `f` and cap `c`: `f <= T <= c`, weather mass
  `S(f-1)-S(c)`;
- `greater` with floor `f`: `T > f`, weather mass `S(f)`.

The four between contracts must be consecutive two-degree intervals; the two
tails must meet them without gaps or overlap. The exact event-level mappings
are frozen in the hash-bound metadata inventory and interpreted only through
`CONTRACT_MAPPING.json`.

Quote matching and inclusion may use only identity, bracket, timestamp, bid,
and ask fields. `actual_temp` and `result` are evaluation-only and are opened
only after the selected quote state is fixed. Every event must have one stable
integer actual temperature and exactly one winning contract consistent with
the bracket rules.

## Probability construction

Weather C0/C1 retain the immutable LAV artifact. For candidate `c`,
`S_c(x)=sigmoid((location_c-x)/scale_c)`. Contract masses use the formulas
above, must be finite/nonnegative, and must sum to one within `1e-12`.

For each selected Kalshi contract, use closing BBO midpoint
`(yes_bid_close+yes_ask_close)/2`. Require finite `0<=bid<=ask<=1` for all six.
Normalize the six midpoints by their sum. Report raw bid, midpoint, and ask mass
sums; normalized-bid and normalized-ask ladders are spread sensitivities only.
Trades and volume are not used.

## Evaluation

- Primary LAV assumption: +30 minutes; +45/+60 are frozen sensitivities.
- Primary score: ordered six-class RPS, divided by five boundaries.
- Secondary: multiclass Brier, log loss, correct bracket, winning probability,
  entropy, maximum probability, calibration, sharpness, and score by station,
  local decision time, calendar month, market delay, and quote-age dispersion.
- Paired comparisons: C1-C0, C1-market, and C0-market on identical rows.
- First average decisions within station-date, then give stations equal weight.
- Station-stratified station-date bootstrap: 20,000 replicates, seed 20260911.
- Exact Kalshi payout is primary. Frozen weather label is a separately reported
  sensitivity; mismatches are never overwritten.
- No model, scale, feature, station, time window, or combination is selected
  from these outcomes.

The broad informational benchmark is considered coverage-testable only with at
least 500 eligible station-dates and all eight stations. If that gate passes,
the sign and 95% bootstrap interval of C1-minus-market RPS determine whether the
future-advantaged market, C1, or neither is favored. This is not an alpha test:
Kalshi is intentionally observed after `t`.

One-minute candles remain inadmissible for executable-value, fill, book-depth,
or source-reaction timing claims. `EXECUTABLE_VALUE` remains
`NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK` regardless of score.

## Required outputs

`INPUT_MANIFEST.json`, `CONTRACT_MAPPING.json`, `COVERAGE.json`, `METRICS.json`,
`FINAL_AUDIT.json`, `REPORT.md`, `HANDOFF.md`, paired score tables, production
script, and focused tests. No order placement, data download, weather refit, or
merge to `main` is authorized.
