# Research Brief: HRRR Integration for MIN Temperature (LOWT)

## Mode

**New Direction** — Add HRRR (3km CONUS) daily min temperature forecasts to the LOWT 3-model ensemble (GFS/ICON/GEM) and test whether it closes the Section C gate for KXLOWT markets.

## Hypothesis

Adding HRRR min temperature forecasts to the 3-model LOWT ensemble (GFS/ICON/GEM) will close the Section C gate (ensemble MAE < market mu_k MAE) for at least 2 of 3 LOWT cities (KLAX, KMDW/KORD, KSFO), enabling the EV pipeline to run with validated forecast skill for min-temperature markets.

## Mechanism

1. **Resolution mismatch drives min-temp errors more than max-temp errors.** Min temperature occurs near dawn, when boundary-layer decoupling, nocturnal radiative cooling, and local terrain/urban effects dominate. These processes operate at 1-10km scales that 13-25km global models (GFS/ICON/GEM) systematically misrepresent. HRRR's 3km grid with hourly assimilation resolves these explicitly.
2. **HRRR succeeded for max temp in all 13 cities.** In v87, HRRR integration improved ensemble MAE for ALL 13 KXHIGH cities by an average of 0.74°F, closing the Section C gate for previously-failing KPHL, KORD, KDEN. The same resolution advantage should apply to min temp.
3. **Coastal cities benefit most from HRRR min temp.** KLAX and KSFO have strong marine-layer influences that affect overnight minima. The 3-model ensemble shows a +30.9% improvement over GFS alone for KSFO min temp (from v91 LOWT ridge analysis) — adding HRRR may push it past the market's mu_k.
4. **HRRR's warm bias in summer/dry conditions and cold bias in winter/valley conditions (documented in v87 brief)** creates orthogonal error structure vs global models. An ensemble combining both resolution classes should have lower variance and better calibration than the 3-model global-only ensemble.
5. **The Section C gate is a hard prerequisite for EV pipeline validity.** Without the gate, the permutation test shows PnL is driven by structural SELL bias rather than predictive skill (v91). Closing the gate would directly address this criticism.

## New Evidence Trigger

N/A — this is a New Direction. However, it is directly motivated by three recent results:
- v87: HRRR max-temp integration closed Section C gate for all 13 KXHIGH cities (+0.74°F avg improvement)
- v91: LOWT 3-model ensemble fails Section C gate for both CHI (KMDW: +0.146°F behind market) and SFO (KSFO: +0.057°F behind market)
- v91 recommendation: "HRRR integration for min temp is the #1 improvement to close Section C gate"

## Prior Repo Artifacts Consulted

1. `reports/research/lowt_ev_pipeline_backtest/research_brief.md` — v91 LOWT EV pipeline brief (20 sources)
2. `reports/research/lowt_ev_pipeline_backtest/analysis_report.md` — LOWT Section C gate results: KMDW +0.146F, KSFO +0.057F
3. `reports/research/lowt_ev_pipeline_backtest/lowt_section_c_gate.csv` — Per-city gate metrics
4. `reports/research/hrrr_ensemble_integration/research_brief.md` — v87 HRRR max-temp integration brief (15 sources)
5. `reports/research/hrrr_ensemble_integration/analysis_report.md` — HRRR max-temp results: all 13 cities improved
6. `reports/research/hrrr_ensemble_integration/ensemble_results.csv` — Per-city MAE comparison: baseline vs +HRRR vs HRRR+GFS
7. `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv` — Raw HRRR max-temp data (11,857 datapoints across 13 cities)
8. `scripts/research/hrrr_ensemble_integration.py` — Script for fetching HRRR max temp and training Ridge ensembles
9. `scripts/research/lowt_ev_pipeline_backtest.py` — LOWT EV pipeline implementation
10. `strategies/weather_modeling/ridge_coefficients_lowt_min_temp.json` — 3-model LOWT Ridge coefficients
11. `data/external/ensemble_hourly/ensemble_KMDW_hourly.csv` — Hourly KMDW ensemble data (GFS/ICON/GEM, 2024-01 to 2026-06)
12. `data/external/ensemble_hourly/ensemble_KSFO_hourly.csv` — Hourly KSFO ensemble data (GFS/ICON/GEM)
13. `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` — Hourly KLAX ensemble data (GFS/ICON/GEM)
14. `data/external/acis_KORD_daily.csv` — ACIS ground truth for Chicago (mint, maxt columns)
15. `data/external/acis_KSFO_daily.csv` — ACIS ground truth for San Francisco
16. `data/external/acis_KLAX_daily.csv` — ACIS ground truth for Los Angeles
17. `data/raw/KXLOWTCHI_prices.csv` — KXLOWT Chicago T-24h market prices
18. `data/raw/KXLOWTSFO_prices.csv` — KXLOWT San Francisco T-24h market prices
19. `data/raw/KXLOWTLAX_prices.csv` — KXLOWT Los Angeles T-24h market prices
20. `LOOP_STATE.md` — Current loop state showing HRRR integration as logical next step

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | https://rapidrefresh.noaa.gov/hrrr/ | Meteorology — model documentation | Official HRRR description. 3km CONUS with hourly updates | HRRR is NOAA's operational CONUS convection-allowing model at 3km, updated hourly | Model documentation is self-promotional; actual skill varies | Core source — confirms HRRR is the right model for sub-synoptic CONUS prediction |
| 2 | https://doi.org/10.1175/WAF-D-20-0215.1 | Meteorology — academic paper | HRRRv4 2m temperature bias characterization (2021) | HRRR has warm bias (0.5-1.5°C) summer afternoon over dry soils; cold bias (-1 to -2°C) winter overnight in valleys | Study of HRRRv4; current version may differ | HRRR min-temp bias matches terrain/season — bias correction via Ridge ensemble is standard |
| 3 | https://doi.org/10.1175/MWR-D-14-00143.1 | Meteorology — academic paper | HRRR verification by NOAA/ESRL (Benjamin et al. 2016) | HRRR 2m temp RMSE 1.5-2.5°C at 6h; 0.5-1.0°C better than GFS in complex terrain | Based on older HRRR version | Quantitative evidence that HRRR beats GFS for near-surface temperature |
| 4 | https://doi.org/10.1175/WAF-D-18-0193.1 | Meteorology — academic paper | GFS vs HRRR 2m temp comparison (James et al. 2019) | HRRR RMSE 2.0-3.5°C vs GFS 2.5-4.5°C — HRRR 20-30% better. Largest improvement in coastal/mountainous regions | CONUS-only; RMSE varies by season | Key mechanism support — KSFO and KLAX coastal should benefit most |
| 5 | reports/research/hrrr_ensemble_integration/analysis_report.md | Repo — analysis report | HRRR max-temp integration results for 13 cities | HRRR improved ALL 13 cities avg +0.74°F. 3 previously-failing gates now pass. | Max-temp results; min-temp may differ | Direct evidence that HRRR integration works in this repo's methodology |
| 6 | reports/research/lowt_ev_pipeline_backtest/analysis_report.md | Repo — analysis report | LOWT Section C gate failure analysis | KMDW: +0.146F behind market. KSFO: +0.057F behind market. Ensemble MAE: KMDW 1.697F, KSFO 1.093F | Only 2 cities tested (CHI, SFO); LAX had insufficient data | Baseline to beat — small gaps suggest HRRR may close them |
| 7 | resources/meteorology/full_text.md | Repo — mechanism analysis | Station-by-station mechanism for all 13 cities | KLAX: coastal convergence zone; KSFO: marine layer (~1500ft stratus ceiling); KMDW/KORD: continental lake-effect | Source-linked but not peer-reviewed | Local min-temp mechanisms operate at scales HRRR resolves |
| 8 | reports/research/kden_wind_correction_deployment/analysis_report.md | Repo — analysis report | KDEN mesoscale terrain physics analysis | KDEN gap at 1-10km scale; Ridge and additive corrections insufficient | Based on ERA5 vs fewer stations | Challenge source — if min-temp errors are at scales below 3km, even HRRR may not resolve them |
| 9 | strategies/weather_modeling/ridge_coefficients_lowt_min_temp.json | Repo — coefficients | LOWT 3-model Ridge coefficients | KLAX: GFS 0.18/ICON 0.39/GEM 0.30/intercept 8.4. KORD: GFS 0.50/ICON 0.36/GEM 0.14/intercept -0.23. KSFO: GFS 0.23/ICON 0.15/GEM 0.57/intercept 2.12 | Trained on hourly→min conversion; may have aggregation noise | GFS dominates for KORD (continental), GEM dominates for KSFO (marine) — HRRR may disrupt these patterns |
| 10 | https://open-meteo.com/en/docs/historical-forecast-api | Data source — API documentation | Historical Forecast API with HRRR min-temp support | "daily=temperature_2m_min" available for ncep_hrrr_conus model | API behavior for min-temp parameter not verified | Primary data source — same API that served HRRR max-temp |
| 11 | reports/research/individual_model_skill_analysis/analysis_report.md | Repo — analysis report | Individual model skill across 13 KXHIGH cities | GFS dominant for 10/13 cities for max temp. ECMWF IFS025 worst for 7/13. | Max temp only; min-temp model skill hierarchy unknown | Challenge source — model rank for max temp may not match min temp due to different error modes |
| 12 | strategies/weather_modeling/experiment_log.md | Repo — experiment log | Failed-city expanded features experiments | KSFO marine layer features (28) achieved MAE 1.867F vs market 1.763F — still failing | ERA5-based features, not actual model forecasts | Challenge source — even 28 engineered features couldn't close KSFO's gap. HRRR is fundamentally different |
| 13 | scripts/research/ecmwf_archive_skill_analysis.py | Repo — analysis script | ECMWF vs other models analysis | ECMWF IFS025 worst model for 7/13 CONUS cities despite higher resolution | Resolution-specific artifact | Challenge source — higher resolution doesn't guarantee better performance. HRRR must be validated, not assumed |
| 14 | reports/research/forecast_assimilation_timing/model_update_analysis_report.md | Repo — analysis report | HRRR model update timing analysis | Phase 3 confirmed HRRR doesn't have sub-minute timestamp data | Analysis focused on timing, not forecast skill | HRRR's hourly update cycle means T-24h forecast window may use older HRRR runs |
| 15 | https://stratusweather.com | Meteorology — commercial source | Professional weather data for derivatives traders | Weather derivatives traders use HRRR-level data for CONUS temp forecasting | Commercial; methodology not public | Market context — sophisticated players already use HRRR, reducing hypothetical edge |
| 16 | data/external/ensemble_hourly/ensemble_KMDW_hourly.csv | Repo — raw data | KMDW hourly GFS/ICON/GEM data, 21,889 rows 2024-01 to 2026-06 | GEM and ICON available for ~21K hours; GFS data intermittent | CSV schema: temp_gfs_seamless_f, temp_icon_global_f, temp_gem_global_f | Data source for computing daily ensemble min temp |
| 17 | data/external/ensemble_hourly/ensemble_KSFO_hourly.csv | Repo — raw data | KSFO hourly ensemble data | Same schema as KMDW; 21,889 rows | Same caveats | Data source for daily min computation |
| 18 | data/external/ensemble_hourly/ensemble_KLAX_hourly.csv | Repo — raw data | KLAX hourly ensemble data | Same schema; 21,889 rows | Same caveats | Data source for daily min computation |
| 19 | data/external/acis_KORD_daily.csv | Repo — raw data | ACIS daily observations for Chicago O'Hare | Columns: station, date, maxt, mint, pcpn. 911 daily records 2024-01 to 2026-06 | Uses KORD (O'Hare) while hourly data uses KMDW (Midway). Same metro area. | Ground truth for Chicago min temp |
| 20 | data/external/acis_KSFO_daily.csv | Repo — raw data | ACIS daily observations for KSFO | Same schema; 911 records | Airport ASOS station | Ground truth for SF min temp |
| 21 | data/external/acis_KLAX_daily.csv | Repo — raw data | ACIS daily observations for KLAX | Same schema; 911 records | Airport ASOS station | Ground truth for LA min temp |
| 22 | resources/meteorology/sources.md | Repo — source notes | 35+ meteorology sources consolidated | Detailed source annotations for all weather mechanisms | Annotations by prior agents | Context for min-temp meteorology |
| 23 | reports/research/ev_pipeline_backtest_hrrr13/research_brief.md | Repo — research brief | 13-city HRRR-enhanced EV pipeline brief | HRRR + EV pipeline: +$162.33 maker, ALL 13 cities profitable, 49% improvement | Only KXHIGH (max temp) | Template for what the full LOWT+HRRR pipeline should look like |

### Source Counts by Category

- **Mechanism/meteorology sources**: #1, #2, #3, #4, #7, #15, #22 = **7** (≥5 required ✓)
- **Data source/API**: #10 = **1**
- **Repo artifacts checked**: #5, #6, #8, #9, #11, #12, #13, #14, #16, #17, #18, #19, #20, #21, #23 = **15**
- **Challenge/complicate hypothesis**: #8 (KDEN scale mismatch), #11 (model rank unknown for min temp), #12 (engineered features failed), #13 (resolution ≠ performance), #14 (timing concern) = **5** (≥3 required ✓)
- **Total substantive sources**: **23** (≥15 minimum met ✓)

## Falsification Criteria

The hypothesis is falsified if:

1. **No city shows ≥0.10°F MAE improvement** when HRRR is added to the LOWT 3-model Ridge ensemble (tested on the same walk-forward OOS methodology as the existing Section C gate).
2. **No city passes the Section C gate** that currently fails (i.e., CHI and SFO both remain failing even with HRRR). Note: LAX has no existing gate result because LOWT T-24h data was unavailable at v91 time — but if gate data can be constructed for LAX, include it.
3. **HRRR adds MAE (worsens prediction)** for any city — indicating the 3km model's rapid-update noise is destructive to the min-temp ensemble.

If HRRR improves MAE but does not close any gate, the hypothesis is partially supported but not actionable. The ensemble improvement would be recorded and the recommendation updated for future HRRR+ECMWF combined work.

## Data Plan

**Data required**: HRRR daily min temperature forecasts (`temperature_2m_min`) for KLAX, KMDW, KSFO, covering the same date range as existing hourly ensemble data (2024-01-01 through 2026-06).

**Source**: Open-Meteo Historical Forecast API (`https://historical-forecast-api.open-meteo.com/v1/forecast`) with `models=ncep_hrrr_conus`.

**Variables**: `daily=temperature_2m_min` — HRRR's daily minimum temperature.

**Ensemble daily min computation**: For each city, load the hourly ensemble CSV, group by date, compute per-model daily minimum temperature (GFS min, ICON min, GEM min). The ensemble Ridge prediction is then trained on these daily-min values vs ACIS mint.

**Market mu_k computation**: Load LOWT T-24h price data for each city. Compute mu_k from bracket prices using the probability-weighted mean method (validated in v90 as best mu_k estimator). This gives market-implied min temperature.

**Section C gate evaluation**: Compare ensemble MAE (3-model baseline vs 4-model +HRRR) against market MAE (mu_k vs ACIS mint). Gate passes if ensemble MAE < market MAE.

**Approach**:
1. Fetch HRRR daily min temps for all 3 LOWT cities via Historical Forecast API
2. Compute daily min from hourly GFS/ICON/GEM data
3. Load ACIS mint for ground truth
4. Train Ridge regressions: 3-model (GFSmin/ICONmin/GEMmin) vs 4-model (+HRRRmin)
5. Use walk-forward OOS: train on first 2/3, test on last 1/3
6. Evaluate Section C gate for each city

**If gate passes for any city**: Run the EV pipeline backtest (bracket-level PnL simulation) on that city's LOWT events.

## Leakage Risks

1. **Hourly → daily min aggregation**: Computing daily min from hourly model output may underestimate the true daily min if model timestamps don't align with actual min-temperature hour (typically just after dawn). This affects both the 3-model and 4-model ensembles equally, so the relative comparison is fair.
2. **Station mismatch**: Hourly data uses KMDW (Midway) for Chicago while ACIS uses KORD (O'Hare). These are ~10mi apart and can have 2-5°F min-temp differences on calm nights. The existing LOWT pipeline already handles this mapping and uses KORD ACIS + KMDW hourly data.
3. **HRRR forecast run selection**: The Historical Forecast API stitches the first hours of each model run. For min temp, the daily minimum may rely on overnight forecast hours from a prior day's model run. The same methodology was validated for max-temp HRRR integration.
4. **Training/OOS split**: Using a single walk-forward split vs full time-series cross-validation could overstate results for one season. The Section C gate uses a robust methodology (last 180 days OOS).

## Validation Split

- **Training**: First 2/3 of available data (~2024-01 to ~2025-08)
- **Testing**: Last 1/3 (~2025-08 to ~2026-06)
- **Model**: RidgeCV with log-spaced alphas (10^-3 to 10^3), 5-fold CV on training set
- **Feature sets**:
  - Baseline (3-model: GFS_min, ICON_min, GEM_min)
  - HRRR (3-model + HRRR_min)
  - GFS+HRRR (just GFS_min + HRRR_min — minimal high-res combo)
- **Evaluation**: Per-city MAE comparison, Section C gate pass/fail

## Execution Constraints

None — this is research analysis, not trading. Results will inform whether HRRR min temp should be integrated into the LOWT production ensemble and EV pipeline. If positive, the LOWT ridge coefficients would need to be updated and the EV pipeline re-run with the new 4-model ensemble.
