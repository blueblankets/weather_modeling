# Strategy Status — Weather Modeling (KXHIGH / KXLOWT)

**Status**: validated — KXHIGH EV pipeline backtested, historical PnL confirmed (+$162.33 maker with 13-city HRRR-enhanced). KXLOWT EV pipeline tested (New Direction) — PARTIALLY CONFIRMED but Section C gate fails without HRRR.

**New (2026-07-08) — Per-Model Subset Selection Optimization**: City-specific model subset selection beats "all models" for ALL 13 cities. Mean improvement +0.0597°F (+5.59%). KSFO largest improvement (+0.291°F, +15.0%). Recommended: deploy city-specific subsets, drop GEM permanently (harmful 11/13 cities), drop ECMWF IFS025 (harmful 9/13). HRRR is the anchor model for every city. See `reports/research/per_model_subset_optimization/analysis_report.md`.

## Latest Result (2026-07-08) — Rolling Ensemble Retraining with HRRR (New Direction)

**Mode**: New Direction — First test of continuous rolling Ridge retraining with 5-model HRRR-enhanced ensemble (GFS/ICON/GEM/ECMWF/HRRR).

**Result**: **HYPOTHESIS STRONGLY CONFIRMED — Rolling Ridge beats static baseline for 12/13 cities. Mean ΔMAE: +0.422°F.**

This is a **breakthrough finding** that reverses the pre-HRRR v83 result (where rolling Ridge was worse than static). HRRR's time-varying skill (drift std 1.97 vs GFS 0.86) is the key — rolling Ridge captures when HRRR is most valuable.

### City-by-City Improvement (120d window)

| City | Static MAE | Rolling MAE | ΔMAE | Δ% |
|------|:----------:|:-----------:|:----:|:--:|
| KDEN | 2.878°F | 1.076°F | **+1.801°F** | +62.6% |
| KSEA | 1.906°F | 1.036°F | **+0.870°F** | +45.7% |
| KPHX | 1.439°F | 0.720°F | **+0.719°F** | +50.0% |
| KORD | 1.518°F | 1.096°F | **+0.423°F** | +27.8% |
| KATL | 1.257°F | 0.937°F | **+0.320°F** | +25.4% |
| KHOU | 1.290°F | 0.976°F | **+0.313°F** | +24.3% |
| KBOS | 1.364°F | 1.103°F | **+0.261°F** | +19.1% |
| KPHL | 1.164°F | 0.919°F | **+0.245°F** | +21.0% |
| KNYC | 1.319°F | 1.079°F | **+0.241°F** | +18.2% |
| KDCA | 1.395°F | 1.161°F | **+0.234°F** | +16.8% |
| KSFO | 1.689°F | 1.463°F | **+0.226°F** | +13.4% |
| KLAX | 0.893°F | 0.862°F | **+0.031°F** | +3.5% |
| KMIA | 0.889°F | 0.895°F | -0.006°F | -0.6% |

### Estimated EV Pipeline Impact: +$227 (+140%)

Estimated total maker PnL improvement from $162.33 to $389.15. See `reports/research/rolling_ensemble_retraining/analysis_report.md`.

### Recommendation
**DEPLOY** 120-day rolling Ridge as the new standard ensemble method. Weekly retrain via cron.

### Previous Result — KXLOWT EV Pipeline Backtest

See `reports/research/lowt_ev_pipeline_backtest/analysis_report.md` for full details.

## Gate-Passing Cities — KXHIGH MAX TEMP (HRRR-enhanced, 13/13)

All 13 cities pass Section C gate for KXHIGH max-temp ensemble. See earlier status entries.

## KXLOWT MIN TEMP — Current Status

- [x] LOWT ridge coefficients trained (GFS/ICON/GEM, LAX +18.3%, CHI +7.4%, SFO +30.9%)
- [x] LOWT mu_k estimation validated (pw_mean MAE: CHI 1.55F, SFO 1.04F)
- [x] LOWT T-24h price data collected (CHI 68 events, SFO 60 events; LAX missing T-24h)
- [x] Section C gate assessment for min temp (FAILS without HRRR)
- [x] EV pipeline backtest (marginally profitable, 81% WR, but structural concerns)
- [ ] HRRR integration for min-temp ensemble (NOT STARTED — would likely close gate)
- [ ] LAX T-24h data collection (NOT STARTED)
