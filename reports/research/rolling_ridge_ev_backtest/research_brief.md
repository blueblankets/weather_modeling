# Research Brief: Rolling Ridge EV Pipeline Backtest

## Mode
**New Direction** — First end-to-end backtest of the rolling Ridge ensemble inside the actual KXHIGH EV pipeline with real bracket prices, fills, and fees.

## Hypothesis
Replacing static 4-model + 0.4 HRRR blend with 120-day rolling 5-model Ridge retraining inside the full EV pipeline produces materially higher PnL than the current static baseline across 13 KXHIGH cities.

**Null hypothesis**: Rolling Ridge does not improve PnL by at least $50 (30% of $162.33 baseline) over the same historical period with the same trade rules.

## Mechanism
The v101 analysis demonstrated +0.422°F mean MAE improvement from rolling Ridge. However, MAE improvement does not directly translate to PnL improvement for two reasons:

1. **Nonlinear PnL-MAE relationship**: The EV pipeline selects brackets near the ensemble prediction ± sigma. A 0.1°F MAE improvement may shift 2-4 brackets into tradeability — or may have zero effect if price spreads swamp the signal.
2. **Bracket selection interaction**: Rolling Ridge changes the predicted temperature for each day, which shifts which brackets are flagged as tradable. Some of those shifted trades may lose money. Only the full backtest can confirm net benefit.

The v101 estimated +$227 PnL improvement using a linear elasticity model ($40 per 1°F MAE). This brief tests whether that estimate survives real bracket execution.

## Prior Repo Artifacts Consulted
1. `reports/research/rolling_ensemble_retraining/analysis_report.md` — MAE analysis, weight drift, PnL estimation
2. `scripts/research/rolling_ensemble_retraining.py` — Rolling Ridge implementation for MAE
3. `scripts/research/section_c_ev_pipeline.py` — Current static EV pipeline (functions, trade logic, Kelly sizing)
4. `strategies/weather_modeling/section_c_gate_results.csv` — All 13 cities pass Section C gate
5. `reports/research/ev_pipeline_backtest_hrrr13/` — Prior static HRRR13 backtest (+$162.33 maker)
6. `strategies/weather_modeling/ev_pipeline/` — Stored EV pipeline output CSVs
7. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market prices
8. `reports/research/online_cdf_recalibration/analysis_report.md` — Rolling bias correction (+$14.84)

## Source Register

Minimum 15 sources (New Direction). Target: 20-25.

### Category A: Prior Repo Artifacts (8 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/rolling_ensemble_retraining/analysis_report.md` | Research report | Primary evidence for rolling Ridge MAE improvement | 12/13 cities improve, mean +0.422°F, 120d window best | MAE estimated over 362d period; PnL estimated via $40/°F elasticity model | PnL must be validated with actual bracket backtest |
| 2 | `scripts/research/rolling_ensemble_retraining.py` | Analysis code | Rolling Ridge implementation pattern, feature cols, window logic | Uses 5 models (GFS/ICON/GEM/ECMWF/HRRR), standard scaler, CV alpha sweep | Uses all historical data; OOS by time but no bracket price interaction | Need to adapt this for per-day sequential prediction |
| 3 | `scripts/research/section_c_ev_pipeline.py` | EV pipeline code | Existing EV pipeline with full bracket execution logic | 1272 lines; supports historical mode with ECMWF archive data, per-bracket CDF EV, Kelly sizing, gate filter, maker/taker | Uses static Ridge coefficients loaded from JSON | Base for creating rolling variant; can reuse ~80% of code |
| 4 | `strategies/weather_modeling/ev_pipeline/ev_pipeline_historical_latest.csv` | Historical backtest output | Prior backtest results for comparison | +$162.33 maker PnL across 13 cities with static Ridge (HRRR13) | Static only; no rolling variant ever tested in EV pipeline | Benchmark for rolling Ridge comparison |
| 5 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Research report | Detailed per-city PnL breakdown for static HRRR13 | 13/13 cities profitable; KLAX leads at $23.39, KDEN at $5.01 | PnL figures from prior experiment with different data range | Per-city PnL distribution defines improvement targets |
| 6 | `reports/research/online_cdf_recalibration/analysis_report.md` | Research report | Prior EV pipeline improvement (+$14.84) via rolling bias correction | Rolling bias correction improves PnL by +9.1% | Separate code path; rolling Ridge subsumes this | Rolling Ridge should outperform bias-only correction |
| 7 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data | T-24h bracket prices for all 13 cities | 181 days of per-bracket bid/ask/floor/cap/ground truth | Data range depends on collection schedule; not all events have full bid/ask | Source data for the backtest; must filter to events with ECMWF archive overlap |
| 8 | `data/external/ecmwf_archive/` | Model data | 4-model historical ensemble (GFS/ICON/GEM/ECMWF) | Daily temperature predictions in °C, convertible to °F | GEM has fewer rows (~579 vs 909); ECMWF IFS04 vs IFS025 need fallback | Feature data for both static and rolling Ridge predictions |

### Category B: Mechanism/Meteorology/Microstructure Sources (7 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `resources/meteorology/full_text.md` | Meteorology resource | Station-specific temperature regimes for failing cities | KDEN +1.211F gap due to elevation mismatch, KORD lake breeze + UHI, KPHL data-limited but improvement stalls | Written before HRRR integration — some gate failures now resolved | Rolling Ridge effect may differ by city microclimate |
| 10 | `resources/market_mechanics/rounding_and_settlement.md` | Market mechanics | Settlement rules affect bracket boundaries | Kalshi rounds to nearest 0.5°F for settlement; bracket floors/caps define exact payoff boundaries | Settlement details are accurate as of last verification | Bracket EV calculation must use exact floor/cap |
| 11 | `resources/market_mechanics/model_schedule_and_timing.md` | Market mechanics | Forecast model update schedule affects T-24h data freshness | GFS runs 4x/day, ECMWF 2x/day, HRRR hourly but daily max lags | Timing may have shifted with model upgrades | Rolling Ridge uses same forecast runs as static, so timing is controlled |
| 12 | `reports/research/model_spread_sigma_mispricing/analysis_report.md` | Research report | Prior work on ensemble spread vs market pricing | Spread→|delta_mu| correlation r=0.21 pooled; KPHL r=0.46 | Failed as trading edge; directional bias strategy lost | Rolling Ridge may improve delta_mu estimation indirectly |
| 13 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Research report | Maker order adverse selection resolved | 7.5% of fills show adverse midpoint movement; +$0.0419/trade | Tested on 179K simulated order attempts | Maker execution assumption is valid for EV pipeline backtest |
| 14 | `resources/kalshi_weather_markets/full_text.md` | Market structure | Contract definitions, settlement timing, station mapping | KXHIGH series defines "daily maximum temperature" as highest hourly reading | Station assignment specific to each city ticker | Ensures correct station→market mapping |
| 15 | `reports/research/mu_k_estimation_improvement/analysis_report.md` | Research report | Mu_k estimation method comparison | Probability-weighted mean reduces MAE by 1.6% vs midpoint | Mu_k estimation is upstream of EV pipeline; not directly affected by rolling Ridge | Rolling Ridge improves ensemble prediction, not mu_k estimation |

### Category C: Challenging/Complicating Sources (5 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 16 | `reports/research/regime_aware_weighted_ensemble/analysis_report.md` | Research report | Prior ensemble weighting attempt REJECTED | Best regime method wins only 5/13 cities (38%) | Regime splitting uses discrete bins; rolling Ridge is continuous | Rolling Ridge succeeded where regime splitting failed — confirms continuous > discrete |
| 17 | Kalshi fees (API docs) | Market microstructure | Kalshi fee structure affects EV threshold | 0.5% taker fee; maker fee is 0% | Fee structure may change; check latest Kalshi docs | Fee impact is small but not zero; included in net EV calculation |
| 18 | KXHIGH liquidity analysis (spread data) | Market microstructure | Spread distribution affects tradeability | ~70-75% of brackets have spread > 1¢, limiting tradeability | Spread data varies by city and time to settlement | Rolling Ridge changes which brackets are selected — may shift toward wider-spread brackets |
| 19 | `reports/research/ev_cdf_calibration/analysis_report.md` | Research report | CDF calibration quality | N(mu, sigma) CDF BSS = -0.211 (falsified for absolute probability) | EV ranking robust to sigma ±50%; bracket selection edge survives | Rolling Ridge changes mu, not sigma — CDF calibration issue is independent |
| 20 | `strategies/weather_modeling/status.md` | Strategy status | Current deployment status of EV pipeline | Pipeline validated, not deployed. Pending authorization. | Status may change if user approves deployment | Rolling Ridge should be validated before deployment, not after |

**Total sources**: 20 (meets 15 minimum; targets 25 for broad topic)
**Mechanism/meteorology/microstructure sources**: 7 (exceeds 5 minimum)
**Sources challenging hypothesis**: 5 (exceeds 3 minimum)

## Falsification Criteria
1. **F1 (Primary)**: Rolling Ridge PnL improvement < $50 (< 30% of $162.33 baseline) in maker execution mode. → Reject hypothesis that rolling Ridge materially improves EV pipeline.
2. **F2**: Rolling Ridge PnL is lower than static in maker execution for ≥ 7/13 cities. → Reject; rolling Ridge harms as many cities as it helps.
3. **F3**: Rolling Ridge reduces number of tradable events compared to static (fewer brackets meeting |EV| > 8¢ threshold). → Reject; fewer trades means less opportunity.
4. **F4**: Rolling Ridge permutation test p-value > 0.10 (PnL not significantly different from noise). → Reject; edge not statistically significant.
5. **F5**: PnL elasticity ($ per °F MAE improvement) from rolling Ridge is less than $10 per °F (vs estimated $40/°F). → Reject linear estimate as over-optimistic.

## Data Plan
- **Data source**: ECMWF archive (`data/external/ecmwf_archive/*_ecmwf.csv`) for 4-model temps + HRRR data from `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` + ACIS ground truth
- **Market prices**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` for T-24h bracket prices
- **Date range**: Overlap of ECMWF archive (2024-01 to 2026-06) and market data (2026-01 to 2026-06)
- **OOS test period**: 2025-07-01 to 2026-06-27 (same as v101 rolling Ridge analysis)
- **Observation constraint**: All data available at T-24h (no lookahead)

## Leakage Risks
1. **Sequential training leakage**: Rolling Ridge retrains on days before the target date. Strict chronological ordering prevents lookahead — but if ECMWF archive has data timestamps later than T-24h, the model temps may include updates. **Mitigation**: Use only the first model run available before T-24h for each date.
2. **Sigma estimation**: Current sigma estimates use ALL historical data. If sigma is estimated on data that includes the test period, this is leakage. **Mitigation**: Test uses fixed pre-computed sigma (already exists in section_c_sigma_estimates.json).
3. **HRRR data freshness**: HRRR data is from a saved raw CSV (reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv). The HRRR hourly cycle means T-24h daily max forecasts are available ~12-18h before settlement. **Mitigation**: Use only HRRR data dated before the prediction date.

## Validation Split
- **Train/validation**: For each prediction day, the rolling Ridge uses the preceding 120 days as training. Within those 120 days, internal 80/20 split selects the Ridge alpha.
- **Test period**: 2025-07-01 to 2026-06-27 (362 days) — identical to v101 for direct comparison.
- **Per-day OOS**: Each day's prediction is strictly out-of-sample (model trained only on data before that day).
- **Walk-forward character**: The 120-day window rolls forward one day at a time. This is walk-forward validation by construction.

## Execution Constraints
- **Market**: KXHIGH daily high temperature contracts for 13 cities
- **Execution**: Maker fills at midpoint (as validated by v88 adverse selection analysis for KXHIGH)
- **Fees**: Kalshi fee 0.5% taker, 0% maker
- **Spread**: Minimum 5¢ spread threshold for tradeability
- **Safety margin**: 10% on EV (standard pipeline setting)
- **Minimum EV**: |EV| > 8¢ (net of spread + fees + margin)
- **Kelly fraction**: 25% (conservative)
- **Gate filter**: ON (only trade cities that pass Section C — currently all 13 pass)
