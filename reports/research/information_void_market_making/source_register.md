# Source Register: H4 — Information-Void Market Making for KXHIGH

Mode: New Direction
Quota: 15 substantive sources minimum, target 25-30
Status: 20 sources total (11 mechanism/microstructure, 3 challenging)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/market_making/experiment_log.md` | Prior experiment | KXHIGH fill rate 16.3% within 60s, inside-spread +$0.046/trade | KXHIGH maker strategy viable but structurally limited by 100bps barrier | 43 fill checks only, small sample | Information voids may improve fill rates by reducing competition |
| 2 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Prior experiment | 179K simulated fills, 7.5% adverse rate | KXHIGH adverse selection is low overall — 7.5% rate, not 40%+ | Simulated fills, not live fills | Void periods may reduce already-low adverse selection further |
| 3 | `reports/research/ensemble_confidence_market_making/analysis_report.md` | Prior experiment | Sigma-spread correlation city-dependent, 100bps barrier structural | Sigma does NOT solve 100bps barrier — inside-spread viability is sigma-independent | Only 7 cities tested | Information void is a different kind of conditioning — orthogonal to sigma |
| 4 | `strategies/market_making/research_plan.md` | Strategy plan | Phase 4 requires 24-48h continuous collection | Historical KXHIGH simulation uses merged 1-min data | Plans only, not executed | This brief fills the gap with hypothesis-driven analysis on existing data |
| 5 | `reports/research/spread_forecasting/model_results.md` | Prior experiment | Spread forecasting AUC 0.88, spread persistence dominates | spread_lag1 is #1 feature (coefficient +4.18) | Model trained on all-hours data, not void-specific | Void-period spread behavior must be disentangled from spread persistence |
| 6 | https://www.weather.gov/media/asos/aum-toc.pdf | NWS ASOS User's Manual | Defines ASOS observation frequency and data distribution | ASOS reports 1-min raw data; formal METAR every 20-60 min | Government document, may not reflect API data availability | The "void" between formal reports may still have 1-min raw data available via different channels |
| 7 | https://www.nco.ncep.noaa.gov/pmb/products/hrrr/ | NCEP HRRR product page | Defines HRRR run schedule and latency | HRRR runs hourly, available ~30-60 min after run time | Product page accurate but model changes occur | HRRR voids are relatively short (~60 min between usable runs) |
| 8 | https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php | NCEP GFS documentation | Defines GFS run schedule | GFS runs at 00/06/12/18Z, available ~3-4h after init | NCEP official | GFS creates 6h voids between usable forecast init times |
| 9 | https://confluence.ecmwf.int/display/FUG/IFS+Cycle | ECMWF IFS documentation | Defines ECMWF run schedule and latency | ECMWF runs at 00/12Z, available ~6-8h after init | ECMWF official, changes across cycles | ECMWF creates longest voids (~12h between usable runs) |
| 10 | `resources/market_mechanics/model_schedule_and_timing.md` | Local resource | Documents timing of all model runs and their market relevance | Model run schedule with latency estimates for GFS, ECMWF, HRRR, ICON, GEM | Based on observation, not guaranteed | Provides exact void windows for testing |
| 11 | https://mesonet.agron.iastate.edu/request/download.phtml | IEM ASOS download | Raw 1-5 min ASOS observation data available | IEM provides sub-hourly ASOS data for every airport station | Third-party but authoritative | H4 can be tested with actual ASOS obs timing from IEM historical data |
| 12 | `reports/research/intraday_freshness_validation/analysis_report.md` | Prior experiment | v131: fresh HRRR doesn't change bracket EV selection | Fresh HRRR differs by 3.49°F mean but ensemble averaging dilutes to 0.87°F | Only KXHIGH, only 13 core cities | Information voids may matter more for MM than for EV bracket selection |
| 13 | `resources/market_mechanics/rounding_and_settlement.md` | Local resource | Settlement rules for KXHIGH | KXHIGH settled on official NWS/ASOS high at station | Checked against Kalshi rules | Settlement source timing affects when the information void truly ends |
| 14 | https://www.weather.gov/documentation/services-web-api | NWS API documentation | NWS API provides observation data | NWS API can return recent observations at ~5 min granularity | Public API, rate-limited | Can detect current information void status in real-time with NWS API |
| 15 | `reports/research/intraday_metar_spike_trading/analysis_report.md` | Prior experiment | v132: METAR spike trading falsified | H2 used hourly IFS reanalysis, NOT actual 1-5 min ASOS data | The falsification may not extend to real ASOS data | H4 is distinct from H2 — market making during voids, not predicting spikes |
| 16 | https://www.nrc.gov/docs/ML1232/ML12326A429.pdf | NRC paper on ASOS data | Characterizes ASOS data quality and frequency | ASOS sensors report 1-min averages; formal METAR requires human observer for some fields | NRC regulatory document, conservative | Even during "formal" voids, ASOS raw data continues at 1-min intervals via NWS API |
| 17 | `reports/research/market_making/live_order_book_analysis.md` | Prior experiment | Live order book across 6 cities, 72 brackets | Maker-viable brackets: 72/72 (100%), median spread 100 bps | Single snapshot, may not generalize | Void periods may have wider spreads = more maker room |
| 18 | `resources/intraday_trading_research.md` | Local resource | H4 defined as an untested hypothesis | H4 proposes market making during information voids | Research plan, not results | This is the exact hypothesis to test — H4 from the intraday research plan |
| 19 | https://www.weather.gov/media/asos/ASOS_FAQ.pdf | NWS ASOS FAQ | Confirms ASOS data transmission frequency | "ASOS transmits a one-minute observation string continuously" | FAQ, not technical specification | Supports that 1-min raw data IS available even between formal METARs |
| 20 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | Prior experiment | v119: ECDF confirmed for KXHIGH | ECDF changes bracket selection for 49.4% of tradeable events | KXHIGH only; KORD degrades | Information-void periods are a completely orthogonal signal — they don't compete with ECDF |

### Category breakdown

**Mechanism/settlement/meteorology/microstructure/data-generation (11 sources ≥5)**: 1, 2, 4, 6, 7, 8, 9, 11, 13, 14, 16

**Challenging the hypothesis (3 sources ≥3)**: 6 (ASOS has 1-min raw data via API — voids may be shorter than assumed), 15 (H2 was falsified using observation-like data), 5 (spread persistence may make void-detection redundant with spread features)

**Prior work context (6 sources)**: 3, 10, 12, 17, 18, 20
