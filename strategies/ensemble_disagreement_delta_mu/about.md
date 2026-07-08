# Ensemble Disagreement → Delta Mu Prediction

## About This Strategy

### Hypothesis
The spread (standard deviation) of individual NWP model temperature forecasts within the 4/5-model ensemble predicts the **magnitude and direction** of the market's implied temperature error (delta_mu = actual_temp - market_mu_k).

### Status
**Rejected** — correlation confirmed (r=0.21 pooled, up to r=0.46 per-city) but trading edge fails (maker PnL -$3.14 whole-sample, not significant OOS). The signal is real in temperature space but too weak to survive bracket-level execution costs.

### What Was Tested
- Correlation of ensemble spread vs |delta_mu| across 12 KXHIGH cities (1,974 events)
- Directional sign consistency on high-spread days (> median spread)
- Backtest: trade YES/NO on predicted delta_mu direction with maker execution

### Key Findings
1. **6/12 cities** show significant spread→error correlation (KPHL r=0.46, KBOS r=0.37, KDCA r=0.32, KMIA r=0.28, KSFO r=0.28, KLAX r=0.25)
2. **4 cities** have significant directional bias on high-spread days: KBOS (+0.77°F, p=0.012), KHOU (-0.67°F, p=0.004), KSFO (+0.70°F, p=0.018), KMIA (+0.30°F, p=0.021)
3. **Trading fails**: -$3.14 maker PnL whole-sample, OOS +$2.14 (not significant)
4. **Mechanism is coastal**: 7 coastal cities r=0.24, 5 inland cities r=0.11

### Why It Failed
- The signal is too weak for bracket-level execution. Correct direction 63-72% but per-trade EV is ~$0.01-0.02 — consumed by spreads ($0.02-0.08) and fees ($0.0055).
- Being right about temperature direction ≠ being right about which bracket settles
- Maker execution at 1/3 inside spread is unreliable at 2-minute snapshots

### What This Replaces / Supersedes
- **Supersedes nothing directly** — this was a New Direction that was not previously tested
- **Related to** `weather_model_error_lax_t24h` (which tested physical features for delta_mu prediction — also failed, but via a different mechanism)
- **Related to** `gfs_vs_market_disagreement` (which trades the binary discrepancy signal, not delta_mu itself)

### Data Sources
- Event-level delta_mu from `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/event_level_results.csv`
- Market prices from `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`
- Ensemble features from Open-Meteo models + ECMWF archive

### Files Created
| File | Description |
|------|-------------|
| `research_brief.md` | Full research brief (18 sources) |
| `source_register.md` | Source register with 18 sources |
| `analysis_report.md` | Full analysis report |
| `run_analysis.py` | Analysis script |
| `spread_vs_abs_delta_correlations.csv` | Per-city correlation results |
| `trade_log.csv` | Full sample trade log (226 trades) |
| `oos_trade_log.csv` | OOS time-split trade log (127 trades) |
| `analysis_summary.json` | Machine-readable summary |
