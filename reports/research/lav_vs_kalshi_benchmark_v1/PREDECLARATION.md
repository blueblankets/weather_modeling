# LAV versus Kalshi benchmark v1 — sealed predeclaration

Date frozen: 2026-09-09 UTC  
Branch: `codex/lav-vs-kalshi-benchmark-v1`  
Frozen code/data base: `b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8`

## Seal and scope

This document freezes the analysis before opening any per-decision market price
or per-event payout value. Before this seal, the audit inspected only repository
documentation, filenames, file sizes and hashes, schemas, market identity,
dates, station identity, contract bracket metadata, status, the presence (not
the value) of settlement fields, and aggregate lineage/coverage claims in prior
reports. No market price or payout value was scored.

The weather-side artifact is immutable. No weather model is refit, recalibrated,
or selected. The primary question is whether the frozen LAV-enhanced candidate
`C1` contains useful information relative to frozen baseline `C0` and to the
contemporaneous Kalshi contract distribution on the exact covered subset.

## Available overlap and evidence class

The repository contains an exact, complete six-contract KXHIGHLAX ladder and
one-minute Kalshi bid/ask candles for only two LAV-held-out station-date events:
KLAX on 2026-06-18 and 2026-06-19. Both have 57 frozen weather decision rows per
availability lag. Other held-out LAV station-dates have payout labels in the
repository but no frozen contemporaneous complete Kalshi distribution admitted
to this benchmark.

The market evidence is classified as `ONE_MINUTE_CANDLE_BBO_INFORMATIONAL`.
It can support a degraded informational comparison at candle resolution. It
cannot support tick-sequence timing, depth, fill, latency, or executable-value
claims. The two events are an extremely narrow convenience sample, not a broad
or representative validation panel.

## Frozen eligibility and alignment

- Primary LAV availability assumption: +30 minutes.
- Sensitivities: +45 and +60 minutes, evaluated on the same market rows.
- Station/date key: `(station, event_local_date)`.
- Decision key: `(station, event_local_date, decision_time_utc)`.
- Market event must be `KXHIGHLAX`, must map to KLAX and the same local date,
  must be finalized, and must expose exactly one complete, mutually exclusive
  integer-temperature partition.
- Every one of the six contract tickers must have a conflict-free candle whose
  `end_period_ts` equals the weather `decision_time_utc` exactly. No look-ahead
  window, nearest-time match, carry-forward, interpolation, or partial ladder is
  allowed in the primary comparison.
- Duplicate candles caused by adjacent collection chunks are collapsed only
  when their full candle objects are identical; conflicts exclude that contract
  at that time.
- A decision enters paired scoring only when C0, C1, all six market contracts,
  and the exact payout winner are present and valid.
- Exclusions are retained with explicit reason codes. Missing rows are never
  imputed.

Optional +1, +5, and +15 minute horizons are not run because the frozen request
does not require them and one-minute candles cannot establish exact reaction
ordering.

## Contract partition and probability construction

The exact partition, frozen in `CONTRACT_MAPPING.json`, is:

1. `T66`: integer outcome <= 65 F;
2. `B66.5`: 66–67 F inclusive;
3. `B68.5`: 68–69 F inclusive;
4. `B70.5`: 70–71 F inclusive;
5. `B72.5`: 72–73 F inclusive;
6. `T73`: integer outcome >= 74 F.

For weather candidate `c` in `{C0,C1}`, define the frozen logistic survival
curve `S_c(t) = sigmoid((location_c - t) / scale_c)`, consistent with the LAV
artifact's audited scoring convention where `S(t)=P(Y>t)`. Contract mass is:

- `1-S(65)`, `S(65)-S(67)`, `S(67)-S(69)`, `S(69)-S(71)`,
  `S(71)-S(73)`, `S(73)`.

Tiny floating-point residuals are clipped at zero and the six masses are
renormalized only if their pre-normalization sum differs from one by no more
than `1e-12`; otherwise the decision fails closed.

For Kalshi contract `i`, the raw informational probability is the closing BBO
midpoint `m_i=(yes_bid.close_dollars+yes_ask.close_dollars)/2` from the exact
decision-time candle. All six BBOs must be finite, between 0 and 1, and satisfy
bid <= ask. The complete market distribution is `m_i / sum(m)`. The raw midpoint
sum, bid sum, ask sum, and normalization factor are reported. Normalized-bid and
normalized-ask distributions are secondary spread sensitivities only.

## Outcomes

Primary outcome is the exact captured Kalshi contract result: exactly one of the
six contracts must be the recorded YES winner. The captured expiration value is
used only to cross-check bracket semantics. The frozen weather proxy label is
scored separately as a label-sensitivity diagnostic and is never substituted
for a missing payout.

## Metrics and estimands

Primary metric: ranked probability score (RPS) over the ordered six-contract
partition, using the sum of squared cumulative-probability errors over the first
five boundaries divided by five.

Secondary metrics:

- multiclass Brier score (mean squared error across six classes);
- log loss with probabilities clipped to `[1e-15, 1-1e-15]` only for the log;
- correct-bracket accuracy and mean winning-bracket probability;
- sharpness via maximum class probability and entropy;
- calibration table by probability bins, explicitly descriptive at this size;
- raw market probability-mass sums and spread envelope diagnostics.

Paired differences are always computed on identical eligible rows:
`C1-C0`, `C1-market`, and `C0-market`; negative score differences favor the
first named forecast. The primary repeated-decision estimand first averages
within station-date and then averages station-date values equally. Row-weighted
metrics are secondary.

Incremental-information diagnostics include C1-versus-market and C0-versus-
market RPS, the C1-minus-C0 change conditional on C0/market disagreement,
probability-vector distances to market, correct-winner disagreement tables, and
whether C1 moves probability toward the realized winner when C0 and market
disagree. A trained combination model is not fit: two station-date events cannot
support a training-fold-only combination without gross overfitting. The frozen
minimum for such a model is 40 eligible station-dates with at least 20 assigned
to training and 20 to evaluation.

## Uncertainty and minimum evidence

Inference is grouped by station-date. The requested station-stratified bootstrap
resamples station-date events within station, using 20,000 replicates and seed
`20260909`. Because the admitted sample has one station and only two dates,
bootstrap intervals are reported as mechanical descriptive intervals and are
not treated as reliable promotion evidence.

A comparative informational verdict requires at least 20 eligible station-date
events, 20 unique dates, and four stations. Incremental-information promotion
additionally requires the station-stratified 95% interval for event-weighted
`C1-C0` RPS to exclude zero in C1's favor. The known inventory cannot satisfy
these thresholds; descriptive scores will still be produced if at least one
event is eligible.

## Frozen verdict rules

- `WEATHER_VS_MARKET_INFORMATIONAL_BENCHMARK`:
  `DESCRIPTIVE_ONLY_INSUFFICIENT_COVERAGE` when valid scores exist below the
  minimum; `NOT_TESTABLE` if no full event survives; otherwise report the
  lowest-RPS forecast without implying tradability.
- `INCREMENTAL_INFORMATION`: `NOT_TESTABLE_INSUFFICIENT_EVENT_COVERAGE` below
  the minimum; otherwise `PASS` only if C1 beats C0 and the interval excludes
  zero, else `FAIL`.
- `EXECUTABLE_VALUE`: `NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK` unless sequenced
  BBO/depth, lifecycle, and fee-effective-at-event evidence exists. Candles can
  never change this verdict.
- `SOURCE_TIMING_READINESS`: preserve `HISTORICAL_TIMING_UNCERTIFIED` because a
  fixed +30/+45/+60 assumption is not certified historical first receipt.
- `OVERALL`: `NOT_TESTABLE_FOR_PROMOTION` unless all required evidence gates
  pass. Descriptive performance cannot override timing or coverage failures.

No trading policy, order placement, LAV collection, or merge to `main` is in
scope.
