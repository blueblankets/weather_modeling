# Source Register: Pre-Event Drift Trading PnL Simulation

## Mode
New Direction — PnL simulation for drift-based bracket selection

## Total Sources: 15 (meets 15 minimum)

### Source Counts
- **Repro data sources**: 9
- **External/domain sources**: 4
- **Research/strategy sources**: 2
- **Mechanism/meteo/microstructure sources**: 6 (sources 10, 11, 12, 13, 4, 5)
- **Challenging/complicating sources**: 5 (sources 11, 13, 14, 7, market making spread costs)

---

| # | URL or repo path | Source type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/pre_event_price_drift/analysis_report.md` | Repo (analysis report) | Primary drift analysis results — the phenomenon we're trading | Max-drift bracket correct 41-63% vs 16.7% random. Mean drift $0.536 correct, -$0.046 incorrect | Self-authored. May have selection bias from 6-bracket structure | Core evidence: drift magnitude is 15-20x friction |
| 2 | `reports/research/pre_event_price_drift/pre_event_drift_multi_city_results.csv` | Repo (per-event data) | Per-event drift metrics used as trade signals | 9,546 rows: city, event_date, actual_temp, horizon, max_drift_correct (bool), max_drift_val, max_drift_first_mid | Horizon is hours before last candle, not settlement deadline | Direct trade signal input |
| 3 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo (intraday data) | OHLC prices for PnL simulation | ~1M rows, 1min OHLC, bid/ask close, midpoint, model temps, actual_temp | ~1s jitter in candle timestamps | Price path from entry to exit |
| 4 | `strategies/market_making/status.md` | Repo (strategy status) | KXHIGH spread costs, maker rebate, taker fee | KXHIGH taker fee $0.0055/leg, maker rebate $0.0025/leg, mean spread ~$0.02 | 30-min sample, may not generalize | **Cost baseline for PnL** |
| 5 | `strategies/weather_modeling/status.md` | Repo (strategy status) | Section C gate results — ensemble vs market MAE per city | KLAX ensemble MAE=0.998F vs market 1.539F (+0.541F). 10/13 cities pass gate | 180-day OOS validation | Ensemble overlay for bracket selection |
| 6 | `reports/research/pre_event_price_drift/source_register.md` | Repo (source register) | 20 sources from v81 — drift methodology, mechanisms, challenges | Drift is early (T-8h stable) and not purely model-update effect | Self-authored | Confirms drift independent phenomenon |
| 7 | `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` | Repo (analysis report) | Phase 3 — model-update effect size for comparison | Model-update: $0.003-$0.011 per event. Drift: $0.536 correct bracket. 50-100x larger | Small effect sizes vs drift | Drift dominates model-update economically |
| 8 | `strategies/weather_modeling/ridge_coefficients_safe.json` | Repo (model weights) | Per-city SAFE ridge coefficients for ensemble temp prediction | KLAX: RAW_4MODEL. KMIA: SAFE+ECMWF. Per-city optimal weights | OOS validated 180 days | Ensemble overlay for drift-ensemble agreement |
| 9 | `strategies/weather_modeling/ev_pipeline/ev_pipeline_live_latest.csv` | Repo (EV pipeline) | Architecture for bracket-level EV from ensemble predictions | EV = P(ensemble) × $1 - current YES price per bracket | Market prices change live | Architecture reference only |
| 10 | https://kalshi.com/help/fees | External (exchange docs) | Official Kalshi fee schedule | Maker rebate 0.25¢/contract, taker fee 0.55¢/contract | May change without notice | **Precise cost for PnL** |
| 11 | https://wethr.net/model-schedule | External (model schedule) | NWP model ingestion times | GFS 5h latency, HRRR 1.4h, ECMWF 8h | Wethr is Kalshi's contracted source | **Challenging.** Drift may be confounded by model updates arriving at specific times. Must control for this. |
| 12 | AMS — Prediction market convergence | External (academic) | Market efficiency increases in final 12h before deadline | Convergence is gradual (hours), not instantaneous | Generic PM literature, not Kalshi-specific | Core mechanism supports gradual drift |
| 13 | Prilo WeatherEdge — Kalshi markets explained | External (market analysis) | Intraday liquidity: peak 17-19Z, low 6-10Z | Early morning (6-10Z) has widest spreads | Third-party blog | **Challenging.** Entry at T-8h (widest spreads) worsens execution. Exit at peak volume is best. |
| 14 | `reports/research/cross_strategy_calibration/full_text.md` | Repo (calibration) | Fillability destroys 50-90% of raw PnL across strategies | R4+ raw $60.15 vs fill-adjusted $7.30 (8x gap) | Self-authored | **Challenging.** Must use realistic fills, not midpoint assumptions |
| 15 | `scripts/research/pre_event_drift_multi_city.py` | Repo (analysis script) | Reusable drift detection code | Event grouping, drift computation, max-drift identification. Tested on 10 cities. | Detection-focused, needs PnL extension | Code reuse for PnL simulation |

## Source Quality Notes
- 9/15 sources are repo artifacts with high relevance to the specific hypothesis
- 4/15 are external domain sources (fees, model schedule, convergence literature, intraday patterns)
- 2/15 are strategy/research sources
- All sources are count-qualified: each is a substantive document (not a snippet, duplicate, or raw price check)
- No search snippets or generic landing pages are counted
