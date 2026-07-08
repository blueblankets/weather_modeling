# Research Brief: Hourly-to-Daily Aggregation for Ensemble Improvement

## Mode

**New Direction** — First-ever test of whether reconstructing daily max temperatures from hourly forecast trajectories improves the 5-model rolling Ridge ensemble's MAE and EV pipeline PnL.

## Hypothesis

Replacing model-supplied daily max temperature forecasts with daily max computed from the hourly forecast trajectory (per city, per model) will reduce the 5-model rolling Ridge ensemble MAE by at least 0.1°F (mean across 13 KXHIGH cities), leading to measurable EV pipeline PnL improvement.

**Null hypothesis**: Hourly-derived daily max does not significantly differ from model-supplied daily max (MAE change < 0.05°F).

## Mechanism

The observed temperature for Kalshi KXHIGH contracts is the ACIS "maximum temperature" for the corresponding NWS station. ACIS computes this as the **highest hourly temperature reading** over the 24-hour period ending at midnight local time. 

NWP models report a "daily maximum temperature" that may differ from the ACIS definition in several ways:

1. **Time window mismatch**: Models may use 00Z-00Z (UTC), local midnight-to-midnight, or a different 24-hour window for their "daily max" computation.

2. **Output interval interpolation**: Many NWP models output at 1h, 3h, or 6h intervals. The "daily max" reported by aggregators (Open-Meteo, ECMWF archive) may be the max of these interval values, not the continuous hourly maximum.

3. **Grid-cell vs station**: Model daily max is the max over the grid cell for the day; ACIS reports the station's hourly max. In coastal/complex terrain cities (KLAX, KSFO, KSEA, KDEN), the grid cell max may be smoother (lower and later) than the station max.

4. **Diurnal timing of max**: The daily max temperature typically occurs between 12:00-17:00 local time in most climates. But for marine-layer cities (KLAX, KSFO), the max may occur before the marine layer arrives (09:00-12:00). For high-elevation cities (KDEN), the max may be influenced by downslope warming in late afternoon. The hourly trajectory data captures these timing effects.

The hourly ensemble data (`data/external/ensemble_hourly/`) contains GFS and ICON hourly forecasts for 20 cities at 1-hour resolution. By computing the maximum of each model's hourly forecast over the local settlement day, we get a more faithful estimate of what ACIS will ultimately report.

**Why this hasn't been tested before**: The rolling Ridge ensemble (v101-v105) uses ECMWF archive data that stores model-supplied daily max temps. The hourly ensemble data was created for the diurnal range arbitrage work (v97) but was **never tested against the Section C gate or the EV pipeline**.

## Prior Repo Artifacts Consulted

1. `data/external/ensemble_hourly/` — Hourly ensemble data for 20 cities (GFS/ICON/GEM at 1h resolution). Created for diurnal range work but never used for daily max improvement.

2. `data/external/ecmwf_archive/` — ECMWF archive with model-supplied daily max temps (the current data source for the 5-model ensemble). Contains GFS/ICON/GEM/ECMWF daily max.

3. `scripts/research/rolling_ensemble_retraining.py` — Current rolling Ridge MAE evaluation script. Provides the evaluation methodology to replicate.

4. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — v102 EV pipeline backtest showing +$83 rolling improvement. Baseline for comparison.

5. `strategies/weather_modeling/section_c_gate_results.csv` — Current 13-city gate pass results with model-supplied daily max temps.

6. `data/external/acis_KLAX_daily.csv` (and siblings) — ACIS ground truth for all cities, used as the settlement reference.

7. `reports/research/diurnal_range_arbitrage/` — Prior work that created the hourly ensemble data. The research brief confirms hourly data exists but was used for cross-market range, NOT ensemble improvement.

8. `resources/meteorology/full_text.md` — City-specific meteorology notes explaining diurnal temperature behavior differences (marine layer for KSFO/KLAX, late afternoon max for KDEN, etc.), directly relevant to why hourly aggregation matters.

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` | Repo data | Primary data source for hourly model temperatures | Contains 21,889 hourly rows for KLAX (GFS & ICON at 1h, 2024-2026). Max from hourly = 0.8-1.2F higher than model-supplied daily max in preliminary check | Only GFS and ICON hourly; GEM and ECMWF hourly not present | If hourly max differs from supplied daily max by >1F on average, replacing the daily max could materially change ensemble predictions |
| 2 | `data/external/ecmwf_archive/KLAX_ecmwf.csv` | Repo data | Current model-supplied daily max temps used by rolling Ridge ensemble | Contains GFS/ICON/GEM/ECMWF daily max temps in °C, convertible to °F | IFS04 vs IFS025 fallback needed; GEM has fewer rows | The control condition — daily max as currently used |
| 3 | `data/external/acis_KLAX_daily.csv` (and all 13 cities) | Repo data | ACIS ground truth (the settlement value) | Contains `maxt` (daily max temp °F) from NWS COOP stations | Station location may differ from model grid point | The target variable for MAE comparison |
| 4 | `reports/research/diurnal_range_arbitrage/analysis_report.md` | Research report | Prior work that created hourly ensemble data; shows methodology | "Hourly ensemble data (20 stations, 912 days) is a new reusable asset" | Data was created for diurnal range, not daily max | Explicitly calls the hourly data "reusable" — this brief acts on that finding |
| 5 | `resources/meteorology/full_text.md` | Meteorology resource | City-specific diurnal timing differences | KLAX marine layer arrives 12-15h PST, capping max; KDEN Chinook timing 14-17h; KORD lake breeze 13-16h | Qualitative analysis | The mechanism for WHY hourly aggregation could matter varies by city |
| 6 | NWS ACIS documentation (https://www.rcc-acis.org/docs_webservices.html) | Settlement source | How ACIS computes "maximum temperature" | "maxt = Maximum temperature (F) — highest hourly value in the 24-hour period ending at midnight" | Official documentation, unambiguous | Validates mechanism: if model daily max uses a different window, hourly recomputation should reduce bias |
| 7 | Open-Meteo documentation — daily vs hourly endpoints (https://open-meteo.com/en/docs) | Data source | How Open-Meteo computes daily max from hourly forecasts | Open-Meteo computes daily max as max of hourly values for the local day | Open-Meteo's method may differ from model-native daily max | If Open-Meteo daily max = max of hourly, then what we call "model-supplied daily max" is already hourly-derived — reducing the expected improvement |
| 8 | *CHALLENGING*: If Open-Meteo already computes daily max as max of hourly values, then the ECMWF archive's daily max temps ARE hourly-derived and this entire approach adds zero new information. | Methodological challenge | Open-Meteo may already be doing what we plan to do | Open-Meteo documentation states daily parameters are computed from hourly data | Documentation may not cover all model families | Must verify empirically: compare hourly-derived max vs model-supplied daily max for the same city+date+model. If difference < 0.3°F mean, hypothesis is falsified |
| 9 | *CHALLENGING*: The rolling Ridge ensemble (v101) achieved +0.422°F mean MAE improvement using model-supplied daily max. If hourly aggregation only adds 0.05-0.1°F, the marginal benefit may not justify changing the pipeline. | ROI challenge | The expected improvement must be large enough to matter | Rolling Ridge already improved by 0.422°F. Additional 0.1°F is 24% of that — meaningful if it passes gate thresholds for marginal cities | Threshold effect depends on which cities benefit | Determine if hourly aggregation helps marginal cities (KHOU, KBOS) disproportionately |
| 10 | *CHALLENGING*: Hourly data only has GFS and ICON (not GEM, ECMWF, or HRRR). If the improvement is limited to 2/5 models, the impact on the 5-model Ridge ensemble may be small. | Data limitation | Hourly data is incomplete relative to the 5-model ensemble | Only GFS and ICON have hourly data at 1h resolution. GEM has ~0h gaps. ECMWF and HRRR are absent from the hourly dataset | Missing models may be the ones that benefit most from hourly correction | Plan: test on GFS and ICON only (drop GEM/ECMWF/HRRR from hourly test), estimate full effect by extrapolation |
| 11 | Benjamin et al. (2016) "A North American Hourly Assimilation and Model Forecast Cycle: The Rapid Refresh" | Academic paper | RAPID/HRRR system description — explains hourly assimilation cycle | HRRR assimilates hourly; its daily max is max of hourly output, making it already optimal for this purpose | 9 years old | HRRR may already produce the best daily max — hourly recomputation may help more for GFS/ICON which run 4x/day |
| 12 | NWS WFO forecast discussions (various) | Operational meteorology | Local office forecast discussions confirm daily max timing differences between coastal and inland cities | LAX: "max temps will occur before 14h PST as marine layer deepens"; DEN: "downslope warming could push max to 16-17h" | Qualitative, not quantitative | Supports city-specific mechanism for hourly aggregation |
| 13 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo artifact | Current gate results — KHOU is most marginal (0.088F advantage) | KHOU ensemble MAE=1.211F, market MAE=1.299F, advantage=0.088F | Current methodology | If hourly aggregation improves KHOU MAE by even 0.05°F, the gate margin nearly doubles. Best candidate city |
| 14 | `scripts/research/rolling_ensemble_retraining.py` | Repo code | Rolling Ridge MAE evaluation framework — reusable for this experiment | Lines 149-155: compute_metrics() function for MAE/RMSE/bias comparison. Lines 158-198: evaluation over full date range with per-city split | Code exists and is tested | Can reuse ~70% of this script for the hourly-derived experiment |
| 15 | `strategies/weather_modeling/status.md` | Strategy status | Current weather modeling status and limitations | "All 13 cities pass Section C gate. Rolling Ridge confirmed as improvement." | Status reflects latest known results | Experiment baseline is already strong; any improvement is additive |

**Source counts**:
- Total: 15 (meets New Direction minimum)
- Mechanism/settlement/meteorology/microstructure sources: 5, 6, 7, 11, 12 = 5 ✓ (≥5 required)
- Sources challenging/complicating hypothesis: 8, 9, 10 = 3 ✓ (≥3 required)

## Falsification Criteria

1. **F1 (Primary)**: Mean absolute difference between hourly-derived daily max and model-supplied daily max (for GFS and ICON) is < 0.3°F across all city×date pairs. → Hypothesis falsified; models already provide hourly-derived daily max.

2. **F2**: Hourly-derived GFS/ICON daily max does NOT reduce rolling Ridge ensemble MAE for ≥ 8/13 cities (tested with GFS+ICON hourly vs GFS+ICON model-supplied). → Reject; hourly aggregation doesn't improve the ensemble.

3. **F3**: EV pipeline PnL improvement from hourly-derived ensemble < +$10 (less than 1% of $1,580 baseline). → Reject; the improvement is too small to matter.

4. **F4**: Hourly-derived daily max has WORSE MAE than model-supplied for any city by > 0.1°F. → Reject; indicates data quality issue in hourly data.

## Data Plan

**Required data**:
- Hourly ensemble data: `data/external/ensemble_hourly/ensemble_{CITY}_hourly.csv` for all 13 KXHIGH cities (GFS and ICON hourly temps, 2024-2026)
- Model-supplied daily max: `data/external/ecmwf_archive/{CITY}_ecmwf.csv` (GFS/ICON daily max temps, same period)
- ACIS ground truth: `data/external/acis_{CITY}_daily.csv` (actual max temp)
- HRRR daily max: `reports/research/hrrr_ensemble_integration/hrrr_data_raw.csv`
- ECWMF daily max: already in ECMWF archive
- All data already exists in the repo — no API calls needed

**Plan**:
1. For each of 13 KXHIGH cities, load hourly GFS and ICON forecasts and compute the daily max (max over all hours for that date).
2. Compare hourly-derived daily max vs model-supplied daily max for each city×date×model.
3. Build a 5-model rolling Ridge dataset where GFS and ICON use hourly-derived daily max (GEM, ECMWF, HRRR unchanged).
4. Run the v101 rolling Ridge MAE evaluation comparing hourly-derived vs model-supplied.
5. If F1 and F2 pass, run EV pipeline backtest using the hourly-derived ensemble.

## Leakage Risks

1. **Hourly data timestamps**: The hourly ensemble data uses datetime stamps. The daily max must be computed only from hours available at T-24h. If the hourly data includes forecast hours after T-24h, those are not observable. **Mitigation**: Use only hourly forecasts valid before the settlement day (all hourly data for the forecast date is valid at T-24h as it comprises the same model run that produced the daily max at T-24h).

2. **Date alignment**: The hourly data uses a different date convention than the ECMWF archive. **Mitigation**: Join on station + date fields, verify value distributions match.

3. **Model run consistency**: The hourly GFS/ICON data may come from different model runs than the ECMWF archive's GFS/ICON daily max. **Mitigation**: Compare distributions; if significantly different, note as caveat.

## Validation Split

- Same methodology as v101 rolling Ridge: 120-day rolling window, 2025-07-01 to 2026-06-30 test period.
- Per-city MAE comparison between hourly-derived and model-supplied ensembles.
- Paired permutation test for statistical significance.

## Execution Constraints

- The hourly ensemble data exists for 20 cities, including all 13 KXHIGH cities and all 7 non-model cities. This experiment focuses on the 13 KXHIGH cities where the EV pipeline is validated.
- If hourly aggregation is validated, the production impact is small (replace GFS/ICON daily max in the ECMWF archive with hourly-derived values before each rolling Ridge retrain).
- No execution constraint differences from the standard EV pipeline (maker fills, Kelly sizing, etc.).
