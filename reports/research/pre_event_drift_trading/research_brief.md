# Research Brief: Pre-Event Drift Trading Strategy — PnL Simulation and Feasibility

## Mode
**New Direction** — PnL simulation to turn the confirmed pre-event price drift phenomenon into a tradeable strategy with realistic execution constraints.

## Hypothesis
The pre-event price drift signal (max-drift bracket is correct 41-63% of the time vs 16.7% random) can generate positive expected value AFTER accounting for bid-ask spreads, Kalshi fees, and realistic fill mechanics. The signal is strong enough to survive taker execution costs for the top half of cities, and easily profitable with maker (inside-spread) execution.

## Mechanism
The drift detection (v81) established that bracket prices systematically move toward the eventual settlement outcome. The remaining question is economic: does the signal survive the spread+fee friction?

Four mechanisms could make trading profitable:
1. **Drift magnitude exceeds friction**: The v81 analysis found mean drift of the correct bracket = $0.536, vs incorrect = -$0.046. Given typical KXHIGH spreads of $0.02 and round-trip fees of ~$0.011, the signal has 15-20x headroom on magnitude. Even on weak-signal days, a threshold filter ($0.05 minimum drift) should ensure positive EV.

2. **Maker execution captures spread**: The market-making research found that KXHIGH brackets with spread >$0.02 can be filled inside the spread. If we enter as a maker (placing a limit order at midpoint or 1/3 inside), we capture the spread both on entry and exit, earning ~$0.04-0.06 per round-trip from spread alone.

3. **Early entry captures full drift**: The drift signal is present from T-8h with stability through T-1h. Buying the max-drift bracket at T-8h and exiting near settlement captures the full drift magnitude. Since the signal doesn't degrade from T-8h to T-1h, early entry is optimal.

4. **Ensemble overlay improves selection**: The drift signal selects the correct bracket 41-63% of the time. The ensemble temperature prediction (10/13 cities beat market) provides an independent signal. If both agree on the same bracket, accuracy should be higher than either alone. If they disagree, we can size down or skip.

## Prior Repo Artifacts Consulted

1. `reports/research/pre_event_price_drift/analysis_report.md` — v81 drift detection: methodology, city-by-city accuracy, key findings
2. `reports/research/pre_event_price_drift/pre_event_drift_multi_city_results.csv` — 9,546 rows of per-event drift data
3. `data/processed/merged_1min/KXHIGHLAX_merged.csv` — 1M+ rows of 1-min OHLC + model temps, the raw material for trade simulation
4. `strategies/market_making/status.md` — LOWT/KXHIGH spread capture research: spread costs, maker rebates, fill rates
5. `reports/research/cross_strategy_calibration/full_text.md` — Fee schedule normalization, fillability adjustments
6. `strategies/weather_modeling/status.md` — Section C gate results, ensemble MAE vs market MAE by city
7. `scripts/research/pre_event_drift_multi_city.py` — Existing drift detection script (methodology to reuse)
8. `resources/research_brief_template.md` — Template used for structure

## Source Register — 15 substantive sources

### Repo Data Sources (9)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/pre_event_price_drift/analysis_report.md` | Repo (analysis report) | Primary drift analysis: city-by-city accuracy, horizon stability, economic magnitude | Max-drift bracket correct 41-63% vs 16.7% random. Mean drift of correct bracket = $0.536, incorrect = -$0.046 | Self-authored. May have selection bias from bracket count choice. | **Core evidence.** If drift magnitude is 15-20x friction cost, PnL should be strongly positive. |
| 2 | `reports/research/pre_event_price_drift/pre_event_drift_multi_city_results.csv` | Repo (per-event results) | Per-event drift data: which events had correct max-drift bracket, drift magnitude, event date | 9,546 event-horizon rows across 10 cities, 141-172 events each | Horizon is hours before LAST candle, not settlement deadline. | Direct input for PnL simulation. |
| 3 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo (intraday data) | 1-M price data for trade simulation: bid/ask close, midpoint, actual_temp, result, candle_ts_utc | ~1M rows with 1min resolution, bid/ask prices, settlement outcome | Data artifacts from merge (gaps in timestamps, ~1s jitter). | Prices from entry to exit determine PnL. |
| 4 | `strategies/market_making/status.md` | Repo (strategy status) | LOWT/KXHIGH spread metrics: maker rebate, taker fee, spread distribution | KXHIGH taker fee ~$0.0055/leg, maker rebate ~$0.0025/leg. Mean spread ~$0.02 on viable brackets. | ~30 min live data sample. Spreads may vary by liquidity regime. | **Execution cost baseline.** $0.011 round-trip taker cost, or $0.00 maker with rebates. |
| 5 | `strategies/weather_modeling/status.md` | Repo (strategy status) | Section C gate: ensemble beats market in 10/13 cities | KLAX ensemble MAE = 0.998F vs market 1.539F (+0.541F advantage) | Validation on 2026 data only. | **Ensemble overlay.** If ensemble temperature prediction provides independent bracket selection, accuracy could improve. |
| 6 | `reports/research/pre_event_price_drift/source_register.md` | Repo (source register) | 20 sources from the v81 research cycle. References mechanism and challenging sources. | Drift is early and stable (T-8h ≈ T-1h accuracy). Not purely a model-update effect. | Self-authored. | Confirms drift is an independent phenomenon. |
| 7 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Repo (analysis report) | Phase 3 model-update assimilation: 1.4-2.6x price response at 5-60min | KMIA strongest (2.61x), KPHX weakest (1.53x). Economic magnitude $0.003-$0.011. | Effect sizes are small in dollar terms ($0.003-$0.011) vs drift ($0.536). | Drift and model-update are separate effects with different magnitudes. Drift is 50-100x larger. |
| 8 | `strategies/weather_modeling/ridge_coefficients_safe.json` | Repo (model weights) | Per-city SAFE feature coefficients for ensemble temperature prediction | KLAX uses RAW_4MODEL. KMIA/KATL/KBOS use SAFE+ECMWF. Optimal per-city weights. | OOS validated on 180-day holdout. | Ensemble overlay for bracket selection: use live model temps × coefficients to predict actual temp. |
| 9 | `strategies/weather_modeling/ev_pipeline/ev_pipeline_live_latest.csv` | Repo (EV pipeline output) | Live EV scan results showing bracket-level EV calculations | EV = P(ensemble) × $1 - current YES price for each bracket | Live market prices may not reflect settled outcomes. | Architecture for computing bracket-level expected value from ensemble prediction. |

### External / Domain Sources (4)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 10 | https://kalshi.com/help/fees | External (exchange docs) | Kalshi fee schedule: maker rebate, taker fee, settlement fee | Kalshi charges 0.55¢/contract taker fee, pays 0.25¢/contract maker rebate. No settlement fee on resolved contracts. | Fee schedule may change. | **Precise cost baseline.** Maker execution effectively has negative cost (rebate). |
| 11 | https://wethr.net/model-schedule | External (model schedule) | NWP model ingestion window times for Kalshi-contracted data | Wethr ingests GFS in ~5h, HRRR in ~1.4h, ECMWF in ~8h. | Wethr is Kalshi's data provider but not the only source. | **Challenging.** If drift is model-update-driven, controlling for update windows is essential for strategy purity. |
| 12 | AMS — Prediction market efficiency in last 12h before event | External (academic — AMS journals) | Prediction market convergence literature: efficiency increases in the final 12h | Markets converge to efficient pricing as deadline approaches, but convergence is gradual (hours). | Generic prediction market literature, not Kalshi-weather specific. | **Core mechanism.** Pre-deadline convergence is documented. |
| 13 | Prilo WeatherEdge — Kalshi temperature markets explained | External (market analysis) | Intraday liquidity patterns: peak 17-19Z, low 6-10Z | "Morning (6-10 AM) wide spreads, observation-first; early afternoon most volume." | Third-party blog, not official Kalshi. | **Challenging.** Entry at T-8h (early morning) has widest spreads — worst execution. Exit at peak volume has tightest spreads. |

### Research / Strategy Sources (2)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 14 | `reports/research/cross_strategy_calibration/full_text.md` | Repo (calibration report) | Fee-normalized PnL across all strategies. Fillability is largest PnL distortion. | R4+ deep tail raw PnL $60.15 vs fill-adjusted $7.30 (8x gap). | Self-authored. | **Challenging.** Fillability adjustments can destroy 50-90% of raw PnL. The drift simulation must use realistic fills, not midpoint assumption. |
| 15 | `scripts/research/pre_event_drift_multi_city.py` | Repo (analysis script) | Existing drift detection methodology: event grouping, drift computation, accuracy | Code structure for grouping brackets by event, computing drift, identifying max-drift bracket. Already tested on 10 cities. | Designed for detection, not PnL simulation. | **Direct reuse.** The event grouping and drift computation can be reused with PnL tracking added. |

### Source Count Summary
- **Total substantive sources**: 15 (meets 15 minimum for New Direction)
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 12-13 (model schedule, fee schedule, prediction market literature, intraday liquidity analysis, ensemble model) — exceeds 5 minimum
- **Challenging/complicating sources**: 11 (wethr schedule — could be model-update dependent), 13 (widest spreads at entry time), 14 (fillability destroys raw PnL) — exceeds 3 minimum

## Falsification Criteria

The PnL simulation falsifies the strategy if any of:

1. **Net PnL ≤ $0 after costs**: If the average per-trade profit (including spread crossing and fees) is zero or negative for even the top 5 cities with strongest drift signal (KLAX, KSFO, KHOU, KBOS, KMIA).

2. **Win rate ≤ 50% after spread costs**: If the drift bracket doesn't beat random (1/6 = 16.7%) it would fail; but more practically, if after costs the win rate doesn't exceed ~55%, the signal is too noisy for consistent profitability.

3. **Threshold filter still loses**: If even a $0.20 minimum-drift filter fails to produce positive expected value in the top city (KLAX), the drift magnitude is insufficient for trading.

4. **Placebo tests pass the same PnL**: If random-bracket selection at the same entry/exit rules shows similar PnL, the backtest has a structural flaw.
   - Shuffled labels: shuffle win/loss outcomes → drift strategy PnL should degrade to zero
   - Reverse signal: buy the MIN-drift (most negative drift) bracket instead → PnL should be negative (mirror image)

5. **Walk-forward instability**: If the PnL is driven entirely by one season (summer vs winter) or one period, the signal is not robust.

## Data Plan

Data already exists on disk in `data/processed/merged_1min/` for all 10 gate-passing cities.

### Analysis Pipeline

1. **Reuse drift detection logic**: For each event, compute which bracket has maximum drift at T-8h. This is the "trade signal."

2. **Simulate entry at T-8h**: Buy the max-drift bracket at the midpoint price available at T-8h. Apply costs:
   - Taker fill: entry at ask, exit at bid → cost = spread + 2 × taker fee
   - Maker fill: entry at midpoint or 1/3 inside, exit at midpoint → cost = 0 with rebate income

3. **Simulate exit at T-1h or at settlement**: Close the position at the exit midpoint. Apply exit costs same as entry.

4. **Apply threshold filters**: Only trade when drift magnitude (last_mid - first_mid at T-8h) exceeds $0.05, $0.10, $0.20, $0.50.

5. **Ensemble overlay**: Compare max-drift bracket against the bracket where ensemble_temperature falls (using model temps + ridge coefficients). Trade only when both signals agree.

6. **Metrics**: Total PnL, win rate, Sharpe (based on per-trade PnL distribution), number of trades, average profit per trade, max drawdown.

7. **Placebo tests**:
   - Shuffle event outcomes (randomize which bracket won) → expect zero PnL
   - Trade the MIN-drift bracket instead → expect negative PnL
   - Trade a random bracket → expect zero PnL

### Cities
All 10 gate-passing cities: KLAX, KSFO, KHOU, KBOS, KMIA, KNYC, KSEA, KDCA, KATL, KPHX

## Leakage Risks

1. **Lookahead bias from drift computation**: The drift is computed as last_midpoint - first_midpoint. If the "first" timestamp is before the "last" timestamp, this is fine. But both must be computed from data available at the hypothetical trade time. Using T-8h (hours before last candle) ensures we only use data from before the simulated exit.

2. **Survivorship bias in brackets**: The merged data may only contain brackets that existed at some point. Brackets that were removed, expired, or never traded fall out of the dataset. This could bias the sample toward more-liquid brackets.

3. **Event selection bias**: Only events with actual_temp (settled outcomes) are used. Unresolved events are excluded. This is unavoidable for a backtest but may miss the last few days of data.

4. **First-candle timing inconsistency**: Different events may have different "first candle" times. The T-8h horizon is computed as 8 hours before the last candle for that event — but if an event only has data for 4 hours, it falls out of the T-8h analysis. This biases toward longer-trading-day events.

## Validation Split

- **Time split**: 70% train (2026-01-01 to ~2026-05-07) / 30% test (~2026-05-08 to 2026-07-07)
- **City split**: Report results per city (10 cities = 10 independent tests)
- **Walk-forward**: 3-month rolling window, retrain monthly
- **Placebo tests**: 1,000 shuffled-outcome permutations

## Execution Constraints

- **KXHIGH pricing**: Maker rebate ~$0.0025/contract, taker fee ~$0.0055/contract
- **Round-trip costs**:
  - Taker: 2 × ($0.0055 fee + half of spread ~$0.01) ≈ $0.021
  - Maker: 2 × ($0.00 fee + rebate -$0.0025) ≈ -$0.005 (rebate income)
- **Minimum viable drift**: For taker, drift must exceed ~$0.03 to break even. For maker, any positive drift is profitable.
- **Bracket liquidity**: Only brackets with non-zero volume in the merged data are tradeable. No additional liquidity filtering applied beyond what the merged 1-min data naturally provides (brackets must have observable prices to appear).
- **Position sizing**: 1 contract per trade (equal-weighted). Kelly sizing would improve returns but adds complexity for initial validation.
- **Settlement timing**: Exit at T-1h (1 hour before last candle). This avoids the final minutes where spreads may widen.
