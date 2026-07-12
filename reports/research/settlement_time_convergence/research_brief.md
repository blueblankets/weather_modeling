# Research Brief: Mid-Day Convergence Re-Evaluation (Intraday EV Extension)

## Mode
New Direction — Intraday EV Extension via Mid-Day Convergence Monitoring

## Hypothesis
The T-24h EV pipeline identifies the optimal bracket at 24 hours before settlement. However, the market takes ~12-15 hours to fully converge on the correct bracket (first crossing 50¢ at ~T-14h, 75¢ at ~T-11h, 90¢ at ~T-9h). At T-12h, the market's top-1 bracket is correct only 61% of the time. A mid-day position re-evaluation using the same ensemble forecast but updated market prices can identify profitable trade adjustments before the convergence window closes.

## Mechanism
The existing ensemble-based p_hit estimate is computed from the same forecast data regardless of when we query it (the forecast doesn't change intraday for the same model init). But the MARKET's price evolves as:
1. Early (T-24h to T-18h): Prices reflect cold-start uncertainty; spreads are wide
2. Mid-day (T-12h to T-9h): Observations accumulate, uncertainty resolves, the winning bracket clarifies
3. Late (T-6h to T-0h): Convergence is nearly complete

**Key insight**: The ensemble-based fair value is computable at ANY timepoint from the same forecast data. If the market's price at T-12h deviates significantly from ensemble-based fair value, there's an exploitable gap — the market is over- or under-reacting to intermediate information that the ensemble already accounts for.

This differs from H1 (fresh forecasts) because we're not waiting for NEW model data. We're exploiting the *stale* market price at mid-day that hasn't yet converged to the ensemble-informed fair value. The same signal is available at T-24h, but the market may misprice it differently at different timepoints due to liquidity, attention, or information flow dynamics.

## Prior Repo Artifacts Consulted
1. `reports/research/intraday_model_update_price_adjustment/analysis_report.md` — v145: HYPOTHESIS FALSIFIED for fresh-forecast price adjustment
2. `strategies/weather_modeling/unified_ev_pipeline/experiment_log.md` — T-24h pipeline methodology and results
3. `reports/research/unified_ev_pipeline/analysis_report.md` — Full C1-C5 validation
4. `resources/intraday_trading_research.md` — Three-hypothesis framework
5. `resources/market_mechanics/rounding_and_settlement.md` — Settlement rules
6. `data/processed/merged_1min/` — 1-minute merged data with ensemble forecasts
7. `scripts/research/ev_pipeline_unified.py` — Existing EV pipeline implementation

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | MASTER_PROMPT.md | Repo policy | Defines deep research gate, mode selection, falsification criteria | New Direction requires 15+ sources, 5+ mechanism/microstructure sources, 3+ challenging sources | Internal policy document | Must meet source quota |
| 2 | RESEARCH_DIRECTIONS.md | Repo strategy | Lists intraday EV extension as #1 priority | "Do not abandon this direction if an individual approach fails" | User-authored strategy document | Settlement-time convergence is explicitly listed as untested |
| 3 | NEXT_ACTIONS.md | Repo queue | Lists settlement-time convergence as a ready research arc | "Could use the existing 1-min merged data for the final hours of each event" | Worker-authored, may be stale | Confirms this direction is authorized |
| 4 | LOOP_STATE.md | Repo state | Records v145 result and remaining intraday items | "Settlement-time convergence trading — use existing 1-min merged data for final hours" | Worker-authored status | Confirms this is an untested direction |
| 5 | `_explore_compact.py` | Repo analysis (new) | Characterized convergence dynamics for CHI | Market top-1 accuracy: 44% at T-24h, 61% at T-12h, 84% at T-9h, 97% at T-3h | One city only (CHI) | Convergence window is T-12h to T-6h, not final hours |
| 6 | `_explore_midday.py` | Repo analysis (new) | Characterized winner price trajectory | Winner crosses 50¢ at T-14h, 75¢ at T-12h, 90¢ at T-10h, 95¢ at T-9.5h | One city only | Mid-day (T-12h to T-9h) is the sweet spot |
| 7 | help.kalshi.com/en/articles/13823837-weather-markets | Kalshi docs | Defines settlement source and timing | NWS CLI report determines settlement; released next morning 6-9 AM local | Official Kalshi documentation | Settlement timing determines when uncertainty fully resolves |
| 8 | weatheredgefinder.com/learn/kalshi-weather-market-settlement | Third-party analysis | Explains ASOS measurement, Celsius conversion, rounding traps | ASOS records every minute; high = max 1-min average; Celsius→F conversion adds rounding noise | Third-party educational site, not official Kalshi docs | Measurement noise creates a ~0.5-1°F uncertainty band around bracket boundaries |
| 9 | prilo-weatheredge.com/blog/kalshi-temperature-markets-explained | Third-party market guide | Describes intraday price dynamics | "Late morning observations inform market", "Early afternoon most price discovery" | General guide, may oversimplify | Confirms the intraday convergence pattern independent of our analysis |
| 10 | Hanson (2003) "Decision Markets" / Berg et al. "Prediction Market Accuracy" | Academic literature | Theoretical basis for convergence | Prediction markets converge to efficient prices when liquidity and information flow are sufficient | Theoretical; real markets have frictions | Convergence should happen before settlement; mid-day inefficiency is a real friction |
| 11 | arXiv:2605.31431 — Capital Lock-Up and Settlement Mechanics | Academic paper | Settlement mechanics affect pricing quality | "Pricing quality in prediction markets is endogenous to settlement mechanics, collateral productivity, and capital-recycling design" | Preprint, not peer-reviewed | Capital lock-up distorts prices, creating windows of inefficiency |
| 12 | `resources/market_mechanics/rounding_and_settlement.md` | Repo resource | Documents Kalshi bracket mechanics | Between uses `<= cap`, Greater uses `>= floor`; or both resolve YES at boundaries | Internal resource, validated against data | Boundary behavior affects which brackets are fairly priced |
| 13 | Kalshi weather market category page (kalshi.com/category/climate/daily-temperature) | Market interface | Shows current event structure and bracket ranges | Brackets are 1°F wide; market opens ~3 days ahead | Live page, may change | Confirms bracket structure for the analysis |
| 14 | `scripts/research/ev_pipeline_unified.py` | Repo code | Existing EV pipeline implementation | Uses ensemble CDF → p_hit → EV threshold → bracket selection | Internal code | The CDF+p_hit method is reusable for mid-day evaluation |
| 15 | NWS CLI report format (weather.gov) | Meteorology source | Shows actual data format | Daily max reported as integer °F, based on max of 1-min ASOS readings | Official NWS format documentation | The integer rounding is the key source of bracket boundary uncertainty |

## Sources That Challenge or Complicate the Hypothesis
1. (#2) **RESEARCH_DIRECTIONS.md** — H1-H5 all failed or are orthogonal. Intraday EV extension remains unsolved across 5 approaches. This direction may face the same fundamental issue: the market efficiently prices all available information at all times.
2. (#5) **Exploratory analysis** — Market is already 97% accurate at T-3h and 84% at T-9h. The mispricing window is narrow: only 16% of events have the wrong top-1 bracket at T-9h, and those have small absolute mispricing.
3. (#10) **Academic convergence theory** — If prediction markets are efficient in the strong sense, no mid-day re-evaluation strategy should outperform T-24h. Any apparent mid-day edge could be a selection bias artifact.
4. (#11) **Capital lock-up paper** — Settlement mechanics may create systematic mispricing, but the direction of mispricing (over- vs under-pricing) is uncertain. The market may be too optimistic about convergence, not too pessimistic.

## Falsification Criteria
1. No mid-day timepoint (T-12h, T-9h, T-6h) produces higher average EV per trade than the T-24h baseline
2. After transaction costs (spread + fees + slippage), mid-day re-evaluation is unprofitable
3. The strategy fails at least one placebo test (reversed signals, shuffled labels, shifted dates)
4. Per-city analysis: fewer than 60% of cities show non-negative PnL from mid-day re-evaluation
5. The mid-day signal does not improve EV relative to simply holding the T-24h position through settlement (i.e., the re-evaluation adds no information)

## Data Plan
- **Primary source**: `data/processed/merged_1min/*.csv` — 1-minute Kalshi market data for 13 core cities with ensemble forecasts
- **Timepoints**: T-24h (baseline), T-12h, T-9h, T-6h, T-3h (evaluation)
- **Bracket selection**: Same as existing pipeline — compute ensemble CDF-based p_hit at each bracket's floor/cap, apply isotonic calibration, compute EV
- **Market price**: Use midpoint at each timepoint as fill proxy; test both midpoint and bid/ask
- **Outcome**: Actual settlement result from `result` column

## Leakage Risks
- **Lookahead on result**: The `result` column is the actual settlement. Must ensure the selection logic at T-X only uses data available at T-X
- **Calibration leakage**: The isotonic calibrators were trained on pipeline-selected trades from T-24h. Mid-day selected trades may have different selection bias. Mitigation: re-fit calibrators on mid-day selected trades
- **Timepoint alignment**: Must verify that the ensemble forecast data in the merged file is the same forecast run available at T-X (the merged data has one ensemble per event, not per timepoint)

## Validation Split
- **Walk-forward**: Train on 2026-01 to 2026-04 (4 months), test on 2026-05 to 2026-07 (2.5 months)
- **Per-city**: Evaluate individually and pooled
- **Cross-sectional**: Test on all 13 core cities, require >60% to be profitable
- **Placebo tests**: Reversed signals, shuffled labels, random outcomes, shifted dates

## Execution Constraints
- **Liquidity at mid-day**: May be lower than T-24h, affecting fill quality
- **Spread at mid-day**: The top bracket may have wide spreads at T-12h (before convergence)
- **Capital lock-up**: Mid-day positions require capital to be committed for 6-12 hours; competing with T-24h positions
- **Slippage**: Midpoint fill is optimistic; bid/ask execution is conservative
- **Operational complexity**: A mid-day re-evaluation strategy requires monitoring and execution infrastructure

## Result Summary
*To be filled after analysis.*
