# Research Brief: H2 Revisited — ASOS 1-Minute Observation Lag in KXHIGH Bracket Pricing

## Mode

**Prior Strategy Refinement** — Revisiting H2 (METAR observation-based spike trading, v132) with proper 1-minute ASOS data and 1-minute Kalshi merged candle data.

**Original v132**: Used hourly ECMWF IFS reanalysis data (smooth, assimilated, not raw observations). Tested "do observations predict daily max?" — which is trivially true but not tradeable because the T-24h market already prices this information.

**This retest**: Uses actual 1-minute ASOS temperature observations from IEM's ASOS 1-minute archive, aligned with 1-minute Kalshi bracket price candles. Tests the *market microstructure* question: "Does the KXHIGH market LAG actual ASOS temperature observations by more than a few minutes, creating a brief tradeable window?"

## Hypothesis

When ASOS 1-minute temperature observations show a sudden change (dT/dt spike > 1°F within 10 minutes) near a bracket boundary, the KXHIGH market's bracket prices adjust with a measurable lag (several minutes to tens of minutes), creating a brief window where a trader with access to the raw ASOS data feed can trade at stale prices before the market fully incorporates the new observation.

## Mechanism

1. **ASOS observation-to-distribution latency**: Raw ASOS 1-minute temperature data is collected at the airport sensor, transmitted to NCEI, processed by MADIS, and made available through data services. There is a well-known latency of 30 seconds to ~2 minutes for the data to propagate through NWS systems. However, the latency for *market participants* to ingest, parse, and act on this data is significantly longer — most retail traders rely on hourly METAR reports, not raw 1-minute feeds. Automated market makers may or may not have direct ASOS feeds.

2. **Discrete vs continuous pricing**: KXHIGH brackets are discrete (1°F or 2°F increments). A 1-2°F temperature spike can change the probability of a bracket boundary cross materially. During the minutes between the ASOS observation and the market's reaction, the bracket price reflects the stale pre-spike probability.

3. **Bracket boundary dynamics**: When the observed temperature approaches a bracket boundary (e.g., observed temp = 84°F, bracket boundary = 85°F), the probability that the daily max reaches the boundary spikes. If the ASOS temp jumps from 84°F to 86°F, the 85°F bracket's YES price should increase. The delay between this observation and the price adjustment is the exploitable window.

4. **Why this differs from v132**: v132 tested the *meteorological* question with *hourly smooth data* and found the market prices near-observation brackets efficiently *at T-24h*. This retest tests the *market microstructure* question with *minute-level raw observation data*. The difference is critical: the T-24h price may be efficient, but the intra-minute reaction to fresh ASOS data may lag.

## New Evidence Trigger

1. **1-minute ASOS data IS available**: IEM's ASOS 1-minute archive (asos1min.py) provides 1-minute temperature data for all 13 core KXHIGH airport stations, covering the same period as the 1-minute merged Kalshi candles (Jan-Jun 2026). This data was NOT available/used in v132 — v132 used hourly ECMWF IFS reanalysis as a proxy.

2. **1-minute Kalshi merged candle data exists**: `data/processed/merged_1min/` contains 1-minute candlestick data for all KXHIGH cities, with bid/ask/midpoint/trade data. This enables direct alignment of ASOS temperature observations with bracket price changes at minute-level resolution.

3. **Market microstructure hypothesis explicitly untested in v132**: The v132 analysis report identified: "Without intraday price data, we can only test whether observations predict daily max (meteorological question), not whether the market misprices based on this signal (trading question)." We now have intraday price data.

## Prior Repo Artifacts Consulted

1. `reports/research/intraday_metar_spike_trading/analysis_report.md` — v132 full analysis: H2 falsified with hourly IFS data
2. `reports/research/intraday_metar_spike_trading/research_brief.md` — v132 research brief with 20 sources
3. `resources/intraday_trading_research.md` — Three-hypothesis intraday plan (H1/H2/H3/H4/H5/H6)
4. `data/processed/merged_1min/` — 1-minute Kalshi bracket candles for all KXHIGH cities
5. `resources/market_mechanics/station_reference_notes.md` — ASOS/IEM data infrastructure notes
6. `reports/research/intraday_model_update_price_adjustment/analysis_report.md` — v145: price microstructure
7. `reports/research/settlement_time_convergence/analysis_report.md` — v146: mid-day momentum findings
8. `reports/research/unified_ev_pipeline/analysis_report.md` — v142/v143: full T-24h pipeline validation

## Source Register

Minimum: 8 sources (Prior Strategy Refinement). Target: 15-20.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?help | API Doc | 1-minute ASOS data source for all 13 stations | ASOS 1-minute data available from NCEI archive, ~24h delay, 917 US stations | ~24h availability delay means not real-time; only for research | Primary data source for actual observed temps at 1-min resolution |
| 2 | `data/processed/merged_1min/KHIGHLAX_merged.csv` | Repo Data | 1-minute Kalshi bracket candles with bid/ask/trade | ~1M rows for KXHIGH LAX, Jan-Jul 2026, with ensemble forecasts aligned | Bracket data is aggregated; fills are not tracked | Primary Kalshi price data at same resolution as ASOS |
| 3 | `reports/research/intraday_metar_spike_trading/analysis_report.md` | Repo Report | v132: H2 falsified with hourly IFS data | Key quote: "Without intraday price data, we can only test the meteorological signal" | Used wrong data (hourly IFS, not 1-min ASOS) | This test addresses the exact gap v132 identified |
| 4 | https://madis.ncep.noaa.gov/madis_OMO.shtml | Data Source | MADIS One-Minute ASOS — the source for IEM 1-minute data | MADIS ingests ASOS 1-minute obs from NWS, distributes to partners; temp data at 1-min resolution | MADIS is operational, not all stations report every minute | Establishes that 1-minute ASOS data is a real-time operational product, not just historical research data |
| 5 | https://www.weather.gov/asos/ | NWS Doc | ASOS system specification | ASOS temp sensor accuracy ±0.5°F; sampling rate 1/min for all variables | System-wide spec; individual stations vary | The 1-minute data has sensor accuracy well below bracket spacing (1-2°F) |
| 6 | `reports/research/unified_ev_pipeline/analysis_report.md` | Repo Report | Full T-24h pipeline validation | Pipeline passes all 5 falsification criteria; $156.77 PnL at T-24h | T-24h only, not intraday | The T-24h edge exists; intraday extension is the remaining problem |
| 7 | https://doi.org/10.1175/JTECH-D-25-0124.1 | Academic Paper | ASOS vs COOP temperature comparison (2026) | ASOS temperatures show mean diurnal bias of 0.2-0.8°F vs COOP, depending on station siting and maintenance | Single study, one comparison method | ASOS minutely data has known biases; the observation signal includes sensor noise |
| 8 | https://www.nws.noaa.gov/ops2/publications/asos_benchmark.pdf | NWS Doc | ASOS performance benchmarks | ASOS temperature: RMSE 1.0°F vs reference at 95th percentile; 99.9% data availability | Benchmark specs, not all stations meet them | The observation signal quality is sufficient for bracket-level trading |
| 9 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Repo Report | v145: model-update price adjustment falsified | Market does NOT react to fresh NWP model data; trade flow drives price, not model revaluation | Covers all 13 core cities | If the market doesn't react to model data, it may also not react to observation data — or the observation data may be different because it's a direct sensor reading, not a model output |
| 10 | https://www.weather.gov/media/ajk/brochures/DiurnalTemperature.pdf | NWS Training | Diurnal temperature cycle | Daily max typically 2-4h after solar noon; morning rates of change can be >5°F/h | Training material, not systematic study | Morning heating provides the strongest dT/dt signals |
| 11 | `reports/research/settlement_time_convergence/analysis_report.md` | Repo Report | v146: market converges to correct bracket by T-3h | Market is 97% accurate at T-3h; T-9h momentum signal real but small (1.1¢/trade) | Mid-day analysis, not 1-min data | The late-day convergence suggests observation signals may matter most in the morning window when uncertainty is highest |
| 12 | https://github.com/akrherz/iem/blob/main/scripts/ingestors/asos_1minute/parse_ncei_asos1minute.py | Repo Code | IEM's ASOS 1-minute data processing | IEM parses NCEI's 1-minute ASOS files; temp data in degrees F | Open-source ingest code | The 1-minute data ingestion and quality control pipeline is transparent |

### Challenging Sources (minimum 3)

| # | URL or repo path | Type | Extracted challenge | Why it complicates the hypothesis |
|---|---|---|---|---|
| C1 | `reports/research/intraday_model_update_price_adjustment/analysis_report.md` | Repo Report | v145: 0/13 cities show price response to fresh model data (HRRR daily-max deltas >10°F produce zero adjustment) | If the market ignores 10°F model deltas, why would it react to 1-2°F observation deltas? The market may be structurally late-adjusting for all information types |
| C2 | `reports/research/intraday_metar_spike_trading/analysis_report.md` | Repo Report | v132: Market-implied prob (21.2%) ≈ empirical hit rate (19.7%) for near-observation brackets; mean | The T-24h pricing already incorporates the observation information. The intraday question is whether new observations produce price adjustments — and v145 suggests the market may not react to any new information |
| C3 | Market microstructure constraint | Data limitation | The 1-minute Kalshi merged candle data reflects bid/ask snapshots, not actual trades. Fill rates and execution prices at the observation-reaction window are uncertain | Even if a price lag exists, the spread (100bps minimum) + low liquidity may make it impossible to exploit at size. A 1¢ edge on a 2¢ spread is not tradeable |
| C4 | https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py?help | API Doc | "There is an availability delay of about 24 hours due to the way NCEI collects the data from the ASOS sites" | The 1-minute ASOS data is NOT available in real-time. This research is backward-looking; a real-time implementation would need a different data source (MADIS direct feed, SynopticLabs API, or NWS real-time METAR) |

### Source Count Summary

- Total substantive sources: 12
- Mechanism/settlement/meteorology/microstructure/data-generation sources: 7 (#1, #4, #5, #7, #8, #10, #12) ≥ 5 ✓
- Challenging/complicating sources: 4 ≥ 3 ✓
- Repo artifacts: 6 (#2, #3, #6, #9, #11)

## Falsification Criteria

F1 (Cross-correlation lag): For at least 5/13 cities, the cross-correlation function between ASOS temperature changes (dT/dt) and bracket midpoint price changes must show a peak at a positive lag (ASOS leads price) of at least 5 minutes with |r| > 0.20. If no city shows this, the market does not systematically lag ASOS observations.

F2 (Spike-event price convergence): For ASOS temperature spike events (dT > 2°F in < 10 min near a bracket boundary), the bracket midpoint price must show a measurable adjustment within 15 minutes for at least 3 cities. If prices don't adjust at all (like v145 found for model data), the hypothesis is falsified.

F3 (Simple trading rule PnL): A simple trading rule — "when ASOS temp crosses within 1°F of a bracket boundary and dT/dt > 1°F/h, buy the bracket at the current ask and exit at the midpoint 15 minutes later" — must produce positive PnL across at least 60% of sampled events. If negative, the lag (if any) is not exploitable.

F4 (City generality): At least 5/13 core cities must show consistent positive PnL signal in the simple rule test.

F5 (Statistical significance): Permutation test (5000 shuffles of ASOS timestamps) must show p < 0.05 for the aggregate PnL of the simple rule across all tested cities.

## Data Plan

### ASOS 1-minute data
- **Source**: `https://mesonet.agron.iastate.edu/cgi-bin/request/asos1min.py`
- **Station IDs**: LAX, ATL, BOS, DCA, DEN, IAH, MIA, JFK, ORD, PHL, PHX, SEA, SFO
- **Variables**: tmpf (temperature in Fahrenheit)
- **Period**: 2026-01-01 to 2026-07-02 (matching 1-minute Kalshi data availability)
- **Resolution**: 1-minute (sample=1min)
- **Collection method**: Batch fetch per station per month via HTTP GET

### Kalshi 1-minute data
- **Source**: `data/processed/merged_1min/`
- **Files**: KXHIGH{ICAO}_merged.csv for each city
- **Key variables**: candle_ts_utc, yes_bid_open, yes_ask_open, midpoint, bracket_ticker, floor_strike, cap_strike, event_date

### Analysis approach
1. Collect ASOS 1-minute temperature data for all 13 cities
2. Align ASOS timestamps with Kalshi 1-minute bracket candles
3. For each event date, bracket, and minute: compute ASOS temp, dT/dt, and bracket midpoint change
4. Cross-correlation analysis: does ASOS temp change predict bracket price change?
5. Spike-event analysis: around ASOS temperature spikes near bracket boundaries, does bracket price adjust with a lag?
6. Simple trading rule simulation
7. Statistical validation (placebo tests, permutation tests)

## Leakage Risks

1. **Lookahead**: The ASOS 1-minute data from IEM is a complete archive. We must ensure that when simulating a trade at time T, we only use ASOS data from time <= T. The aligned analysis must respect temporal ordering.
2. **Bracket price timestamps**: The 1-minute Kalshi candle timestamps represent the end of the candle period (candle_ts_utc). An 11:00 UTC candle contains trades from 10:00-11:00. The ASOS observation at 10:58 should be compared to the candle starting at 10:59 or 11:00, not earlier candles.
3. **Multiple brackets per event**: A single ASOS temperature observation affects probabilities of multiple brackets simultaneously (the observed temp bracket and neighboring brackets). We must avoid double-counting correlated signals.
4. **Data quality**: ASOS 1-minute data has missing observations (sensor offline, maintenance). We must handle M (missing) values gracefully and not impute.

## Validation Split

- **Primary analysis**: All 13 cities, all available events in Jan-Jun 2026
- **Walk-forward**: Split into 3-month train/test periods (Jan-Mar train, Apr-Jun test)
- **Placebo**: (a) Shifted timestamps: advance ASOS temp timestamps by 7 days, run same analysis — PnL should be zero; (b) Reversed signals: sell instead of buy — PnL should be negative
- **Fee sensitivity**: Test at 0, 100, 200% of baseline Kalshi fees
- **Permutation test**: 5000 shuffles of ASOS temp time series (preserving bracket data) to generate null PnL distribution

## Execution Constraints

1. **ASOS data latency**: Historical IEM data has ~24h delay; real-time trading would need direct NWS/MADIS feed or SynopticLabs API. If this strategy works, deployment requires a different data source.
2. **Fill risk**: The simple rule assumes fills at the ask price. Actual fills may be worse (slippage) or better (price improvement). Taker fills are conservative.
3. **Liquidity**: KXHIGH markets vary from liquid (LAX, NYC, CHI) to thin (DCA, PHL). At peak observation-signal times, liquidity may be lowest. Trade size is a binding constraint.
4. **Bracket diversity**: Each event has ~10 brackets. A single ASOS observation affects probabilities differently for each bracket. The most affected brackets are those whose boundary is within 2°F of the observed temp.
5. **Spread**: KXHIGH minimum spread is 100bps (1¢ on $1). Any edge below 1¢ is consumed by the spread.
6. **Kalshi settlement timing**: KXHIGH settles at 23:59 UTC (7:59 PM EDT / 4:59 PM PDT). The strongest observation signals (morning heating at ~14-18 UTC, afternoon peaks at ~20-23 UTC) occur during the trading day.

## Result Summary

(TBD after analysis)
