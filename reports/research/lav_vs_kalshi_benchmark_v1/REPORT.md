# LAV versus Kalshi benchmark v1

Date: 2026-09-09 UTC  
Branch: `codex/lav-vs-kalshi-benchmark-v1`  
Frozen base: `b9ccf78fa2fded18f93a5b52b5745b8fbee17ed8`  
Predeclaration commit: `08c25450b7f41be9dc1e441eab6d544bf1f7b7ed`

## Result

The exact covered subset is too small and too degraded to support model
promotion or a trading claim. On the 19 exact-time complete-ladder decisions per
lag that survive, C1 is descriptively better than C0, while the contemporaneous
Kalshi midpoint distribution is substantially better than both weather
forecasts. This is a two-date, one-station convenience sample in which both
events settled in the same 70–71 F bracket.

| Verdict | Result |
|---|---|
| `WEATHER_VS_MARKET_INFORMATIONAL_BENCHMARK` | `DESCRIPTIVE_ONLY_INSUFFICIENT_COVERAGE` |
| `INCREMENTAL_INFORMATION` | `NOT_TESTABLE_INSUFFICIENT_EVENT_COVERAGE` |
| `EXECUTABLE_VALUE` | `NOT_TESTABLE_NO_SEQUENCE_LEVEL_BOOK` |
| `SOURCE_TIMING_READINESS` | `HISTORICAL_TIMING_UNCERTIFIED` |
| `OVERALL` | `NOT_TESTABLE_FOR_PROMOTION` |

## Sealed sequence and inputs

The predeclaration, input manifest, and exact contract mapping were committed and
pushed before any per-decision price or payout value was opened. The scoring
commit directly follows that seal.

- Frozen weather artifact: 133,101 rows, SHA-256
  `d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053`.
- Market collection manifest: 39 hash-bound retrieval units, SHA-256
  `66f9f6c267518b6f7da0e3eb161f86315266fc42a6e9d8fbb8ff6f8fdc3c126f`.
- Overlap: KLAX on 2026-06-18 and 2026-06-19, with six actual contracts and 57
  frozen weather decision rows per date and lag.
- Payout evidence: exact captured Kalshi results and expiration values.
- Market evidence: closing bid/ask fields in one-minute candles. These are
  minute aggregates, not event-sequenced books.

All raw market payload sizes and hashes were checked against the collection
manifest before scoring.

## Coverage

For each lag, 114 candidate weather decisions exist. Only 19 have an exact-time
complete six-contract BBO ladder: 12 on June 18 and seven on June 19. The same
market rows are used for all lag sensitivities.

Per lag, 95 decisions are excluded before scoring:

- 92 lack an exact-time `T66` candle;
- one lacks an exact-time `B66.5` candle;
- two lack an exact-time `T73` candle.

The benchmark therefore has two independent station-date events, one station,
and two unique dates, versus the frozen minimum of 20 station-dates, 20 dates,
and four stations. Repeated intraday rows do not turn two events into a large
independent sample.

## Primary informational scores

Scores below are event-weighted: first average within station-date, then give
the two station-dates equal weight. Lower RPS, Brier, and log loss are better.

| +30-minute assumption | RPS | Brier | Log loss | Correct bracket | Winner probability |
|---|---:|---:|---:|---:|---:|
| C0 | 0.073847 | 0.106932 | 1.110940 | 22.62% | 33.64% |
| C1 | 0.063250 | 0.099159 | 0.940828 | 39.29% | 39.94% |
| Kalshi midpoint | 0.017290 | 0.030267 | 0.370146 | 91.67% | 71.62% |

Primary paired event-weighted RPS differences:

- C1 minus C0: `-0.0105972`;
- C1 minus market: `+0.0459603`;
- C0 minus market: `+0.0565575`.

The mechanical station-stratified date-bootstrap interval for C1 minus C0 is
`[-0.0110178, -0.0101766]`. It is not promotion-grade inference: resampling only
two dates can produce a narrow-looking interval without broad external evidence.

## Lag sensitivity

| Assumed LAV lag | C0 RPS | C1 RPS | Market RPS | C1 minus C0 | C1 minus market |
|---:|---:|---:|---:|---:|---:|
| +30 min | 0.073847 | 0.063250 | 0.017290 | -0.010597 | +0.045960 |
| +45 min | 0.073847 | 0.064323 | 0.017290 | -0.009525 | +0.047033 |
| +60 min | 0.073847 | 0.064692 | 0.017290 | -0.009156 | +0.047402 |

C1 remains descriptively better than C0 at all three assumed lags, but its
advantage shrinks as the assumed delay increases. None of these assumptions is
a certified historical receipt time.

## Market construction and sensitivities

The primary Kalshi distribution normalizes the six closing BBO midpoints. Before
normalization, the mean midpoint mass is 1.0400; mean bid mass is 0.99316 and
mean ask mass is 1.08684. This spread wedge is preserved rather than mistaken
for a coherent raw probability distribution.

Normalized-bid and normalized-ask secondary RPS values are 0.016860 and
0.017849, respectively, close to the midpoint result. They are informational
spread-envelope diagnostics only—not possible simultaneous fills across a
complete ladder.

## Incremental-information diagnostics

At +30 minutes, C0 and market choose different most-likely brackets on 13 of 19
eligible rows. On those disagreement rows, C1 improves RPS over C0 by 0.011523
on average. C1 increases the realized winner's probability relative to C0 on
all 19 rows and is closer to the market in mean L1 distance (0.7572 versus
0.8434).

Those patterns are compatible with LAV adding useful weather information, but
they do not identify information beyond Kalshi: market RPS remains much lower,
and there are only two outcomes with no outcome-bracket diversity. The
predeclared training-only combination model is not fit because the 40-event
minimum is not met.

## Exact payout versus proxy

Both captured payouts agree with the frozen weather proxy label and both select
the 70–71 F bracket. Consequently every exact-payout and proxy-label score is
identical on this subset. This narrow agreement does not erase the project's
known settlement-version mismatch outside these dates.

## Why executable value is not testable

One-minute candles do not preserve sequence numbers, depth, queue position,
message receipt time, lifecycle continuity, or fills. Normalized midpoint,
normalized bid, and normalized ask distributions cannot be converted into a
valid multi-contract execution. The retained fee evidence is not used because
the evidence fails before the execution gate. No PnL, EV, fill, or latency claim
is made.

## Conclusion

The strongest admissible statement is descriptive: on a tiny exact-contract
subset, the frozen LAV feature moves C1 in the right direction relative to C0,
but Kalshi's contemporaneous informational distribution is much more accurate.
Coverage, outcome diversity, source receipt timing, and sequence-level market
evidence are insufficient. The frozen LAV family remains eligible only for an
unchanged genuinely fresh confirmation after its timing contract is resolved.

No order was placed, no LAV data were recollected, and no merge to `main` was
performed.
