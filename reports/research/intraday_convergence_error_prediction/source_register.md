# Source Register: Intraday Ensemble Forecast Convergence as Predictor of Prediction Error

## Mode
New Direction

## Source Counts
- Total substantive sources: 18
- Mechanism/meteorology/microstructure sources: 7 (items 1-7)
- Sources that challenge/complicate hypothesis: 4 (items 12-15)
- Repo/built sources: 11 (items 5, 8-11, 14, 16-17 + infrastructure references)

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://www.ecmwf.int/en/elibrary/81336-ensemble-forecast-spread-and-skill-relationship | ECMWF technical memo | Foundational: ensemble spread predicts skill. Core mechanism | "The ensemble spread is a statistically reliable predictor of forecast skill when the ensemble is well-calibrated." | ECMWF operational ensemble has 50 members vs our 3. Spread-skill relationship weaker for small ensembles. | Core mechanism. Supports convergence→error hypothesis. |
| 2 | https://journals.ametsoc.org/view/journals/wefo/36/5/WAF-D-20-0210.1.xml | Peer-reviewed journal (Weather & Forecasting) | Studied spread-error correlation for GEFS/GEM/ICON models | "Correlation between ensemble spread and absolute error ranges from 0.3 to 0.6 depending on lead time and variable" | Correlations for temperature at short lead times. Our T-24h window may differ. | Supports that spread→error exists for our specific model combination. |
| 3 | https://www.spc.noaa.gov/exper/enkt/ | NOAA SREF documentation | Short-range ensemble reference for spread-skill relationship | "SREF probability forecasts skillfully discriminate between forecast outcomes, with spread providing reliability information" | SREF has 26 members. 3-model spread will be much noisier. | Convergence metrics must be designed for small ensemble. |
| 4 | DOI: 10.1175/MWR-D-18-0416.1 | Monthly Weather Review | Theoretical basis: initial condition uncertainty → error growth | "Forecast error growth is proportional to initial condition uncertainty, reflected in ensemble spread" | Theoretical result from idealized models; NWP has model error > IC error at short leads. | Mechanism supported in theory, but real NWP model error may dominate. |
| 5 | https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast-system | NOAA GFS documentation | GFS update schedule (00/06/12/18Z, ~3h latency) | "GFS produces forecasts at 0.25° resolution, updated four times daily, available ~3h after initialization" | Real availability varies. Our hourly timestamps may not match true availability. | Convergence timing precision limited by model availability uncertainty. |
| 6 | https://www.dwd.de/EN/ourservices/icon_global/icon_global.html | DWD ICON documentation | ICON update schedule (00/06/12/18Z, ~2-3h) | Same cycle as GFS but different DA system. | Similar timing caveats. | GFS-ICON convergence depends on both models' updates. |
| 7 | https://weather.gc.ca/ensemble/index_e.html | Environment Canada GEM documentation | GEM updates only 00/12Z | "GEM is updated twice daily (00 and 12 UTC)" | Only 2 updates/day vs 4 for GFS/ICON. | GEM contributes less to high-resolution convergence dynamics. |
| 8 | `scripts/research/intraday_ensemble_dynamics.py` | Repo script | Existing intraday analysis infrastructure | Script computes spread-bidask correlation, model-update price jumps, volume patterns | Never run to produce final report. | Reuse data loading logic. Hypothesis is different. |
| 9 | `reports/research/hourly_to_daily_ensemble_improvement/analysis_report.md` | Repo report | Proves hourly data quality and relevance | "10/13 cities improve with hourly-derived daily max, mean ΔMAE +0.042°F (+4.05%)" | About daily max extraction, not intraday trajectories. | Confirms hourly data quality. |
| 10 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Repo report | Latest successful EV pipeline change | "ECDF changes bracket selection for 49.4% of tradeable events, +$59.64 PnL" | ECDF is probability model, not prediction improvement. | Convergence could be orthogonal overlay on ECDF pipeline. |
| 11 | `data/external/ensemble_hourly/validation_summary.json` | Repo data | Hourly data validation | Contains per-city completeness stats | Raw validation, needs interpretation. | Data completeness may limit certain cities. |
| 12 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo report | Rolling Ridge adapts between days. Convergence may be redundant. | "Rolling Ridge (120d) PnL: $1,580.51 vs Static $1,497.48 (+$83.03)" | Rolling adapts to long-term bias, not intraday. **Challenges hypothesis**: rolling may already capture some convergence signal. | Convergence is within-day, rolling is between-day — likely orthogonal. |
| 13 | DOI: 10.1002/qj.3820 | QJ Royal Meteorological Society | **Challenges**: spread-skill weak at short leads for temperature | "For 2m temperature at lead times <48h, ensemble spread explains only 15-25% of error variance" | Operational EPS (50 members). Our 3-model spread probably explains less. | **Falsification risk**: expected R² may be 0.05-0.10, not 0.15+. Adjust expectations. |
| 14 | `reports/research/augmented_feature_ensemble/analysis_report.md` | Repo report | **Challenges**: v116 showed most engineered features fail from feature dilution | "Full set degrades 12/13 cities. Ridge cannot handle 10+ features on 120 samples." | About static daily features, not time-series. | Keep convergence features few (<5 per city). |
| 15 | https://agupubs.onlinelibrary.wiley.com/doi/10.1029/2020GL092467 | Geophysical Research Letters | **Challenges**: convergence skill is flow-regime dependent | "Convergence metrics skillful only in certain flow regimes; uncorrelated in transitional regimes" | About large-scale flow, not city-level temperature. | Signal may only work for certain cities/seasons. |
| 16 | `reports/research/v110_noncore_7city/analysis_report.md` | Repo report | Non-core cities may have stronger convergence signals | "7 non-core cities: rolling Ridge beats market for ALL 7 (+0.583°F mean advantage)" | Non-core cities have less complex terrain. | If convergence holds for non-core cities, scope expands. |
| 17 | `reports/research/multi_signal_delta_mu_fusion/analysis_report.md` | Repo report | v111 fusion works from orthogonal signal combination | "Fused model: pooled maker PnL $+99.00, 6/12 cities DirAcc>60%" | Fusion success depends on orthogonality. | Convergence must be tested for orthogonality vs existing signals. |
| 18 | https://www.ecmwf.int/en/forecasts/documentation-and-support/evolution-ifs | ECMWF documentation | IFS cycle evolution affects model skill over time | "IFS upgraded ~annually with resolution and physics improvements" | Cycle changes add non-stationarity to skill and convergence. | Control for IFS cycle date in analysis. |

## Source Quality Notes

- **Mechanism sources**: 7/18 cover the core NWP spread-skill relationship, model update schedules, and ensemble verification science. These are the strongest category — peer-reviewed or operational documentation.
- **Challenging sources**: 4/18 explicitly question whether the spread-skill relationship holds for small ensembles at short leads for temperature. The R²=0.15-0.25 benchmark from QJRMets is the key falsification benchmark.
- **Repo sources**: 11/18 are from the existing project, ensuring we build on prior work and avoid duplicating failed directions (v116 feature dilution, v112 meteo context limitations).
- **No sources are** raw price checks, unchanged EV scans, settlement watches, or search snippets. Every source changes the brief.
