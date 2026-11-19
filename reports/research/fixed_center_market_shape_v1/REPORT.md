# Market uncertainty at the frozen C1 median

**Historical result: below the development threshold.** Moving the market's probability shape onto the original C1 temperature improved RPS and passed the airport and tail safeguards. The improvement was far short of the 90% goal.

| Evaluation | Decisions | C1 RPS | Translated shape | Kalshi RPS | Gap recovery |
|---|---:|---:|---:|---:|---:|
| All benchmark decisions | 31,412 | 0.08820 | 0.08734 | 0.05654 | 2.73% |
| Same-minute quotes eligible | 10,652 | 0.08664 | 0.08391 | 0.05719 | 9.28% |

The same-minute RPS improvement was -0.002735, with a paired station-date 95% interval of [-0.003685, -0.001771]. Same-minute top-pick accuracy increased from 50.89% to 52.17%, with Kalshi at 66.02%. On the full cohort, the change was -0.000865 RPS, with a paired interval of [-0.001146, -0.000592]. This missed the predeclared -0.002 all-row target. No airport violated the harm limits. Open-ended winning brackets improved by 0.00095 RPS. New Orleans improved by 0.00048. Full results are in `METRICS.json`.

The scorer and preregistration were frozen and published at `fae183524e319f3918bcae1f4d7481bc56211b8e`. All 20,760 decisions without a valid same-minute ladder used exact C1 fallback. This is a market-assisted historical diagnostic on the pinned benchmark winners. The archive timestamps do not certify live consumer receipt or rule-effective settlement lineage. It provides no independent weather-only or trading-performance evidence. The prediction array SHA-256 is `5c02f39396880a0c822fcdf076dbc0d3b03cde98369b8e8d54bffa5bf677482e`.

## Coverage places a numerical limit on the all-row result

If only these 10,652 decisions can change, keeping the remaining 20,760 forecasts at C1, any probability model is capped at 74.65% all-row gap recovery. That is with an impossible zero RPS on every eligible decision. Keeping the C1 median also fixed tightens the ceiling to 47.86%, even with the winner known when constructing every eligible distribution. This uses the fixed-median per-cut lower bound documented with the first experiment.

The historical benchmark uses the first complete quote ladder at or after a decision, so it discards earlier quote records from the archived CSVs. A backwards as-of match can test additional coverage without downloading quotes. The timestamp age is the age of a recorded candle, not verification of the exchange's last quote update.

An outcome-free scan of the eight hash-verified candle files found 20,968 eligible decisions with a five-minute maximum candle age and 26,892 with a 15-minute age, up from 10,652 at zero minutes. At 15 minutes that is 85.61% of the benchmark. This coverage result justifies a new timing protocol for the unchanged translation algorithm. See `PRIOR_QUOTE_COVERAGE.json` for the per-airport inputs and counts.
