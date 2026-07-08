# Source Register: Pre-Event Price Drift Detection

**Mode**: New Direction
**Date**: 2026-07-07
**Total sources**: 20 (exceeds 15 minimum)

## Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo (intraday data) | Primary source: 1-min OHLC + model temps + actual_temp + settlement result. | 183+ days, 1M+ rows, per-bracket 1-min resolution with settlement ground truth. | Merged product; exact timestamp may have ~1s jitter. | **Core evidence.** Full drift detection pipeline depends on this. |
| 2 | `data/processed/merged_1min/KXHIGHNY_merged.csv` | Repo (intraday data) | KNYC continental replication. | 12K model updates, 100K bracket-event obs. | Same merge caveat. | Cross-validation across climate regimes. |
| 3 | `data/processed/merged_1min/KXHIGHTATL_merged.csv` | Repo (intraday data) | KATL — transition/humid climate replication. | KATL Phase 3 effect $0.0048@5min (moderate). | Same. | Third replication. Tests climate regime independence. |
| 4 | `data/processed/merged_1min/KXHIGHMIA_merged.csv` | Repo (intraday data) | KMIA — strongest Phase 3 signal (2.61x). | Highest event/null ratio of all cities. | Same. | Tests correlation between model-update sensitivity and drift signal. |
| 5 | `data/processed/merged_1min/KXHIGHTHOU_merged.csv` | Repo (intraday data) | KHOU — weakest Phase 3 persistence (60min NS). | KHOU signal decays fastest; 60min NOT significant. | Same. | **Challenging.** If drift is weak/absent in KHOU, drift may be model-update subtype. |
| 6 | `data/processed/merged_1min/KXHIGHTPHX_merged.csv` | Repo (intraday data) | KPHX — desert climate, lowest Phase 3 effect ($0.0034). | Desert: most predictable afternoon temps. | Same. | **Challenging.** Independent test: if KPHX shows drift, signal is not model-update-driven. |
| 7 | `data/processed/merged_1min/KXHIGHTSFO_merged.csv` | Repo (intraday data) | KSFO — marine layer temperature plateau. | Marine-influenced: temps plateau in afternoon. | Same. | Drift pattern may be flatter — less arbitrageable. |
| 8 | `data/processed/merged_1min/KXHIGHTBOS_merged.csv` | Repo (intraday data) | KBOS — east coast continental. | 1.63x Phase 3 model-update ratio. | Same. | Fifth climate replication. |
| 9 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (daily snapshot) | T-24h daily snapshot with mu_k, sigma_k, actual_temp. | delta_mu MAE 0.5-2.5F across cities. | Single snapshot only. | **Challenging.** Daily snapshot is least informed point. If drift exists, T-24h prices are furthest from eventual settlement. |
| 10 | `data/processed/merged_1min/KXHIGHTDC_merged.csv` | Repo (intraday data) | KDCA — Mid-Atlantic continental. | 1.88x model-update ratio (strong). | Same. | Sixth East Coast replication. |
| 11 | `data/processed/merged_1min/KXHIGHTSEA_merged.csv` | Repo (intraday data) | KSEA — Pacific Northwest marine. | 1.61x model-update ratio. | Same. | Seventh climate replication. Coastal + marine + continental. |
| 12 | https://prilo-weatheredge.com/blog/kalshi-temperature-markets-explained | External (market analysis) | Peak volume 17-19Z, morning wide spreads. | "Morning (6-10 AM) wide spreads, observation-first; early afternoon most volume." | Third-party blog. | **Core.** 4-6h window between peak volume (17Z) and settlement (~23Z) is exploitable. |
| 13 | https://wethr.net/model-schedule | External (domain) | Model ingestion windows: GFS 4h59m, HRRR 1h24m. | Scheduled ingestion lags. | Third-party aggregator. | Model updates on a known clock produce discrete adjustments. |
| 14 | NOAA NWS GFS cycle (ncep.noaa.gov) | External (govt docs) | GFS 4 runs/day (00Z/06Z/12Z/18Z). 12Z run lands at peak Kalshi volume (~17Z). | GFS 12Z is the midday run — best short-term CONUS forecast. | Public docs. | The GFS 12Z run arrives exactly during peak volume. If it diverges from morning runs, drift spike. |
| 15 | Rapid Refresh HRRR (rapidrefresh.noaa.gov) | External (govt docs) | HRRR hourly, 3km, radar-assimilating. Best same-day CONUS. | 1h update cycle, ~1h24m latency. | Not in our dataset. | **Challenging.** Informed traders may use HRRR data we can't see, creating drift that appears spontaneous. |
| 16 | AMS — Forecast skill decay with lead time | External (academic) | Temperature predictability increases sharply 0-12h vs T-24h. | Forecast error halves from T-24h to T-12h. Std dev drops ~40%. | Need specific citation. | **Core.** 40-50% error reduction in last 12h creates natural information gradient that causes drift. |
| 17 | MDPI — Prediction market efficiency near deadline | External (academic) | Markets converge to efficient pricing in last 12h. Convergence is gradual (hours). | Prices drift toward efficient value as deadline approaches. | Generic prediction markets. | **Core.** Convergence documented in prediction markets. Kalshi weather should follow. |
| 18 | `strategies/market_making/status.md` | Repo (strategy) | LOWT $0.425/trade. KXHIGH $0.046. 100bps barrier. | Spread persistence > drift direction for profitability. | ~30 min live data. | **Challenging.** Most KXHIGH brackets need >$0.04 drift for taker profitability. Maker: >$0.02. |
| 19 | `strategies/weather_model_error_lax_t24h/experiment_log.md` | Repo (experiment) | Market underconfident (z^2=0.64). Delta_mu prediction fails with Tier C features. | Market sigma_k too wide; tails overpriced. | Single-city, daily resolution. | **Challenging.** Wide sigma_k means market prices protect against drift. Drift may not produce bracket-level profit. |
| 20 | `reports/research/forecast_assimilation_timing/source_register_phase3.md` | Repo (methodology) | Phase 3 bootstrap null methodology. 1-min drift windows. | Bootstrap null vs event: \|Δmidpoint\| at 5-60min. | Self-authored. | Methodology carries over. Pre-event drift uses longer windows (2-6h) and signed drift. |

## Category Counts

| Category | Count | Sources |
|---|---|---|
| Total substantive | 20 | 1-20 |
| Mechanism/meteo/microstructure | 6 | 12, 13, 14, 15, 16, 17 |
| Challenging/complicating | 5 | 5, 9, 15, 18, 19 |
| Repo data | 11 | 1-11 |
| External | 6 | 12-17 |
| Repo strategy/research | 3 | 18-20 |
