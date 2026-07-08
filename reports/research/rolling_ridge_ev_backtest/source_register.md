# Source Register: Rolling Ridge EV Pipeline Backtest

## Mode: New Direction

### Source Counts
- **Total substantive sources**: 20 (meets 15 minimum for New Direction)
- **Mechanism/meteorology/microstructure/data-generation sources**: 7 (exceeds 5 minimum)
- **Sources challenging/complicating hypothesis**: 5 (exceeds 3 minimum)

---

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Research report | Primary evidence for rolling Ridge MAE improvement | 12/13 cities improve, mean +0.422°F, 120d window best | MAE estimated over 362d period; PnL estimated via $40/°F elasticity model | PnL must be validated with actual bracket backtest |
| 2 | `scripts/research/rolling_ensemble_retraining.py` | Analysis code | Rolling Ridge implementation pattern, feature cols, window logic | Uses 5 models (GFS/ICON/GEM/ECMWF/HRRR), standard scaler, CV alpha sweep | Uses all historical data; OOS by time but no bracket price interaction | Need to adapt this for per-day sequential prediction inside EV pipeline |
| 3 | `scripts/research/section_c_ev_pipeline.py` | EV pipeline code | Existing EV pipeline with full bracket execution logic | 1272 lines; historical mode with ECMWF archive, per-bracket CDF EV, Kelly sizing, gate filter | Uses static Ridge coefficients from JSON | Base for creating rolling variant; can reuse ~80% of code |
| 4 | `strategies/weather_modeling/ev_pipeline/ev_pipeline_historical_latest.csv` | Historical backtest output | Prior static backtest results | +$162.33 maker PnL across 13 cities with static Ridge (HRRR13) | Static only; no rolling variant tested | Benchmark for rolling Ridge comparison |
| 5 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Research report | Per-city PnL breakdown for static HRRR13 | 13/13 cities profitable; KLAX $23.39, KDEN $5.01 | Different data range from v101 | Per-city PnL distribution defines improvement targets |
| 6 | `reports/research/online_cdf_recalibration/analysis_report.md` | Research report | Prior EV pipeline improvement via rolling bias correction | Rolling bias correction +$14.84 (+9.1%) | Separate code path; rolling Ridge subsumes this | Rolling Ridge should outperform bias-only correction |
| 7 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data | T-24h bracket prices for all 13 cities | 181 days of per-bracket bid/ask/floor/cap/ground truth | Data range depends on collection schedule | Source data for the backtest |
| 8 | `data/external/ecmwf_archive/` | Model data | 4-model historical ensemble (GFS/ICON/GEM/ECMWF) | Daily temperature predictions in °C | GEM has fewer rows (~579 vs 909) | Feature data for both static and rolling Ridge |
| 9 | `resources/meteorology/full_text.md` | Meteorology resource | Station-specific temperature regimes | KDEN gap due to elevation mismatch, KORD lake breeze | Written before HRRR integration | Rolling Ridge effect may differ by city microclimate |
| 10 | `resources/market_mechanics/rounding_and_settlement.md` | Market mechanics | Settlement rules affect bracket EV boundaries | Kalshi rounds to nearest 0.5°F; floor/cap define exact payoffs | Details accurate as of last verification | Bracket EV calculation must use exact floor/cap |
| 11 | `resources/market_mechanics/model_schedule_and_timing.md` | Market mechanics | Forecast update schedule affects T-24h data freshness | GFS 4x/day, ECMWF 2x/day, HRRR hourly | Timing may shift with model upgrades | Rolling Ridge uses same forecast runs as static |
| 12 | `reports/research/model_spread_sigma_mispricing/analysis_report.md` | Research report | Spread vs market pricing analysis | Spread→|delta_mu| correlation r=0.21 pooled | Failed as trading edge | Rolling Ridge may improve delta_mu estimation indirectly |
| 13 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Research report | KXHIGH maker adverse selection resolved | 7.5% adverse fills; +$0.0419/trade | 179K simulated orders | Maker execution assumption is valid |
| 14 | `resources/kalshi_weather_markets/full_text.md` | Market structure | Contract definitions, station mapping | KXHIGH = daily max temperature from official station | Station assignment per city ticker | Ensures correct station→market mapping |
| 15 | `reports/research/mu_k_estimation_improvement/analysis_report.md` | Research report | Mu_k estimation comparison | Probability-weighted mean reduces MAE 1.6% vs midpoint | Upstream of EV pipeline | Rolling Ridge improves ensemble prediction, not mu_k |
| 16 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Research report | Prior ensemble weighting REJECTED | Best regime method wins 5/13 cities (38%) | Discrete vs continuous | Rolling Ridge succeeded where regime splitting failed |
| 17 | Kalshi fee structure (internal docs) | Market microstructure | Fee structure affects EV threshold | 0.5% taker fee, 0% maker fee | May change | Fee impact included in net EV |
| 18 | KXHIGH spread analysis (internal data) | Market microstructure | Spread distribution limits tradeability | ~70-75% of brackets have spread > 1¢ | Varies by city and time | Rolling Ridge may shift bracket selection toward wider spreads |
| 19 | `reports/research/ev_cdf_calibration/analysis_report.md` | Research report | CDF calibration quality | N(mu, sigma) CDF BSS = -0.211 | EV ranking robust to sigma ±50% | Rolling Ridge changes mu, not sigma — issue independent |
| 20 | `strategies/weather_modeling/status.md` | Strategy status | Current deployment status | Pipeline validated, not deployed | May change with user authorization | Rolling Ridge should be validated before deployment |
