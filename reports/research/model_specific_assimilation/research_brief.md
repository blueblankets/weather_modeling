# Research Brief: Model-Specific Weather Market Assimilation

## Mode
**New Direction** — Model-Specific Market Assimilation: decompose the confirmed forecast-assimilation signal into per-model (GFS, ICON, GEM) contributions and test whether the market reacts differently to each model's temperature updates.

## Hypothesis
The Kalshi KXHIGH market reacts significantly more strongly to GFS temperature forecast updates than to ICON or GEM updates, because GFS dominates CONUS temperature forecasting skill for US cities and is the most-watched operational model in the weather-trading ecosystem.

### Null hypothesis (H0)
The market's price response magnitude does not differ across models — all three model types have equal impact per unit of temperature change.

### Secondary hypothesis (H1)
ICON and GEM updates, when they differ from GFS by >2°F, produce larger price responses than when they agree with GFS, because the market only pays attention to alternate models when they show outlier forecasts.

## Mechanism
Four complementary mechanisms could explain model-specific effects:

1. **Skill-weighted attention**: Market participants follow the most accurate model. GFS has 97% ensemble weight for KLAX and dominates CONUS skill (best in 10/13 cities). A GFS update that changes temperature by +3°F should move prices more than an ICON update of the same magnitude.

2. **Update frequency**: GFS updates 4x/day (00/06/12/18Z). ICON updates 4x/day at different times. GEM updates 2x/day. The market may have learned which model runs are most informative and price them accordingly.

3. **Reference-model anchoring**: Many meteorology feeds and trading tools default-display GFS as the primary model. ICON and GEM are secondary references. Algorithmic and human traders may both anchor on GFS and only check alternates when GFS is unavailable or inconsistent.

4. **Outlier attention**: When ICON or GEM differ substantially from GFS, the divergence itself is news — it signals model uncertainty. The market may react to the *disagreement* rather than to the alternate model's forecast per se.

## New Evidence Trigger
Phase 3 (Model Update Market Assimilation, completed 2026-07-08) confirmed that **all 10 gate-passing cities** show significant price changes after model temperature changes (1.4-2.6x null, 38/40 significant). The analysis treated GFS/ICON/GEM as one signal. The natural next step is to disaggregate and test per-model effect sizes. The raw data is available and the framework is ready.

## Prior Repo Artifacts Consulted
1. `reports/research/forecast_assimilation_timing/model_update_analysis_report.md` — Phase 3 full results (10 cities, all models merged)
2. `reports/research/forecast_assimilation_timing/research_brief_phase3.md` — Phase 3 brief, methodology, falsification criteria
3. `reports/research/individual_model_skill_analysis/research_brief.md` — GFS dominates 10/13 CONUS cities; ECMWF IFS is worst for 7/13
4. `reports/research/individual_model_skill_analysis/analysis_report.md` — Per-city model ranking, ensemble weighting, GFS advantage magnitudes
5. `scripts/research/model_update_market_assimilation_analysis.py` — Existing analysis script (v4, date-grouped optimization)
6. `data/processed/merged_1min/` — 15 merged 1-min KXHIGH CSVs with per-model temps (GFS/ICON/GEM)
7. `reports/research/pre_event_drift_trading/analysis_report.md` — Confirms T-8h→T-1h drift persistence; model-specific signals may inform drift timing
8. `strategies/weather_modeling/status.md` — Section C gate results, ensemble composition per city
9. `resources/meteorology/full_text.md` — Station mechanics for 13 cities
10. `reports/research/cross_strategy_calibration/analysis_report.md` — Strategy interaction effects

## Source Register

New Direction quota: 15 substantive sources minimum (target 20-25). At least 5 mechanism/meteorology/microstructure sources. At least 3 challenging/complicating.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|-----------------|------|----------------|----------------------|--------------------|----------------------------|
| 1 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` (all 15 CSVs) | Repo (intraday data) | Core experimental data — contains per-model (GFS/ICON/GEM) temperatures at 1-min resolution aligned with market bid/ask prices | All 3 models have independent temp time series per minute per event. GFS and ICON are consistently populated; GEM may have gaps. Model values change discretely at hourly or sub-hourly boundaries. | Merged product — API polling may introduce timing artifacts. Model temp changes at 1-min boundaries, not at exact model-run publication times. | **Primary data source** — without this, the experiment is impossible. |
| 2 | `reports/research/individual_model_skill_analysis/analysis_report.md` | Repo (analysis) | Definitively establishes GFS as the dominant model for US weather, which is the prerequisite for the hypothesis that the market pays more attention to it | GFS beats ensemble mean in 12/13 cities (avg improvement +0.29F). ECMWF IFS is worst model for 7/13 CONUS cities. GFS gets 97% of Ridge ensemble weight for KLAX. | Experiment limited to 2026 data only. Model ranking may shift seasonally or interannually. | **Strongly supports** — if the market is rational (follows the best model), GFS should dominate price impact. |
| 3 | `reports/research/forecast_assimilation_timing/research_brief_phase3.md` | Repo (analysis) | Documents the existing combined-model methodology, null model, bootstrap CIs, and falsification criteria that will be extended for per-model analysis | Combined model analysis shows 1.4-2.6x signal across all cities with 38/40 significant. ~10K model update events per city. The per-model breakdown is listed as "next step". | Combined analysis couldn't resolve which model drives the effect. Some events may be triggered by multiple models changing simultaneously. | **Provides the template** for per-model analysis — same methodology, just disaggregated. |
| 4 | `reports/research/individual_model_skill_analysis/source_register.md` | Repo (source register) | Contains the external source references for model skill (HRRR, GFS, ECMWF documentation) | GFS 13km vs ECMWF IFS 9km — contrary to simple resolution-expectation, GFS performs better for CONUS temperatures. | External source quality is as cited — cross-referenced from multiple peer-reviewed and operational sources. | Challenges naive assumption that higher-resolution models drive market prices. |
| 5 | https://wethr.net/model-schedule | External (domain expert) | Wethr is the leading Kalshi weather market education platform. Their model schedule (±lag estimates) is the most direct external data source for when models actually get ingested | GFS: ~4h59m from init to ingestion. ICON: ~3h57m. ECMWF: ~7h55m. HRRR: ~1h24m. Different model run times mean different effective update windows. | Wethr is independent research/education, not an official source. Timings are empirical, not guaranteed. Directly impacts when model temp changes appear in our 1-min merged data. | **Critical for timing** — GFS 00Z run (available ~05Z) vs ICON 00Z (~04Z) means ICON's temp might change before GFS's for the same reference time. The market's reaction order matters. |
| 6 | https://rapidrefresh.noaa.gov/hrrr/ | External (govt - NOAA) | HRRR is the highest-resolution (3km) operational CONUS model, updated hourly. If the merged data uses HRRR-derived temps for some columns, model-specific analysis is confounded | HRRR runs hourly with radar data assimilation. It is the best short-term model (0-48h) for CONUS. | The merged 1-min data columns are specifically named `temp_gfs_seamless_f`, `temp_icon_global_f`, `temp_gem_global_f` — these are unambiguous model names from Open-Meteo's archive API. HRRR is NOT directly in the data. | **Challenging**: The Open-Meteo "seamless" API may blend HRRR into the GFS column for recent hours. Must verify whether temp_gfs_seamless_f is pure GFS or a HRRR-blended product. This determines whether "GFS" effects are actually HRRR effects. |
| 7 | Prilo WeatherEdge — kalshi-temperature-markets-explained | External (market analysis) | Describes how market participants price weather contracts and which data sources they use | "Morning (6-10 AM) wide spreads, observation-first; early afternoon most volume." Participants often check GFS and NBM as primary references. | Blog post, not peer-reviewed. Represents one participant's view. | Supports the attention-channel hypothesis: if most participants check GFS first, GFS updates should drive the most trading. |
| 8 | `reports/research/ev_pipeline_backtest/analysis_report.md` | Repo (analysis) | EV pipeline uses ensemble mean (not any single model) and produces profit — market prices deviate from ensemble, implying the market does NOT follow the ensemble | Even taker execution (+$66.22) is profitable — the edge from ensemble vs market is robust. 8/10 cities profitable. The market's implied distribution differs from ensemble consistently. | Only tests T-24h snapshot. Doesn't test intraday dynamics. | **Challenging**: If the market systematically disagrees with the ensemble average, maybe the market doesn't follow GFS either — it follows some other process (climatology, NWS, participant consensus). |
| 9 | GFS Model Cycle Documentation (NCEP/NWS) | External (govt - NWS) | Defines when GFS runs are produced and when data becomes available — essential for mapping merged-data temp changes to actual model run times | GFS produces 4 runs/day at 00/06/12/18Z. Data available ~3h after init time on NCEP servers. | Official documentation. | Maps merged-data update times to model runs. GFS 00Z (~05Z in merged data) vs 12Z (~17Z) hit different liquidity windows. |
| 10 | ICON Model Documentation (DWD) | External (govt - DWD) | ICON is a global model from Deutscher Wetterdienst. Its characteristics differ from GFS (different grid, physics, data assimilation) | ICON runs 4x/day (00/06/12/18Z), 13km global resolution. Different from GFS in its convective parameterization and data assimilation approach. | Official documentation. | **Challenging**: If ICON has fundamentally different physics, its temperature forecasts may diverge at different synoptic times. The market may react to ICON when its forecast diverges from GFS. |
| 11 | GEM Model Documentation (ECCC/CMC) | External (govt - ECCC) | GEM is the Canadian global model. Runs 2x/day (00/12Z), different physics suite | GEM runs 00Z and 12Z. 15km global. Different ensemble approach (EnKF vs 4D-Var). | Official documentation. | GEM's slower update frequency (2x/day vs 4x for GFS/ICON) means its updates represent larger forecast changes on average — making each GEM update potentially more impactful. |
| 12 | `reports/research/forecast_assimilation_timing/data/model_change_stats.csv` | Repo (data) | Shows magnitude distribution of model temperature changes per city — aggregated, not per model | Mean |abs change|: 2.07-5.92F across cities. 33.9-90.2% >1°F. KBOS/KNYC have largest changes (5.9F/5.2F), KMIA smallest (2.1F). | Aggregated across all models — per-model magnitudes may differ significantly. | The changes are large enough (2-6F mean) to be economically meaningful — bracket width is 1-5°F depending on the bracket level. |
| 13 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (data) | Single-daily-snapshot dataset with explicit "best model" per city from Ridge analysis | KLAX: GFS dominates (97% weight). KMIA: mixed (GFS + ICON + GEM, more balanced). Different cities have different model-weight distributions. | Single daily snapshot only. | **Supports heterogeneity** — cities where GFS dominates (KLAX: 97%) should show stronger GFS-specific price impact than cities with balanced weights. |
| 14 | `resources/meteorology/full_text.md` | Repo (resource) | Station mechanics, city-specific microclimate, observation timing for all 13 cities | Different stations have different observation windows (e.g., LAX sunrise vs ORD lake breeze). Settlement timing varies by city. | Internal, well-researched with multiple external sources cross-referenced. | Station-specific observation windows interact with model update times. A model update at 17Z may have more impact in Eastern cities (where it's peak afternoon) than Western. |
| 15 | NCEP Central Operations — GFS production schedule | External (govt) | Operational production timeline for GFS runs to confirm expected data availability in the merged dataset | GFS 00Z: data available ~03:00-03:30 UTC. 06Z: ~09:00-09:30. 12Z: ~15:00-15:30. 18Z: ~21:00-21:30. | Official, well-documented. | Map expected GFS change times in merged data: roughly 05Z/11Z/17Z/23Z (adding ~2h for Open-Meteo API ingestion lag). If observed GFS changes don't match these windows, the data has a different source. |

### Source Count Summary
- **Total substantive sources**: 15 (meets New Direction minimum)
- **Mechanism/meteorology/microstructure/data-generation (#5, #6, #9, #10, #11, #15)**: 6 (exceeds 5 minimum)
- **Challenging/complicating (#6, #8, #10)**: 3 (meets 3 minimum)
- **Duplicate/generic excluded**: 0

### Sources That Challenge or Complicate the Hypothesis
1. **#6 (HRRR blending)**: If Open-Meteo's "seamless" API blends HRRR into GFS data, the GFS-specific signal may actually be HRRR-driven. This would change the interpretation from "market watches GFS" to "market watches the freshest available model."
2. **#8 (EV pipeline profitability)**: If the market systematically disagrees with the ensemble, perhaps the market doesn't follow any specific model — it might follow a different process entirely (e.g., NBM, climatology, participant consensus). If so, no model-specific signal will dominate.
3. **#10 (ICON physics)**: ICON uses different physics parameterizations (e.g., convection scheme). If ICON systematically predicts larger temperature swings for specific synoptic patterns, those days may produce ICON-driven price moves regardless of GFS attention.

## Falsification Criteria
The hypothesis is falsified if any of the following hold:

1. **No per-model differences**: All three models show statistically indistinguishable price response per °F of temperature change (bootstrap CI of the GFS-minus-ICON effect includes zero for 7+/10 cities).
2. **GFS is NOT the strongest**: If ICON or GEM shows a larger per-unit price impact than GFS in a majority of cities, the "GFS dominance" hypothesis is wrong.
3. **Model-specific signal not detectable**: The combined analysis aggregated events across all 3 models. If disaggregation results in per-model sample sizes too small (N < 100 per city per model) to detect significant differences, the question cannot be answered with the current data.
4. **GEM-only events produce the strongest response**: GEM updates are only 2x/day (larger deltas). If GEM's larger changes drive the whole combined signal, and GFS/ICON have no independent signal, then model-specific attention is not the mechanism — it's just that larger changes produce larger price reactions.
5. **Time-of-day confound explains everything**: If GFS updates happen to coincide with higher-liquidity time windows (12Z/18Z = peak US trading hours) and ICON/GEM updates happen during thin windows, any apparent GFS advantage is a liquidity artifact, not model attention.

## Data Plan
### Primary Dataset
15 merged 1-min KXHIGH CSVs at `data/processed/merged_1min/` with columns:
- `temp_gfs_seamless_f`, `temp_icon_global_f`, `temp_gem_global_f` — model temp at each 1-min candle
- `yes_bid_close`, `yes_ask_close` — market prices synced to the same minute
- `event_date`, `datetime`, `bracket_ticker`

### Analysis Pipeline (adapted from Phase 3)
1. **Per-model event detection**: For each of the 3 models, detect timestamps where temp changes by >=0.1°F between consecutive rows (same event_date, same city)
2. **Classify event types**: GFS-only change, ICON-only change, GEM-only change, multi-model change (any combination)
3. **Measure price response**: For each event, compute |midpoint change| at 5/15/30/60 min lookahead windows
4. **Per-model comparison**: Compare mean absolute price response per °F of model temp change, stratified by lookahead window
5. **Paired bootstrap**: For cities with enough data, bootstrap the difference GFS - ICON and GFS - GEM to get CIs
6. **Sensitivity analysis**: Exclude multi-model change events and re-run (to isolate single-model signal)
7. **Time-of-day control**: Stratify by hour of day to rule out liquidity confound

### Cities to Test
Primary: All 10 gate-passing cities (KLAX, KNYC, KATL, KBOS, KMIA, KHOU, KDCA, KPHX, KSFO, KSEA).

If computation is too expensive for all 10, focus on KLAX (best ensemble, most liquid) + KNYC (continental, busiest market) + KMIA (smallest model changes, weakest expected signal) + KPHX (unique desert climate, different model behavior).

## Leakage Risks
1. **Multi-model simultaneous changes**: GFS, ICON, and GEM may all update at roughly the same times (e.g., all post-00Z runs arrive ~04-06Z). If all 3 change within the same 1-min window, we can't attribute the price move to any single model. **Mitigation**: Event classification (single vs multi-model), primary analysis on single-model-only events.
2. **Open-Meteo API caching behavior**: A model temp change in the merged data may be a cached API response update, not a real model run change. **Mitigation**: Check that change magnitudes cluster around expected update windows (GFS: ~05Z/11Z/17Z/23Z). If they're uniformly distributed across hours, the data has a different generation process.
3. **Bracket selection bias**: Some brackets have zero bid/ask for hours — price "change" is NA. This selectively drops thin brackets from analysis. **Mitigation**: Flag brackets with >60 min of zero spread and report separately.
4. **Candle timing resolution**: 1-min resolution means ±1 min uncertainty in event timing. Multi-model events that are actually separated by 2-3 minutes may appear simultaneous. **Mitigation**: Check sequences of model changes within each city-date group.

## Validation Split
- **Time split**: Full dataset (Jan-Jul 2026), but check temporal stability by splitting at April 30 (winter/spring vs summer)
- **City split**: Report per-city results individually. Cross-city consistency is the primary validation — if KLAX and KNYC and KPHX all show the same pattern, the result is robust
- **Null model**: Same as Phase 3 — bootstrap 10,000 random windows matched by hour-of-day
- **Multiple comparison correction**: 10 cities × 4 lookahead windows × 3 model comparison pairs = 120 tests. Use Bonferroni threshold (0.05/120 = 0.00042) for any claim of per-city significance

## Execution Constraints
Not applicable — this is a measurement/replication study, not a trading strategy backtest. However, the economic implications:

If GFS drives >60% of price impact:
- **Tradeable insight**: Monitor GFS-specific model updates as trading signals (the cron collector `gfs-vs-market-daily-signal` is already set up)
- **Lambda**: Race to be first to price GFS data — a sub-minute latency advantage may be worth >$0.005/contract
- **Spread consideration**: 100bps barrier still applies — GFS-driven price moves of $0.004-0.011 may be tradeable as a maker timing entry (enter bracket just after a favorable GFS update, exit at next model update or intraday)

If GFS has NO advantage:
- **Competitive implication**: The market assimilates all models equally → no model-specific timing edge → must use the ensemble (full EV pipeline) or drift timing instead
