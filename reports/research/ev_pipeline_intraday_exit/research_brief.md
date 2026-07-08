# Research Brief: EV Pipeline with Intraday Entry/Exit Timing Optimization

## Mode
**New Direction** — Combining the EV pipeline's ensemble-based bracket selection with the pre-event drift finding of optimal T-8h→T-1h exit timing. Neither strategy has been tested with the other's signal.

## Hypothesis
**Trading KXHIGH brackets selected by the EV pipeline's CDF-based ensemble probability estimates, but entering at T-8h and exiting at T-1h (rather than hold-to-settlement from T-24h), will produce superior risk-adjusted returns compared to either the EV pipeline (hold-to-settlement) or the drift strategy (max-drift bracket alone) in isolation.**

**Secondary hypothesis**: The EV pipeline's bracket selection is orthogonal to the drift signal — the brackets with highest ensemble-based EV are NOT the same as the max-drift brackets. Combining both signals will produce a higher-quality trade set with better win rates and per-trade PnL.

## Mechanism

Two independent mechanisms operate during the KXHIGH trading day:

1. **Ensemble temperature advantage (EV pipeline)**: The 4-model Ridge ensemble beats the market's implied temperature MAE for 8/10 gate-passing cities. The CDF-based bracket probability estimates are well-calibrated. Brackets where |EV| > spread+fees are systematically mispriced relative to the ensemble distribution.

2. **Pre-event price drift (drift strategy)**: Bracket prices drift toward the eventual settlement outcome throughout the trading day. The bracket with maximum positive drift at T-8h is correct 41-63% of the time. The drift persists through T-1h, creating a momentum-like intraday effect.

The combined hypothesis rests on three premises:
- **Premise A**: The EV signal at T-24h (morning snapshot) is stale by late-day — holding to settlement ignores intraday price improvements.
- **Premise B**: The drift signal identifies direction of price movement but the EV signal identifies WHICH bracket has the best risk/reward. If both agree, the trade is higher quality.
- **Premise C**: Entering at T-8h captures remaining drift from T-8h→T-1h, while the EV bracket selection ensures we're trading a fundamentally mispriced bracket, not just a momentum-following one.

## Prior Repo Artifacts Consulted

1. `reports/research/ev_pipeline_backtest/analysis_report.md` — EV pipeline historical backtest: +$108.85 maker, 8/10 cities positive, but hold-to-settlement only from T-24h snapshot
2. `reports/research/pre_event_drift_trading/analysis_report.md` — Drift trading PnL simulation: T-8h→T-1h exit generates +$73.84 maker, but uses naive max-drift bracket selection (no ensemble signal)
3. `scripts/research/ev_pipeline_historical_backtest.py` — Existing backtest script (721 lines). Uses 4-model Ridge, sigma estimates, CDF-based P(hit). Hold-to-settlement only.
4. `data/processed/merged_1min/` — Intraday 1-minute KXHIGH data for all 10 gate-passing cities, with bid/ask close, midpoint, actual_temp, result
5. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — 19,507 rows of T-24h snapshot market data with ensemble predictions
6. `reports/research/pre_event_price_drift/analysis_report.md` — v81 drift detection: drift present from T-8h, persists through T-1h, all 10 cities significant
7. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city, per-month sigma estimates from historical ensemble errors
8. `strategies/weather_modeling/ridge_coefficients_4model.json` — 4-model Ridge coefficients for all 13 cities

## Source Register

**Mode**: New Direction — Minimum 15 substantive sources. Target: 18-20.

### Repo/Existing Research Sources (12)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/ev_pipeline_backtest/analysis_report.md` | Repo (analysis) | Core EV pipeline results — baseline for comparison | +$108.85 maker, 8/10 cities positive, but hold-to-settlement only from T-24h snapshot | Self-authored; no intraday exit modeled | **Baseline for comparison.** The combined strategy must beat +$108.85 to be an improvement. |
| 2 | `reports/research/pre_event_drift_trading/analysis_report.md` | Repo (analysis) | Drift exit strategy — baseline for comparison | T-8h→T-1h exit generates +$73.84 maker (10 cities), 1,589 trades | Self-authored; uses naive max-drift bracket selection | **Second baseline.** The combined strategy must beat +$73.84 + improved bracket selection. |
| 3 | `scripts/research/ev_pipeline_historical_backtest.py` | Repo (code) | EV backtest implementation — can be adapted for intraday entry | Uses 4-model Ridge, sigma, CDF-based P(hit). Entry at T-24h only (single daily snapshot) | No intraday price information in the backtest | **Framework for combined test.** Need to merge with intraday 1-min data for T-8h entry pricing. |
| 4 | `scripts/research/pre_event_drift_trading_pnl_v2.py` | Repo (code) | Drift PnL simulation implementation — can be adapted for EV signal overlay | Groups brackets by event, computes max-drift bracket, simulates T-8h→T-1h exit | Drift-only selection; no ensemble signal used | **Framework for overlay.** Replace max-drift selection with EV pipeline selection, then compare. |
| 5 | `reports/research/pre_event_price_drift/analysis_report.md` | Repo (analysis) | v81 drift detection results | Max-drift bracket correct 41-63% (10 cities). Mean drift correct = $0.536, incorrect = -$0.046 | 5-6 months of merged 1-min data | Drift is real and consistent. Combined with EV selection, accuracy should increase. |
| 6 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo (data) | Per-city, per-month sigma for CDF probability computation | Sigma ranges from 0.77F (KLAX Jul) to 3.2F (KDCA Mar). Monthly estimates from 60-93 days/month | Monthly sigma uses some 2026 data; train/test split needed | Critical for EV pipeline bracket probability estimation. |
| 7 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Repo (data) | 4-model Ridge coefficients per city | GFS dominates most cities (e.g., KLAX 94%, KBOS 72%) | Trained on 2024-2025 OOS data; clean temporal split | Ensemble temperature prediction for bracket selection. |
| 8 | `reports/research/market_making/status.md` | Repo (status) | Market microstructure: KXHIGH 100bps barrier, spread dynamics | ~70% of KXHIGH brackets have spread = 1¢. 25-30% viable for maker entry | ~30 min of live data; may not generalize | Execution constraint: most brackets can't be traded as maker. Impacts fill quality. |
| 9 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Repo (analysis) | Price response to model updates: $0.003-$0.011 extra movement at update times | 38/40 city×lookahead combinations significant. KMIA strongest (2.61x) | Effect is small ($0.003-0.011) vs drift ($0.536) | **Challenging.** If prices move $0.003-0.011 at model update times, the EV signal may need to overcome this noise for intraday trading. |
| 10 | `reports/research/ev_pipeline_backtest/backtest_results.csv` | Repo (data) | Full EV backtest results per trade — ground truth for comparison | 2,057 maker-positive trades, per-city breakdown, settlement outcomes | Single T-24h snapshot only | Historical data for computing T-8h prices of EV-identified brackets. |
| 11 | `reports/research/pre_event_drift_trading/drift_trading_pnl_summary.csv` | Repo (data) | Drift exit PnL by city | KPHX strongest ($0.0886/trade), KLAX weakest (-$0.0004/trade) for exit maker | Drift-only selection | Per-city drift performance + EV performance correlation analysis. |
| 12 | `reports/research/cross_strategy_calibration/full_text.md` | Repo (analysis) | Strategy ranking and fee normalization | weather_modeling ranked 2.8/5 as incomplete EV pipeline. Fillability adjustments reduce raw PnL 50-90% | Self-authored composite | **Challenging.** Combined strategy PnL may not survive fillability adjustments. |

### External / Domain Sources (5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 13 | Kalshi fee schedule (help.kalshi.com) | External (exchange) | Fee baseline for execution cost modeling | Taker: $0.0055/contract. Maker: $0.0025 rebate/contract | May change | Maker execution provides 0.25¢/contract income; crucial for intraday trade viability. |
| 14 | wethr.net/model-schedule | External (model schedule) | NWP model update times — when the market gets new information | GFS: ~5h ingestion. HRRR: ~1.4h. ECMWF: ~8h. Wethr is Kalshi data provider. | Wethr is one of several possible provider schedules | **Challenging.** If EV signal degrades between model updates, intraday exit timing must align with update schedule. Drift may be driven by model update arrivals. |
| 15 | Prediction market convergence literature (AMS journals) | External (academic) | Prediction market price convergence toward settlement | Markets converge to efficient pricing as deadline approaches, gradually (hours-long process) | Generic prediction markets, not weather-specific | Supports the drift mechanism: prices converge to efficient levels over hours, not instantly. |
| 16 | Intraday liquidity patterns — Prilo WeatherEdge | External (market analysis) | Peak liquidity hours for Kalshi weather markets | Peak volume 17-19Z (US afternoon). Wide spreads 6-10Z (US overnight/morning) | Third-party blog | T-8h entry (early morning for US cities) is during wide-spread period. T-1h exit is closer to peak liquidity. |
| 17 | Market microstructure — order book imbalance predicts short-term returns (Cont & Bouchaud) | External (academic) | Order book imbalance predicts next-millisecond-to-minute returns | Order book slope and imbalance predict near-term price direction | High-frequency literature; may not apply to hourly prediction markets | **Challenging.** If intraday price movement is driven by order book dynamics rather than fundamental information, the drift+EV combination may not work. |

### Mechanism/Settlement/Meteorology/Microstructure Sources (6 — exceeds 5 minimum)
Sources #1, #2, #8, #9, #13, #16 cover ensemble modeling, drift detection, spread dynamics, fee structure, and liquidity patterns — all mechanism-level sources.

### Challenging/Complicating Sources (4 — exceeds 3 minimum)
Sources #9 (small model-update price changes), #12 (fillability adjustments destroy PnL), #14 (EV signal may be stale between model updates), #17 (order book dynamics may dominate) all challenge or complicate the hypothesis.

### Source Count Summary
- **Total substantive sources**: 17 (meets 15 minimum for New Direction)
- **Mechanism/settlement/meteorology/microstructure/data-generation**: 6 (exceeds 5 minimum)
- **Challenging/complicating**: 4 (exceeds 3 minimum)

## Falsification Criteria

The hypothesis is falsified if:

1. **Combined PnL ≤ standalone EV pipeline PnL**: If the intraday exit version of the EV pipeline produces total maker PnL ≤ +$108.85 (the hold-to-settlement baseline), the intraday timing adds no value.

2. **Combined PnL ≤ standalone drift exit PnL**: If the EV-selected brackets with T-8h→T-1h exit produce PnL ≤ +$73.84, the EV bracket selection adds no value over naive max-drift selection.

3. **Bracket overlap ≤ 20%**: If the EV-selected brackets and the max-drift brackets overlap in <20% of cases, the two signals identify completely different trade sets and there is no "combined" strategy — they are independent.

4. **Win rate not improved**: If the combined strategy doesn't achieve >70% win rate (vs 65.8% for EV pipeline, 55-63% for drift accuracy), the combination doesn't improve trade quality.

5. **Threshold doesn't help**: If applying a joint confidence filter (both signals agree) doesn't improve per-trade PnL by at least 2x vs either signal alone (for a comparable number of trades), the ensemble overlay isn't adding value.

## Data Plan

**Primary data**: `data/processed/merged_1min/<city>_merged.csv` for all 10 gate-passing cities. These files contain 1-minute OHLC data with bid/ask close, midpoint, actual_temp, result, and model temperatures.

**Market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` for the T-24h ensemble predictions already computed (used for EV bracket selection).

**Analysis pipeline**:

1. **Load EV pipeline bracket selection**: For each city×event in the backtest_results.csv, identify which brackets had |EV| > threshold (positive EV trades).

2. **Load intraday prices**: From merged_1min data, find the bid/ask/midpoint at T-8h for each bracket (8 hours before event close/last candle).

3. **Simulate combined entry**: At T-8h, enter the EV-selected bracket at the then-current midpoint (maker fill). This is the cross between EV bracket selection and drift entry timing.

4. **Simulate exit at T-1h**: Close the position at T-1h midpoint (maker fill). Apply rebate.

5. **Track PnL by city, threshold, and signal agreement**.

6. **Compare against baselines**:
   - EV pipeline hold-to-settlement (from existing backtest: +$108.85)
   - Drift exit max-drift selection (from existing analysis: +$73.84)
   - Combined: EV selection + T-8h→T-1h exit

7. **Signal overlap analysis**: For each event, compute:
   - Which bracket has max ensemble EV?
   - Which bracket has max price drift at T-8h?
   - How often do they agree? What's the PnL when they agree vs disagree?

## Leakage Risks

1. **Lookahead from T-24h EV computation**: The EV pipeline uses the T-24h snapshot (08:00 UTC) for bracket prices. If the T-8h entry time is BEFORE 08:00 UTC for some markets, the EV signal was computed using stale prices from the next cycle. **Mitigation**: Use only events where T-8h is after the T-24h snapshot (which is most events since T-8h is typically afternoon US time for next-day settlement).

2. **Lookahead from drift computation**: The drift is computed as (price at T-1h - price at T-8h). Using T-1h for exit and T-8h for entry is correct — no lookahead because both timestamps are before settlement.

3. **Same dataset used for EV pipeline and drift analysis**: The merged_1min data was used for both the drift detection AND this combined analysis. This creates a mild in-sample overlap. **Mitigation**: Use the temporal split — train EV coefficients on 2024-2025 data, test on Jan-Jun 2026. The drift phenomenon was confirmed on the full period, so the test is on the same data but the drift mechanism is a property of market behavior, not a fitted model.

4. **Bracket survivorship bias**: The merged_1min data only contains brackets that existed and had trades. Brackets that were listed but never traded (and thus had no price data) are excluded.

## Validation Split

- **Training period**: 2024-01-01 to 2025-12-31 (Ridge coefficients, sigma estimation)
- **Test period**: 2026-01-01 to 2026-06-30 (6 months OOS)
- **Cities**: All 10 gate-passing cities (KLAX, KMIA, KATL, KBOS, KHOU, KNYC, KDCA, KSFO, KPHX, KSEA)
- **Signal correlation analysis**: Full period (the drift signal is a property of market behavior, not a fitted model)
- **Walk-forward**: Report per-month PnL to check temporal stability

## Execution Constraints

- **Entry at T-8h**: Must find the bracket in the merged_1min data at T-8h. If the bracket has no data at T-8h (too early, not yet trading), skip.
- **Exit at T-1h**: Must find the bracket at T-1h in the merged_1min data. Exit is maker fill at midpoint (rebate +$0.0025).
- **KXHIGH spread barrier**: ~70% of brackets have 100bps spread. Only brackets with spread >$0.02 at T-8h entry and T-1h exit are viable for maker execution. For this research, we test both: (a) all EV-identified brackets, and (b) only brackets with maker-viable spreads.
- **Single contract per trade**: Equal-weighted sizing. Kelly would improve but adds complexity.
- **Bracket liquidity**: Only events where the EV-identified bracket appears in the merged_1min data with valid prices.

## Result Summary

*To be filled after analysis.*
