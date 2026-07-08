# Experiment Log — Ensemble Disagreement → Delta Mu

---

## 2026-07-07 Ensemble Disagreement as Predictor of Market Temperature Error (New Direction)

### Mode
New Direction — First-ever test of ensemble disagreement features (model spread, directional bias, individual model deviations) as predictors of the market's implied temperature error (delta_mu).

### Hypothesis
Ensemble spread predicts |delta_mu| magnitude and sign, because the Kalshi market underweights asymmetric model disagreement on high-uncertainty days.

### Prior Context
- `weather_model_error_lax_t24h` failed with physical regime features (0% improvement)
- `model_spread_sigma_mispricing` found spread→sigma_k correlation r=0.201
- v95/v96 found directional bias on high-spread days (KBOS +1.70F, KHOU -1.08F)

### Inputs
- 1,974 events across 12 KXHIGH cities (Jan-Jun 2026)
- Event-level: mu_k (pw_mean), model_spread_f, delta_mu
- Market: T-24h bid/ask prices, bracket structure
- 18 sources in source register (6 mechanism, 3 challenging)

### Results

**Step 1 — Correlation**: Pooled r=0.2079 (spread vs |delta_mu|). 6/12 cities significant (KPHL 0.46, KBOS 0.37, KDCA 0.32, KMIA 0.28, KSFO 0.28, KLAX 0.25).

**Step 2 — Deciles**: Top decile has 2.27°F |delta_mu| vs bottom 1.34°F (+70%). Effect concentrated in top 2-3 deciles.

**Step 3 — Directional bias**: 4 significant cities on high-spread days:
- KBOS +0.77°F (p=0.012) — market too cold
- KHOU -0.67°F (p=0.004) — market too warm
- KSFO +0.70°F (p=0.018) — market too cold
- KMIA +0.30°F (p=0.021) — market too cold

**Step 4 — Backtest**: 226 trades, -$3.14 maker PnL, p=0.670. Fails.

**Step 5 — OOS**: 127 trades, +$2.14 maker PnL, p=0.352. Not significant.

**Step 6 — Coastal**: r=0.24 (coastal), r=0.11 (inland).

**Step 7 — Large errors**: Q5 |delta_mu| has 50% larger spread than Q1.

### Verdict
**Partially Confirmed (correlation) — Rejected (trading edge).** The spread→error relationship is real and geographically structured but too weak for bracket-level execution.

### Files
- `research_brief.md` — Full brief (18 sources)
- `source_register.md` — Source register
- `analysis_report.md` — Full 8-step analysis
- `run_analysis.py` — Analysis script
- `spread_vs_abs_delta_correlations.csv` — Per-city correlations
- `trade_log.csv` — 226 trades
- `oos_trade_log.csv` — 127 OOS trades
- `analysis_summary.json` — Machine-readable summary
- `status.md` — Status (rejected)
- `about.md` — Strategy definition

### Next Actions
1. **Do not continue** this specific approach — signal is real but not tradeable at bracket level
2. **Consider alternative**: Use spread as regime filter for EV pipeline (only trade low-spread days where models agree)
3. **Consider alternative**: Use spread-weighted individual model deviations as features in a non-linear bracket-winning classifier (GBM) — predict which bracket settles, not the mean direction
