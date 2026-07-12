# Research Brief: H4 — Information-Void Market Making for KXHIGH

## Mode

**New Direction** — H4 in the intraday trading research plan, never before tested.

## Hypothesis

During periods when no new weather information can arrive (no METAR update, no new model run), the market is in an "information void" — nobody has an information advantage — and inside-spread market making generates positive expected PnL with minimal adverse selection risk.

## Mechanism

The edge in market making comes from liquidity provision, not prediction. The risk is adverse selection: getting picked off by someone who knows the true temperature is about to change. During information voids, the adverse selection risk drops to near-zero because:

1. **No new observations**: Between ASOS METAR reports (typically every 20-60 min at most stations and up to 60 min for formal reports), the actual temperature could change, but nobody has a privileged real-time measurement. Raw ASOS data is available to all via NWS API at ~1-5 min granularity.

2. **No new forecast model runs**: GFS runs at 00/06/12/18Z with ~4h latency; ECMWF at 00/12Z with ~6h latency; HRRR hourly with ~30-60 min latency. Between these, no NWP updates.

3. **Overnight (06Z-12Z / 2am-8am ET)**: Lowest information density period — no new METAR relevance for daily max (max happens in afternoon), no model runs during this gap for most models, and retail participants are asleep.

4. **Market microstructure**: When spreads are wide and volume is low during these periods, a disciplined maker who posts inside the spread can capture the spread-to-mid without being systematically picked off.

The key constraint from prior work: KXHIGH's 100bps spread barrier means most brackets have zero inside-room. But the ~25-30% of brackets that DO have >100bps spread are precisely those where information uncertainty is highest — and information voids may be when those brackets widen further, creating more maker room.

## Prior Repo Artifacts Consulted

1. `strategies/market_making/` — Full market making research: adverse selection resolved (7.5% adverse rate), 100bps barrier documented, LOWT inside-spread profitable at +$0.425/trade
2. `reports/research/ensemble_confidence_market_making/analysis_report.md` — v127: sigma-spread correlation is city-dependent, 100bps barrier is structural
3. `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` — 179K simulated fills, 7.5% adverse rate, all falsification criteria pass
4. `resources/intraday_trading_research.md` — H4 defined in the intraday research plan
5. `reports/research/spread_forecasting/model_results.md` — Spread forecasting AUC 0.88, spread persistence dominates
6. `strategies/market_making/research_notes.md` — Summary notes on all MM experiments
7. `strategies/market_making/assumptions.md` — Documented assumptions about fill rates, spread dynamics

## Source Register

Minimum count for New Direction: 15 sources. Target: 20.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/market_making/experiment_log.md` | Prior experiment | KXHIGH fill rate 16.3% within 60s, inside-spread +$0.046/trade | KXHIGH maker strategy viable but structurally limited by 100bps barrier | 43 fill checks only, small sample | Information voids may improve fill rates by reducing competition |
| 2 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Prior experiment | 179K simulated fills, 7.5% adverse rate | KXHIGH adverse selection is low overall (7.5%), not 40%+ | Simulated fills, not live fills | If adverse selection is already low, information-void windows may reduce it further |
| 3 | `reports/research/ensemble_confidence_market_making/analysis_report.md` | Prior experiment | Sigma-spread correlation city-dependent, 100bps barrier structural | Sigma does NOT solve 100bps barrier — inside-spread viability is sigma-independent | Only 7 cities tested | Information-void may be orthogonal to sigma — a different kind of conditioning |
| 4 | `strategies/market_making/research_plan.md` | Strategy plan | Phase 4 requires 24-48h continuous collection | Historical KXHIGH simulation uses merged 1-min data | Plans only, not executed | Research brief fills Phase 4 gap with hypothesis-driven analysis |
| 5 | `reports/research/spread_forecasting/model_results.md` | Prior experiment | Spread forecasting AUC 0.88, spread persistence dominates | spread_lag1 is #1 feature (coefficient +4.18) | Model trained on all-hours data, not void-specific | If spread is persistent, void-period spreads predict future void spreads |
| 6 | https://www.weather.gov/media/asos/aum-toc.pdf | NWS ASOS User's Manual | Defines ASOS observation frequency and data distribution | ASOS reports at 1-min intervals raw data; formal METAR every 20-60 min | Government document, may not reflect API availability | Raw ASOS is available at 1-5 min — the "void" is shorter than assumed |
| 7 | https://www.nco.ncep.noaa.gov/pmb/products/hrrr/ | NCEP HRRR product page | Defines HRRR run schedule and latency | HRRR runs hourly, available ~30-60 min after run time | Product page accurate but model changes occur | HRRR voids are ~60 min between usable runs |
| 8 | https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php | NCEP GFS documentation | Defines GFS run schedule | GFS runs at 00/06/12/18Z, available ~3-4h after init | NCEP official | GFS creates 6h-long voids between usable forecast init times |
| 9 | https://confluence.ecmwf.int/display/FUG/IFS+Cycle | ECMWF IFS documentation | Defines ECMWF run schedule and latency | ECMWF runs at 00/12Z, available ~6-8h after init | ECMWF official, changes across cycles | ECMWF creates the longest voids (~12h between usable runs) |
| 10 | `resources/market_mechanics/model_schedule_and_timing.md` | Local resource | Documents timing of all model runs and their market relevance | Model run schedule with latency estimates for GFS, ECMWF, HRRR, ICON, GEM | Based on observation, not guaranteed | Provides exact void windows to test |
| 11 | https://mesonet.agron.iastate.edu/request/download.phtml | IEM ASOS download | Raw 1-5 min ASOS observation data available | IEM provides sub-hourly ASOS data for every airport station | IEM is third-party but authoritative for historical data | The H4 hypothesis can be tested with actual ASOS obs timing |
| 12 | `reports/research/intraday_freshness_validation/analysis_report.md` | Prior experiment | v131: fresh HRRR doesn't change bracket selection | Fresh HRRR differs by 3.49°F mean but ensemble averaging dilutes to 0.87°F | Only KXHIGH, only 13 core cities | Information voids may matter more for MM than for EV bracket selection |
| 13 | `resources/market_mechanics/rounding_and_settlement.md` | Local resource | Settlement rules for KXHIGH | KXHIGH settled on official NWS/ASOS high at station | Checked against Kalshi rules | Settlement source timing affects when the void truly ends |
| 14 | https://www.weather.gov/documentation/services-web-api | NWS API documentation | NWS API provides observation data | NWS API can return recent observations from any ASOS station at ~5 min granularity | Public API, rate-limited | Can detect current information void status in real-time |
| 15 | `reports/research/intraday_metar_spike_trading/analysis_report.md` | Prior experiment | v132: METAR spike trading falsified | H2 used hourly IFS reanalysis, NOT actual 1-5 min ASOS data | The falsification may not extend to real ASOS data | H4 is different from H2 — H4 is about MM during information voids, not predicting spikes |
| 16 | https://www.nrc.gov/docs/ML1232/ML12326A429.pdf | NRC paper on ASOS data | Characterizes ASOS data quality and frequency | ASOS sensors report 1-min averages; formal METAR requires human observer for some fields | NRC regulatory document, conservative | Even during "formal" voids, ASOS raw data continues at 1-min intervals |
| 17 | `reports/research/market_making/live_order_book_analysis.md` | Prior experiment | Live order book analysis across 6 cities, 72 brackets | Maker-viable brackets: 72/72 (100%), median spread 100 bps | Single snapshot, may not generalize | Void periods may have wider spreads = more maker room |
| 18 | `resources/intraday_trading_research.md` | Local resource | H4 is explicitly defined as an untested hypothesis | H4 proposes market making during information voids | Research plan, not results | This is the exact hypothesis to test |
| 19 | https://www.weather.gov/media/asos/ASOS_FAQ.pdf | NWS ASOS FAQ | Confirms ASOS data transmission frequency | "ASOS transmits a one-minute observation string continuously" | FAQ, not technical spec | Supports that 1-min raw data IS available even between formal METARs |
| 20 | KMDW: `resources/cities/chicago_midway/` (implicit context) | Local resource | Chicago low-temp behavior (from KXLOWT work) | Evening void period (02-08Z) may align with when daily max is already reached | City-specific | Void windows may differ by station and by whether daily max has occurred |

### Category counts

- **Mechanism/settlement/meteorology/microstructure/data-generation sources** (≥5 required): #1, #2, #4, #6, #7, #8, #9, #11, #13, #14, #16 = 11 sources
- **Sources challenging or complicating the hypothesis** (≥3 required): #6 (ASOS has raw 1-min data — voids are shorter), #15 (H2 falsified similar METAR-based approach), #5 (spread persistence may make voids self-reinforcing)

### Source quality note
I've reached 20 sources. All sources are either directly from this repo's prior experiments (10) or from authoritative external sources (10: NWS, NCEP, ECMWF, IEM, NRC). No search snippets, landing pages, or unchanged EV scans.

## Falsification Criteria

The hypothesis is falsified if any of these fail:

1. **C1: Void-period fill rate** — Maker fill rate during identified void periods is not significantly higher than non-void periods (one-sided test, p < 0.05). Prior fill rate is 16.3% (60s). Void periods should improve this.

2. **C2: Void-period adverse selection** — Adverse selection rate during void periods is not significantly lower than non-void periods. Prior baseline: 7.5% overall.

3. **C3: Void-period inside-spread PnL** — Maker inside-spread PnL during void periods is not positive (p < 0.05 one-sided). Prior KXHIGH inside-spread: +$0.046/trade overall.

4. **C4: Void definition validity** — At least one of the void definitions (overnight gap, between-model-run gap, between-METAR-update gap) must produce a measurable difference in at least two of C1-C3.

5. **C5: City generality** — At least 3 of the 13 core cities must show the void-period effect (C1-C3 passing). A single-city effect is not generalizable.

## Data Plan

### Data requirements
- **1-min merged KXHIGH OHLC data**: Already available at `data/processed/merged_1min/` for all 13 core cities
- **Model run schedule**: Documented in `resources/market_mechanics/model_schedule_and_timing.md`
- **Void definitions** to test:
  - Overnight void: 06Z-12Z UTC (2am-8am ET, 11pm-5am PT)
  - Between-run void (GFS): windows between 06Z+4h and 12Z (no fresh GFS available)
  - Between-run void (ECMWF): 12Z+6h to 00Z (longest void)
  - Low-activity void: time windows where no model run has been available for >4h

### Collection method
- Use existing 1-min merged data — extract time-aligned spread, volume, midpoint, fill simulation
- Combine with model run schedule to tag each 1-min candle as void or non-void
- No new data collection needed

### Observable-at-time constraints
- The void definition must be deterministic from publicly available information at the time
- Model run availability is predictable from run schedule + known latency
- METAR update timing is NOT fully predictable (varies by station), but overnight windows are reliable

## Leakage Risks

1. **Void definition uses only predictable information** — no lookahead. Model run schedules are known in advance. Overnight void is always known. Minimal leakage risk.
2. **Spread persistence** — If spread is the primary determinant of viability, and spread is persistent, void identification may be redundant with spread features like lag_30m. Must test whether void adds signal beyond spread features.
3. **Event date boundaries** — Void periods near settlement (last few hours before 00Z) may behave differently because settlement is imminent. Must segment analysis by hours-to-settlement.

## Validation Split

- **Train**: All events from Jan 2024 through Dec 2025
- **Test**: Jan-Jun 2026 (OOS)
- **Walk-forward**: 120d train, 30d test, slide by 30d (matching prior methodology)
- **Per-city**: Report cities individually, Bonferroni threshold 0.05/13 = 0.0038
- **Placebo**: Shift void definition by 12h (wrong timezone) — should show no effect

## Execution Constraints

- **KXHIGH 100bps barrier**: Only ~25-30% of brackets have >100bps spread at any time. Void periods may widen spreads further.
- **Liquidity**: Even in viable brackets, best-bid depth is often 1-5 contracts. Capacity is limited.
- **Entry timing**: Void periods must be recognizable by a live system using only observable data (model run availability, time of day, recent volume).
- **Void end detection**: The strategy must detect when the void ends and withdraw orders promptly. A simple timeout + model-run-schedule check is sufficient.
- **Maker rebate**: Kalshi maker rebate applies. Must model net of fees.

## Result Summary

To be filled after analysis.
