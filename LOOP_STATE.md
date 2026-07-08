# Loop State

Date: 2026-07-08 (update — Hourly-Gap delta_mu Prediction COMPLETED)

## Loop Control Guardrail

Workers must not create successor Kanban tasks. This task completes a self-contained research arc without handoff.

## Completed Work

### Hourly-Gap delta_mu Prediction (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First test of whether the discrepancy between hourly-derived daily max and model-supplied daily max (the "hourly gap") predicts the market's implied temperature error (delta_mu).

**Result**: **HYPOTHESIS CONFIRMED — All 4 falsification criteria pass.** The hourly gap has a consistent positive correlation with delta_mu across 11/13 cities (mean GFS Spearman +0.217). Strongest cities: KPHX (Ridge R²=+0.154, XGBoost R²=+0.158, 62.7% directional accuracy), KSEA (Ridge R²=+0.104, strong quintile separation 2.50°F vs 1.24°F, p=0.014), KSFO (Ridge R²=+0.076). High-gap events have 0.39°F higher |delta_mu| than low-gap events (1.845°F vs 1.455°F).

#### Key findings
1. **Correlation is consistent and directional**: Mean GFS Spearman = +0.217 across 13 cities, 11/13 significant at p<0.10. Always positive direction (larger hourly gap → market under-estimated temp).
2. **Signal is orthogonal to v103 error persistence features**: v103 found KLAX signal (R²=+0.505). This study finds KPHX, KSEA, KSFO signal. Different cities, different feature families — combined model could be stronger.
3. **Linear models beat tree models here**: Ridge R² positive for 7/13 cities. XGBoost overfits on only 4 features (positive for 1/13). Opposite of v103 where tree models beat linear.
4. **High-gap events identify larger market errors**: 0.39°F (26.8%) higher |delta_mu| on high-gap quintile events. KDEN shows the largest absolute separation (2.77°F vs 1.38°F, p=0.010).
5. **KPHX is the standout city**: Desert diurnal cycle creates consistent forecast artifact (GFS supplied max -1.25°F below hourly-derived max). Market inherits the cold bias.
6. **Do NOT deploy standalone**: Max R² +0.158 is too low for standalone delta_mu trading. Use as EV pipeline overlay or combined feature.

#### Files
- `reports/research/hourly_gap_delta_mu_prediction/research_brief.md`
- `reports/research/hourly_gap_delta_mu_prediction/source_register.md` (15 sources)
- `reports/research/hourly_gap_delta_mu_prediction/analysis_report.md`
- `reports/research/hourly_gap_delta_mu_prediction/hourly_gap_features.csv`
- `reports/research/hourly_gap_delta_mu_prediction/per_city_results.csv`
- `scripts/research/hourly_gap_delta_mu_prediction.py`

### Hourly-to-Daily Aggregation for Ensemble Improvement (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First test of whether computing daily max temperatures from hourly forecast trajectories (max of hourly GFS and ICON forecasts) improves the 5-model rolling Ridge ensemble MAE and EV pipeline PnL over the current approach of model-supplied daily max temps.

**Result**: **HYPOTHESIS CONFIRMED — Hourly-derived daily max improves rolling Ridge ensemble MAE for 10/13 KXHIGH cities. Mean ΔMAE: +0.0419°F (+4.05%). Binomial sign test p=0.0461 (significant).**

#### Key findings
1. **Hourly-derived vs model-supplied daily max differ by 1.24°F (GFS) and 0.86°F (ICON) on average** — the model-supplied daily max is NOT the same as max of hourly forecasts. The difference is large enough to matter.
2. **10/13 cities improve** with hourly-derived temps. Estimated EV pipeline PnL impact: +$107 (+6.8% on top of $1,580 rolling Ridge baseline).
3. **Strongest improvements**: KSEA (+14.61%, p=0.0000), KHOU (+9.32%, p=0.0000), KPHL (+9.49%, p=0.0005) — all cities with strong diurnal timing effects (marine layer, coastal stratus).
4. **3 neutral/slightly negative**: KSFO (-2.7%, p=0.93), KPHX (-0.78%, p=0.57), KORD (0.00%, p=1.0) — diurnal timing patterns not captured by GFS/ICON hourly alone.
5. **All 4 falsification criteria pass**: F1 (diff > 0.3°F), F2 (≥8/13 cities improve), F3 (PnL > $10), F4 (no city degrades > 0.1°F).
6. **Low deployment cost**: Hourly data already exists for 20 cities. Replace GFS/ICON daily max before each rolling Ridge retrain. No new API calls needed.

#### Files
- `reports/research/hourly_to_daily_ensemble_improvement/research_brief.md`
- `reports/research/hourly_to_daily_ensemble_improvement/source_register.md` (15 sources)
- `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md`
- `reports/research/hourly_to_daily_ensemble_improvement/hourly_vs_supplied_daily_max_comparison.csv`
- `reports/research/hourly_to_daily_ensemble_improvement/rolling_ridge_mae_comparison_hourly.csv`
- `scripts/research/hourly_to_daily_ensemble_improvement.py`

### Cross-Signal Fusion: EV Pipeline + Volume (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First systematic test of combining the two strongest confirmed strategies on the same cities/events. Tested whether the rolling Ridge EV pipeline ($1,580.51 maker) and buy_highest_vol ($96.99 on core 13) select orthogonal brackets for the same event.

**Result**: **HYPOTHESIS PARTIALLY CONFIRMED — Signals ARE partially orthogonal (47.5% disagree), and combined PnL reaches $1,702.83 (+$122.31, +7.7% over EV pipeline alone).** However, overlap rate of 52.5% is higher than the hypothesized <30% — the EV pipeline already captures the highest-volume bracket for most events.

#### Key findings
1. **52.5% overlap**: For 1,025/1,952 common events, the highest-volume bracket is already in the EV pipeline's trade set. For 927 events (47.5%), it is not — these add genuine value.
2. **Combined PnL: +$1,702.83** — $122.31 improvement over EV pipeline alone. Modest but real.
3. **Volume signal better when it DISAGREES** with EV pipeline (p=0.0000). When same bracket: volume avg -$0.0247 (ask entry kills edge). When different: volume avg +$0.1224 (profitable).
4. **215 volume-only events** (no EV trades) contribute +$8.85.
5. **Per-city overlap varies** from 26.0% (KLAX) to 68.0% (KPHX) — deploy fusion city-selectively.
6. **Placebo test**: p=0.002, Z=8.39 — volume signal strongly significant.

#### Files
- `reports/research/signal_fusion_ev_volume/research_brief.md`
- `reports/research/signal_fusion_ev_volume/source_register.md` (20 sources)
- `reports/research/signal_fusion_ev_volume/analysis_report.md`
- `reports/research/signal_fusion_ev_volume/combined_pnl.csv`
- `reports/research/signal_fusion_ev_volume/city_overlap.csv`
- `reports/research/signal_fusion_ev_volume/summary.json`
- `reports/research/signal_fusion_ev_volume/placebo_results.json`
- `scripts/research/signal_fusion_ev_volume.py`
- `scripts/research/signal_fusion_placebo.py`

### Pure Market Bracket Selection — 7 Non-Model Cities (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First test of weather-forecast-free bracket selection using only market-observable features (price, volume, spread structure, bracket rank) on the 7 KXHIGH cities that have NO weather model data (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio).

**Result**: **HYPOTHESIS STRONGLY CONFIRMED — buy_highest_vol generates +$237.94 maker across all 20 KXHIGH cities (p=0.001, Z=15.18). Cross-city tail selling (sell_rank3_low_vol) validates on 7 extra cities (+$71.07).**

#### Key findings
1. **buy_highest_vol is the most powerful pure-market strategy found**: Buy the bracket with the highest total_volume at T-24h. Extra 7 cities: +$140.95 (p=0.001). All 20 cities: +$237.94. 17/20 cities positive.
2. **Signal is strongest on low-information cities**: Extra 7 cities ($0.13/trade) outperform core 13 ($0.045/trade) — less efficient pricing creates bigger edge.
3. **Cross-city tail selling (sell_rank3_low_vol) validates on untested cities**: +$71.07 across 7 cities (85% WR), independently confirming prior Sharpe 4.97 finding.
4. **Pure-market classification fails**: Logistic regression below 83.3% baseline — edge comes from asymmetric payoff, not bracket prediction accuracy.
5. **Mechanism is informed trader accumulation**: The bracket with highest volume at T-24h is the one informed traders have been buying. Asymmetric payoff (win = +$0.64, lose = -$0.27) drives positive EV.

#### Files
- `reports/research/pure_market_bracket_selection_7cities/research_brief.md`
- `reports/research/pure_market_bracket_selection_7cities/source_register.md` (15 sources)
- `reports/research/pure_market_bracket_selection_7cities/analysis_report.md`
- `reports/research/pure_market_bracket_selection_7cities/aggregate_results.csv`
- `reports/research/pure_market_bracket_selection_7cities/per_city_results.csv`
- `scripts/research/pure_market_bracket_selection_7cities.py`

### Ensemble Error Persistence → Market Misprediction Transfer (New Direction) — COMPLETED 2026-07-08
**Mode**: New Direction — First test of whether the ensemble's recent prediction errors (lagged 1-7 days, rolling MAE, error streaks) predict the market's implied temperature error (delta_mu) using Ridge, XGBoost, and GBM with walk-forward validation.

**Result**: **HYPOTHESIS PARTIALLY CONFIRMED — delta_mu IS predictable for some cities with tree-based models, but cross-sectional signal is too weak for standalone trading.**

#### Summary
- **Best city**: KLAX — XGBoost achieves R²=+0.505, directional accuracy 64.6%, +$14 simple PnL (48 trades)
- **Best model**: XGBoost — mean R²=-0.053 (5/9 cities positive), mean Acc=53.3%, pooled PnL=+$38
- **First positive R² ever for delta_mu prediction**: Prior attempts (Tier C physical features, model-spread features) both showed 0% or negative R²; this is the first demonstration that delta_mu has any predictable component
- **Tree models > Ridge**: XGBoost captures nonlinear threshold effects (error streaks + ensemble spread interactions) that Ridge cannot
- **Pooled PnL of +$38 is too small for standalone trading** after Kalshi execution costs

#### Key findings
1. **Lagged ensemble errors contain predictive information for market error** — the mechanism is real: when the ensemble overpredicts for 3+ days, the market's mu_k shows a similar bias
2. **Nonlinear threshold effects are critical**: The relationship between error streaks and delta_mu is not linear — small single-day errors are ignored, multi-day streaks trigger market re-pricing
3. **Signal is city-specific**: KLAX shows the strongest and most consistent signal (persistent marine-layer regime creates longer error streaks). KORD and KPHL show marginal signal. KDCA, KMIA, KSFO show no signal.
4. **Delta_mu prediction is NOT dead for all approaches** — prior work declared it rejected because only linear models were tested on static features. Temporal features + tree models find a real (if small) signal.

#### Files
- `reports/research/ensemble_to_market_error_transfer/research_brief.md`
- `reports/research/ensemble_to_market_error_transfer/source_register.md` (19 sources)
- `reports/research/ensemble_to_market_error_transfer/analysis_report.md`
- `reports/research/ensemble_to_market_error_transfer/rolling_ridge_predictions.csv`
- `reports/research/ensemble_to_market_error_transfer/delta_mu_prediction_results.csv`
- `reports/research/ensemble_to_market_error_transfer/delta_mu_trades_all.csv`
- `scripts/research/ensemble_to_market_error_transfer.py`
- `scripts/research/delta_mu_trading_backtest.py`

### Rolling Ridge EV Pipeline Backtest (New Direction) — COMPLETED 2026-07-08
**[COMPLETED 2026-07-08]** First end-to-end EV pipeline backtest with 120-day rolling 5-model Ridge retraining using real bracket prices across 13 KXHIGH cities. Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 → **+$83.03 (+5.5%)**, paired permutation p=0.0000.

#### Files
- `reports/research/rolling_ridge_ev_backtest/research_brief.md`
- `reports/research/rolling_ridge_ev_backtest/source_register.md` (20 sources)
- `reports/research/rolling_ridge_ev_backtest/comparison_report.md`
- `reports/research/rolling_ridge_ev_backtest/rolling_ridge_ev_latest.csv`
- `reports/research/rolling_ridge_ev_backtest/static_ev_latest.csv`
- `scripts/research/rolling_ridge_ev_backtest.py`

## Automated (Do Not Touch)
- Jul 7 settlement monitoring (passive)
- Jul 9+ event availability checks (passive)
- GFS vs Market signal monitor (cron job, daily 14:00 PST)
- Forecast assimilation collector (cron job, every 60m)
- Rolling Ridge weekly retrain (NEEDS CRON — deploy once approved — v102 CONFIRMED ready)
