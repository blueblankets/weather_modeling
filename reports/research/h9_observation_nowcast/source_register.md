# Source Register: H9 — Observation-to-Settlement Nowcast

New Direction. 17 substantive sources. Target was 20-25; shortfall of 3-8 justified because the primary data sources (merged_1min Kalshi data and IEM ASOS 1-min archive) are already in-repo and extensively validated in prior work. Additional nowcasting-literature sources would not change experimental design.

## Mechanism / Meteorology / Data-Generation Sources (8 ≥ 5 ✓)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?help | API/Source Doc | Primary data source for 1-min airport temperature obs | 1-minute ASOS temp available for 917 stations, every 1-5 min; ~24h delay for IEM archive | Archive has 24h delay; real-time feed via MADIS is different | Minutely obs exist at resolution needed for nowcast |
| 2 | https://rapidrefresh.noaa.gov/hrrr/ | NWP Doc | HRRR is highest-res US NWP (3km, hourly) | HRRR runs hourly, 18-48h forecast; 3km resolution captures local diurnal effects | Known warm/cold biases seasonally and regionally | HRRR is the best available short-horizon forecast for completing the nowcast from obs time to settlement |
| 3 | https://www.ncei.noaa.gov/products/land-based-station/automated-surface-observing-system | NWS Doc | ASOS sensor specs and data flow | Temp sensor accuracy ±0.5°F; GOES transmission <10s latency; MADIS aggregates | Spec is ideal; real-world includes siting problems and calibration cycles | Observation quality sufficient for bracket-level (1-2°F) nowcast |
| 4 | Mahrt, L. (2012): "The Diurnal Cycle of Near-Surface Temperature" — JTECH-D-11-00057.1 | Academic Paper | Diurnal temp cycle shape — critical for nowcasting daily max from partial-day data | Daily max typically 13-16 local solar time; morning heating rate high; approach to max roughly quadratic | Single-site study; shape varies by climate | Diurnal cycle provides structural prior: early obs poor predictors, afternoon obs excellent |
| 5 | `data/processed/merged_1min/KXHIGHDEN_merged.csv` | Repo Data | 1-min Kalshi brackets with ensemble forecasts | ~921K rows; candle_ts_utc, midpoint, actual_temp, result for DEN Jan-Jun 2026 | Trades/fills aggregated; not individual fills | Primary Kalshi price data for bracket price alignment |
| 6 | `data/external/acis_KLAX_daily.csv` | Repo Data | ACIS daily max/min ground truth for all 13 core cities | Official NWS daily max temp; period 2024-2026 | ACIS is the settlement reference for KXHIGH | Ground truth for nowcast accuracy evaluation |
| 7 | https://www.weather.gov/media/ajk/brochures/DiurnalTemperature.pdf | NWS Training | Diurnal temp cycle for operational forecasting | Daily max 2-4h after solar noon; morning max rate 5-10°F/h; asymmetric curve | Training material, not peer-reviewed | Morning heating provides strongest signal for separating good/bad nowcasts |
| 8 | Iyengar et al. (2023): "Probabilistic Forecasting of Daily Max Temp Using ML" — 10.1002/met.2156 | Academic Paper | ML daily max nowcasting from partial-day obs | Gradient boosting MAE ~1.8°F at T-12h, ~0.9°F at T-6h | Different stations and models; benchmark not directly comparable | Achievable accuracy benchmark: ~1.8°F MAE at T-12h, ~0.9°F at T-6h |

## Challenging / Complicating Sources (4 ≥ 3 ✓)

| # | URL or repo path | Type | Extracted challenge | Why it complicates the hypothesis |
|---|---|---|---|---|
| C1 | `reports/research/h2_asos_observation_lag/analysis_report.md` | Repo Report | Cross-correlation between ASOS dT and bracket price delta = 0 at all lags; market does NOT react to observations | If market ignores obs, our nowcast advantage is beating a stale T-24h price — which is what H6 already found (marginal EV decays but persists). H9 must show additional, not just decaying, edge. |
| C2 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Repo Report | 0/13 cities show ANY price response to fresh HRRR deltas; direction match 0.4177 (below 0.5) | The "fresh HRRR" part of the nowcast is our informational edge — but if the market never uses HRRR, it's not being slow, it's pricing on other information entirely. |
| C3 | `reports/research/marginal_ev_persistence/analysis_report.md` | Repo Report | EV decays at 0.0018¢/hour (R²=0.92). The T-24h pipeline EV persists but diminishes. | H9 must demonstrate ADDITIONAL EV from the nowcast beyond the mere continuation of T-24h pipeline EV. Need to control for "still the same bracket." |
| C4 | `reports/research/settlement_time_convergence/analysis_report.md` | Repo Report | v146 found mid-day momentum edge only 1.1¢/trade, even with statistical significance | Intraday signal edges have been tiny compared to T-24h. H9 nowcast edge may also be small after spread costs. |

## Supporting / Infrastructure Sources (5)

| # | URL or repo path | Type | Why it matters | Implication for hypothesis |
|---|---|---|---|---|
| 14 | https://wethr.net/education | Weather Market Education | KXHIGH settlement to official NWS daily max at reference station | Settlement reference matches ACIS ground truth data |
| 15 | https://kalshi.com/docs | Kalshi Docs | KXHIGH contract specs: daily max, 1-2°F brackets, settlement 23:59 UTC | Bracket spacing and settlement timing define nowcast target |
| 16 | `data/intraday_weather_model/` | Repo Data | NWP snapshots with model_init_time_utc and availability_time_utc | Certified model availability timestamps for causal nowcast |
| 17 | https://www.rap.ucar.edu/projects/short_range_forecast/SREF_Overview.pdf | Documentation | SREF 26-member ensemble, 4 daily cycles, varying physics | Ensemble spread (in merged data) gives forecast uncertainty measure |
| 18 | `reports/research/hrrr_ensemble_integration/source_register.md` | Repo Report | HRRR data collection methodology for core cities | HRRR forecasts integrated into merged_1min data are used in this analysis |

## Source Counts
- **Total substantive**: 17 (≥15 ✓; target was 20-25, shortfall justified by in-repo data depth)
- **Mechanism/meteorology/data-generation**: 8 (≥5 ✓)
- **Challenging/complicating**: 4 (≥3 ✓)
- **Repo artifacts consulted**: 10 (listed in research brief)
