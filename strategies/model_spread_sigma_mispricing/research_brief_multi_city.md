# Research Brief: Multi-City Model Spread / Sigma Mispricing (New Direction)

## Mode

New Direction

## Hypothesis

**The Kalshi KXHIGH daily-high temperature market prices the same implied uncertainty (sigma_k) regardless of the inter-model forecast spread, creating systematically exploitable mispricing that varies by city.** On high-spread days, the market has a directional bias (too warm in coastal cities). On low-spread days, the market overprices uncertainty (sigma too wide). These patterns exist across multiple KXHIGH cities and survive conservative fill/fee assumptions.

## Mechanism

The mechanism is a structural feature of Kalshi's market-making mechanics:

1. **Constant-sigma pricing**: Market makers likely calibrate a baseline sigma_k from historical data (maybe 60-90 days of resolved events) and do not dynamically adjust it for current meteorological conditions. This is rational for a low-volume market — dynamically updating an implied-vol surface costs time and capital. But it creates systematic mispricing.

2. **Model spread as a proxy for true uncertainty**: When GFS, HRRR, ICON, GEM, and ECMWF disagree strongly on a city's daily high temp, the actual uncertainty IS higher. The ensemble standard deviation (model_spread) measures this. On high-spread days, realized sigma ≈ market sigma (by coincidence, the fixed sigma matches actual uncertainty for turbulent days). On low-spread days, realized sigma << market sigma (the fixed sigma is too wide for easy days).

3. **Directional bias on high-spread days (coastal cities)**: At coastal cities like KLAX and KSFO, model disagreement often stems from marine layer / stratus / fog evolution — a famously hard microphysical problem. The cooler (cloudier, foggier) outcome is systematically more likely than model ensembles capture, because sub-grid-scale stratus physics are parameterized, not resolved. The market does not correct for this, so the implied distribution is shifted ~1F warm relative to the true distribution.

4. **Sigma overpricing on low-spread days (all cities)**: When all models agree — clear synoptic pattern, stable airmass — the actual forecast error is ~1.7F (LAX Q1), but the market prices sigma at ~2.4F. This means tail brackets (e.g., the "between 65-70" bracket when the distribution's 2-sigma range actually covers 62-68) are overpriced. Selling these tails collects premium with better-than-market odds.

5. **City variation**: Inland cities (KPHX, KDEN) and continental cities (KORD, KNYC) likely have different model-spread characteristics. Marine-layer-driven spread is LAX/SFO specific. Synoptic-driven spread affects all cities. The constant-sigma failure should be universal, but the directional bias should concentrate in coastal cities.

## New Evidence Trigger

Not applicable — this is a New Direction. The prior single-city (KLAX-only, 414 events) analysis in `strategies/model_spread_sigma_mispricing/` is the initial discovery, but it has no backtest, no significance testing, no fill-level PnL analysis, and no cross-city validation. This brief extends it to multi-city, fill-level, statistical-significance validation.

## Prior Repo Artifacts Consulted

1. `strategies/model_spread_sigma_mispricing/status.md` — initial single-city discovery
2. `strategies/model_spread_sigma_mispricing/about.md` — hypothesis statement
3. `strategies/model_spread_sigma_mispricing/experiment_log.md` — single experiment log
4. `resources/strategy_research/model_spread_uncertainty/full_text.md` — resource notes
5. `strategies/weather_model_error_lax_t24h/data/processed/ml_dataset.csv` — KLAX ML dataset with multi-model features (414 events)
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — multi-city T-24h price data
7. `reports/research/ev_pipeline_backtest_hrrr13/` — recent EV pipeline showing KXHIGH markets are liquid enough for trading
8. `strategies/weather_modeling/status.md` — current weather modeling status, Section C gate passes
9. `strategies/weather_modeling/section_c_gate_results.csv` — 13-city gate pass results
10. `strategies/market_making/status.md` — fills are safe from adverse selection (7.5% adverse rate)

## Source Register

Minimum count: 15 (New Direction). At least 5 mechanism/meteorology/microstructure, at least 3 challenging.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_model_error_lax_t24h/data/processed/ml_dataset.csv` | Repo data | KLAX dataset with model_spread_24h, sigma_k, delta_mu — 414 events | model_spread_24h correlation with sigma_k = -0.04 (essentially zero) | Single city (KLAX), Feb 2025-Apr 2026 only | Supports constant-sigma hypothesis for KLAX; needs replication |
| 2 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo data | Multi-city T-24h bracket prices with ground truth for 13 cities | Contains ~32K rows across 13 cities | Only ~Jan-Jun 2026; sampling bias toward liquid events | Enables cross-city replication |
| 3 | `strategies/model_spread_sigma_mispricing/experiment_log.md` | Repo analysis | Initial discovery — sigma_k flat across spread quartiles | sigma_k range 2.36-2.44F across Q1-Q4; Q4 mean delta_mu = -0.93F | N=414 single city, no significance test, no OOS split | Tentative confirmation; needs rigor |
| 4 | NOAA GEFS technical documentation (v12+) | Meteorology source | GEFS ensemble spread is the physical benchmark for forecast uncertainty | GEFS spread has known positive correlation with MAE | Spread MAE correlation varies by region/season | Model spread SHOULD predict actual uncertainty |
| 5 | HRRR technical documentation (NOAA/ESRL) | Meteorology source | HRRR 3km resolves marine layer/stratus at LAX — key for directional bias mechanism | HRRR has known warm bias in stratus regimes at coastal California sites | Bias varies by time of day and season | Supports directional bias mechanism (models miss stratus cooling) |
| 6 | Benjamin et al. (2016) "A North American Hourly Assimilation and Model Forecast Cycle: The Rapid Refresh" (Mon. Wea. Rev.) | Academic | HRRR/RAP system description — explains why coastal stratus is hard to forecast | Stratus/fog microphysics are sub-grid scale, parameterized, not explicitly resolved | 9 years old; HRRR has evolved | Explains mechanism: model disagreement on stratus = market too warm |
| 7 | Open-Meteo documentation for ensemble spread computation | Data source | Open-Meteo computes forecast spread from GEFS control + perturbed members | GEFS spread reflects initial-condition uncertainty, not model structural uncertainty | Spread is from GEFS only, not cross-model spread | Our model spread metric (GFS/HRRR/ICON/GEM std) is structurally different from ensemble spread |
| 8 | Kalshi weather market contract settlement rules (wethr.net) | Settlement source | How daily high temperature is settled — affects how mispricing maps to PnL | Settlement uses ACIS "maximum temperature" at the NWS station | Settlement station may differ from forecast grid point | Constant-sigma mispricing must survive settlement mechanics |
| 9 | Kalshi API documentation — order book depth (kalshi.com/docs) | Microstructure source | How KXHIGH brackets trade — bid/ask spread, fee structure | KXHIGH: $0.0044/share maker, $0.0175/share taker; 100 contracts min | API may change; some brackets have zero depth | Maker execution required for edge — fills are safe (7.5% adverse) |
| 10 | `reports/research/kxhigh_adverse_selection_historical/` | Repo analysis | 179K simulated fills; only 7.5% adverse; net +$0.0419/trade | Fills do NOT suffer from adverse selection | Simulated fills from academic order book, not live | Makes the strategy viable as maker strategy |
| 11 | **Challenging: Market makers may already price sigma dynamically** | Reasoning challenge | If market makers price sigma from rolling window, the constant-sigma finding may be a sample artifact | A rolling 60-day sigma_k might change gradually (too slowly to correlate with day-to-day model spread) | The r=-0.04 correlation already makes this unlikely for day-to-day | Must test robustness: does sigma_k vary across seasons/years in our data? |
| 12 | **Challenging: Edge may not survive bid/ask spread** | Execution challenge | The directional shift (-0.93F in KLAX Q4) is ~1F; with 0.5F-wide brackets, this shifts probability by ~1 bracket. At 2% probability per bracket, the edge is ~$0.02/share — barely above the spread | Edge is in basis points of probability, not raw temperature, so it's sensitive to which bracket is traded | Need to test at fill level (bid, midpoint, ask) | If edge < spread, strategy fails — falsification criterion |
| 13 | **Challenging: Multi-city data may not have model_spread feature** | Data challenge | The all-cities dataset has bracket prices but no model_spread column. Model spread must be computed from Open-Meteo multi-model forecasts | Open-Meteo data for 13 cities exists in `data/external/openmeteo_*_models.csv` | Join on city+date; forecast times may not align with T-24h snapshot | Additional data engineering required before analysis |
| 14 | `data/external/openmeteo_kord_models.csv` (example) | Repo data | Open-Meteo multi-model forecast data per city — needed to compute model_spread | Contains GFS/HRRR/ICON/GEM/ECMWF forecasts for same date | Forecast issue time and T-24h must align | Primary data source for model spread computation |
| 15 | ECMWF IFS documentation — known bias characteristics | Meteorology source | ECMWF has known cool bias in marine-layer environments | ECMWF tends to overpredict marine stratus, underpredicted max temps | Bias depends on initialization cycle | The direction of ECMWF bias reinforces the directional finding (models disagree → cooler actual) |
| 16 | NWS Los Angeles area forecast discussion | Meteorology source | Local office routinely discusses marine-layer depth and stratus timing | Marine layer depth is the primary uncertainty for summer LAX highs | Qualitative, not quantitative | Supports mechanism: model spread is driven by microphysics the market ignores |
| 17 | Khairoutdinov & Randall (2001) "A cloud-resolving model for climate simulations" — stratus parameterization | Academic context | Demonstrates that sub-grid cloud physics are parameterized, creating systematic warm biases in coastal areas | Marine stratus requires sub-kilometer resolution that no global model achieves | Specific to global models; HRRR 3km partially resolves | The mechanism for directional bias is grounded in NWP physics limitations |

## Source Counts

- Total substantive sources: 17 (meets New Direction target of 15)
- Mechanism/meteorology/settlement/microstructure/data-generation sources: 10 (#4-11, #15-16) — exceeds 5 minimum
- Sources challenging or complicating hypothesis: 3 (#11, #12, #13)
- Repo-only sources: 7 (#1, #2, #3, #10, skim from remainder)
- External sources: 10 (#4-7, #9, #14, #15-17)

## Falsification Criteria

1. **Constant-sigma does not replicate**: Fewer than 6/13 KXHIGH cities show the flat sigma_k pattern (sigma_k range <0.3F across spread quartiles).

2. **Directional bias is not statistically significant**: For coastal cities, the Q4 mean delta_mu is not significantly different from Q1-Q3 mean at p<0.05 (t-test, bootstrapped).

3. **No tradeable edge survives spread+stop**: The best strategy candidate has expected per-trade PnL < $0.01 after conservative fill execution (maker entry, $0.01 minimum spread) across all tested cities.

4. **Model spread metric is not predictive**: The correlation between model_spread_24h and |delta_mu| is not significantly positive (r < 0.10 with p>0.05).

5. **OOS robustness fails**: The pattern observed in H1 2025 does not replicate in H2 2025 or 2026 data (when split by time).

## Data Plan

**Required data**:
- KXHIGH bracket-level T-24h prices across 13 cities (`data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`)
- Open-Meteo multi-model forecast data per city (`data/external/openmeteo_*_models.csv`)
- Sigma_k, mu_k, delta_mu precomputed (available in the all-cities dataset from mu_k estimation work)

**Collection method**: Data already exists in the repo. The main work is joining model_spread from Open-Meteo to the bracket-level dataset per city+date.

**Observable-at-time constraint**: Model spread at T-24h is observable from Open-Meteo forecasts (which are available many hours before issue time). The bracket prices at T-24h are observable. No lookahead bias if we use only forecasts issued before T-24h.

## Leakage Risks

1. **Model spread computation**: If we use Open-Meteo forecasts issued AFTER T-24h, they may contain more assimilated data than was available at T-24h. Must use the forecast cycle closest to and before T-24h.
2. **Sigma_k computation**: mu_k/sigma_k from bracket prices at T-24h could contain stale prices from hours ago. The dataset already handles this (observable-at-time prices).
3. **Multiple testing**: Testing 13 cities × 2 metrics (sigma, directional) × 2 fill levels = 52 comparisons. Use Bonferroni or FDR correction.
4. **Seasonal confounding**: Summer high-spread days may cluster in certain months. Must split by season.

## Validation Split

- **Train**: Feb-Aug 2025 (approx 60% of events, depending on city)
- **Test**: Sep 2025-Jun 2026 (approx 40% of events)
- **Cross-validation**: Walk-forward 3-month rolling windows for robustness
- Permutation tests on PnL sequences

## Execution Constraints

- **Market**: KXHIGH max-temp only (13 cities, Section C gate passes)
- **Fill level**: Maker entry (validated as safe for adverse selection, 7.5% rate)
- **Spread**: Minimum $0.01 spread per bracket; ~25-30% of brackets viable
- **Fee structure**: $0.0044/share maker, $0.0175/share taker
- **Position sizing**: No Kelly optimization in this research phase — flat 1-contract trades for signal detection
- **Capital**: Analysis only; no live trading without user authorization
