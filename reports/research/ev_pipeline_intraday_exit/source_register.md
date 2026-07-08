# Source Register: EV Pipeline with Intraday Entry/Exit Timing

**Mode**: New Direction
**Date**: 2026-07-07
**Analyst**: Single-agent arc

## Source Count Summary

| Category | Count | Requirement | Status |
|----------|-------|-------------|--------|
| Total substantive sources | 17 | 15 minimum | ✓ Exceeds |
| Mechanism/settlement/meteorology/microstructure/data-generation | 6 | 5 minimum | ✓ Exceeds |
| Challenging/complicating hypothesis | 4 | 3 minimum | ✓ Exceeds |

## Full Source Register

### Repo/Existing Research Sources (12)

| # | URL or repo path | Source type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/ev_pipeline_backtest/analysis_report.md` | Repo analysis report | Core EV pipeline results — baseline for comparison | +$108.85 maker PnL across 10 cities, hold-to-settlement from T-24h snapshot | Self-authored; no intraday exit modeled | Baseline for comparison. Combined strategy must beat +$108.85. |
| 2 | `reports/research/pre_event_drift_trading/analysis_report.md` | Repo analysis report | Drift exit strategy results — second baseline | T-8h→T-1h exit generates +$73.84 maker, 1,589 trades across 10 cities | Self-authored; naive max-drift selection | Second baseline. Combined strategy must beat +$73.84 + improved bracket selection. |
| 3 | `scripts/research/ev_pipeline_historical_backtest.py` | Repo code | EV backtest implementation — can be adapted for intraday entry | Uses 4-model Ridge, sigma, CDF-based P(hit) | No intraday price information in this script | Framework for combined test. Need to hook into intraday 1-min data. |
| 4 | `scripts/research/pre_event_drift_trading_pnl_v2.py` | Repo code | Drift PnL simulation — can be adapted for EV signal overlay | Groups brackets by event, computes drift, simulates T-8h→T-1h exit | Drift-only selection | Framework for overlay. Replace max-drift with EV selection. |
| 5 | `reports/research/pre_event_price_drift/analysis_report.md` | Repo analysis report | v81 drift detection — confirms drift is real across all cities | Max-drift bracket correct 41-63% vs 16.7% random. Drift present from T-8h | 5-6 months data | Drift is real and consistent. Combined with EV selection, accuracy should increase. |
| 6 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo data | Per-city sigma for CDF probability computation | Sigma 0.77F (KLAX Jul) to 3.2F (KDCA Mar) | Monthly sigma uses ~60-93 days/month | Critical for bracket probability estimation in combined strategy. |
| 7 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Repo data | 4-model Ridge coefficients per city | GFS dominates most cities (e.g., KLAX 94%) | Trained on 2024-2025 OOS | Ensemble temperature prediction for bracket selection. |
| 8 | `reports/research/market_making/status.md` | Repo analysis | Spread dynamics and KXHIGH 100bps barrier | ~70% of brackets have spread = 1¢ (100bps). Only 25-30% maker-viable | ~30 min live data | Execution constraint: may limit brackets available for maker entry. |
| 9 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Repo analysis report | Price response at model update times: $0.003-$0.011 extra movement | 38/40 city×lookahead significant. KMIA 2.61x null. Effect $0.003-$0.011 | 1-min merged data, 10 cities | Challenging. Small price changes at model updates may add noise to intraday entry timing. |
| 10 | `reports/research/ev_pipeline_backtest/backtest_results.csv` | Repo data | Full EV backtest — 2,057 tradeable records | Per-trade: city, date, bracket, EV, settle_pnl | T-24h snapshot only | Ground truth for EV bracket identification. Need T-8h prices for same brackets. |
| 11 | `reports/research/pre_event_drift_trading/drift_trading_pnl_summary.csv` | Repo data | Drift exit PnL by city and threshold | KPHX strongest ($0.0886/trade), KLAX weakest (-$0.0004/trade) exit maker | Drift-only selection | Per-city drift characteristics — which cities might benefit most from EV overlay. |
| 12 | `reports/research/cross_strategy_calibration/full_text.md` | Repo analysis report | Strategy ranking and PnL distortions from fillability | weather_modeling ranked 2.8/5; fillability adjustments reduce raw PnL 50-90% | Self-authored composite score | Challenging. Combined PnL may not survive realistic fill adjustments. |

### External / Domain Sources (5)

| # | URL or repo path | Source type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 13 | Kalshi fee schedule (help.kalshi.com/fees) | External exchange docs | Fee baseline: taker 0.55¢, maker rebate 0.25¢ per contract | Round-trip maker: +$0.005 (rebate income). Taker: -$0.011 | May change | Maker execution provides fee income that supports intraday trade viability. |
| 14 | wethr.net/model-schedule | External model schedule | NWP model update windows — when new data reaches Kalshi | GFS ~5h, HRRR ~1.4h, ECMWF ~8h ingestion | Wethr is one provider; schedule may vary | Challenging. EV signal may be strong immediately after model updates and weak between them. Intraday timing may need to align with update schedule. |
| 15 | AMS prediction market convergence literature | External academic | Prediction markets converge to efficient pricing as deadline approaches | Convergence is gradual over hours | Generic prediction market lit, not Kalshi-weather specific | Supports drift mechanism: prices converging over hours isn't anomalous. |
| 16 | Prilo WeatherEdge — Kalshi intraday liquidity | External market analysis | Peak liquidity hours for Kalshi weather | Peak 17-19Z (noon-2pm US). Wide spreads 6-10Z (overnight/early morning) | Third-party blog | T-8h entry for next-day settlement is during wide-spread period. T-1h exit is closer to peak liquidity — better execution. |
| 17 | Market microstructure literature — order book imbalance (Cont et al.) | External academic | Order book imbalance predicts short-term returns | Order book slope predicts next-ms-to-minute returns | HFT lit; may not apply to hourly prediction markets | Challenging. If price moves are driven by order flow, not fundamental info, the ensemble-based drift+EV hypothesis may fail. |

### Mechanism/Settlement/Meteorology/Microstructure/Data-Generation Sources (≥5 minimum)

| # | Source | Mechanism covered |
|---|--------|-------------------|
| 1 | EV pipeline backtest | Temperature ensemble modeling → bracket probability → EV |
| 2 | Pre-event drift analysis | Intraday price drift toward settlement outcome |
| 8 | Market making status | Spread dynamics, 100bps barrier, maker execution viability |
| 9 | Forecast assimilation | Model update → price response mechanism |
| 13 | Kalshi fee schedule | Maker/taker fee structure, execution cost mechanics |
| 16 | Intraday liquidity patterns | Liquidity and spread variation by time of day |

### Challenging/Complicating Sources (≥3 minimum)

| # | Source | How it challenges the hypothesis |
|---|--------|----------------------------------|
| 9 | Forecast assimilation | Small price changes at model update times ($0.003-$0.011) may add noise to intraday signals, making the combined strategy noisier |
| 12 | Cross-strategy calibration | Fillability adjustments can destroy 50-90% of raw PnL. If the combined strategy requires specific brackets at specific times, fill risk may be worse than either baseline |
| 14 | Wethr model schedule | The EV signal may be strongest immediately after model updates and decay between them. Intraday entry at T-8h may miss the optimal signal window. If drift is entirely model-update-driven, the "independent" EV+drif signal is actually measuring the same thing twice |
| 17 | Order book microstructure | If intraday price movements are dominated by order flow dynamics rather than fundamental weather information, the ensemble-based EV signal may be orthogonal to the price mechanism that creates drift, making combination meaningless |
