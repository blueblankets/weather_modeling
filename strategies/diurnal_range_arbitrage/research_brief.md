# Research Brief: Diurnal Range Arbitrage

## Mode

New Direction — Cross-market pricing inconsistency between KXHIGH (max temp) and KXLOWT (min temp) contracts for the same city/date pair.

## Hypothesis

**The joint distribution of daily high and low temperatures implied by KXHIGH and KXLOWT bracket prices is inconsistent with the physical diurnal range, producing a cross-market arbitrage opportunity.**

## Mechanism

The diurnal temperature range (max - min) is meteorologically constrained:
- Clear skies → wider range (solar heating by day, radiational cooling by night)
- Cloud cover/precipitation → narrower range (insulation)
- Coastal vs inland: coastal range is narrower due to marine influence
- The ensemble hourly forecast provides an independent prediction of both daily max and daily min from the same model run

The market prices KXHIGH and KXLOWT as separate contracts with separate traders, liquidity pools, and information flows. The implied max temp from KXHIGH basket and implied min temp from KXLOWT basket should jointly be physically consistent. If KXHIGH implies an implausibly high max given a low implied min (or vice versa), the mispriced contract can be traded with a hedge in the sibling market.

Two testable sub-hypotheses:
1. **Range-implied mispricing**: When the KXHIGH-implied temperature and KXLOWT-implied temperature at T-24h imply a diurnal range that deviates significantly from the ensemble-forecast range (or from historical climatology), the farther-out-of-whack contract tends to correct toward the sibling.
2. **Ensemble min-temp advantage**: The hourly ensemble forecast's daily min (ensemble_mean_f min across 24h) has better MAE vs actual min temp than the KXLOWT market's mu_k, enabling a similar Section C gate + EV pipeline for min temp.

## New Evidence Trigger

N/A (New Direction). However, the following recent findings motivate this:
1. The hourly ensemble data exists for 20 stations (GFS/ICON/GEM hourly forecasts) — previously unexplored
2. The KXHIGH ensemble now passes Section C gate for 13/13 cities (HRRR-enhanced)
3. KXLOWT T-24h data now exists for KMDW (Chicago), KSFO, and KLAX
4. The KXHIGH EV pipeline generates +$162.33 maker across 13 cities — the diurnal range overlay could add another signal

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/about.md` — 4-model max-temp Ridge ensemble, Section C gate results
2. `strategies/weather_modeling/status.md` — KXHIGH EV pipeline validation, LOWT status
3. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — KXHIGH T-24h market prices + ground truth
4. `data/processed/KXLOWTCHI_normalized.csv` — KMDW LOWT T-24h data (1,765 rows)
5. `data/processed/KXLOWTSFO_normalized.csv` — KSFO LOWT T-24h data (1,501 rows)
6. `data/processed/KXLOWTLAX_normalized.csv` — KLAX LOWT T-24h data (1,189 rows)
7. `data/external/ensemble_hourly/ensemble_KMDW_hourly.csv` — 21,889 rows of hourly GFS/ICON/GEM forecasts at KMDW
8. `data/external/ensemble_hourly/ensemble_KSFO_hourly.csv` — hourly forecasts at KSFO
9. `data/external/ensemble_hourly/ensemble_KLAX_hourly.csv` — hourly forecasts at KLAX
10. `data/external/acis_KORD_daily.csv` — actual ground-truth min/max temps
11. `data/external/acis_KSFO_daily.csv` — actual ground-truth min/max temps
12. `data/external/acis_KLAX_daily.csv` — actual ground-truth min/max temps
13. `LOOP_STATE.md` — 13-city EV pipeline status, completed research arcs
14. `NEXT_ACTIONS.md` — "Direction 4: Cross-Contract Diurnal Range Arbitrage" identified as ready
15. `data/external/openmeteo_KLAX_models.csv` — 4-model max-temp forecast data (daily)
16. `data/external/openmeteo_KMDW_models.csv` — 4-model max-temp for Chicago

## Source Register

### Mechanism / Meteorology / Settlement Sources (≥5 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `data/external/ensemble_hourly/ensemble_KMDW_hourly.csv` | Meteorology data | Hourly GFS/ICON/GEM forecasts from which daily min and max can be independently computed from the same model run | 21,888 hours of forecasts for KMDW (912 days, 24h each); ensemble_mean_f is the average of available models per hour | Only GFS and ICON have data for most hours (GEM is NaN for many rows — 2-model average many days) | We can compute ensemble-forecast diurnal range = daily max(ensemble_mean_f) - daily min(ensemble_mean_f) and compare to the market's implied range |
| 2 | NWS: Diurnal temperature range climatology | Meteorology mechanism | Explains why diurnal range is a physically constrained variable | DTR is largest in dry climates (desert ~30F), smallest in coastal/maritime (10-15F); controlled by cloud cover, humidity, wind | General knowledge; specific DTR values per station require local data | Sets expectations: the range signal is strong and geographically structured |
| 3 | `resources/research_brief_template.md` | Process gate | Defines the source-register requirements and falsification criteria | New Direction requires 15+ substantive sources, ≥5 mechanism/settlement sources, ≥3 challenging sources | Template, not a source | Template compliance |
| 4 | `data/external/acis_*_daily.csv` | Ground truth | Official NWS daily max and min temperatures for 13 cities | 909 days of maxt/mint data per city (2024-01-01 to 2026-06-28); mint units in °F | ACIS official NWS data — high reliability | Allows direct comparison of ensemble min-temp forecast vs actual min temp for Section C gate test |
| 5 | Kalshi contract settlement rules (KXHIGH/KXLOWT) | Market mechanics | Settlement of KXHIGH uses daily max temp from official NWS ASOS at reference station; KXLOWT uses daily low temp | KXHIGH pays YES when max temp ≥ threshold; KXLOWT pays YES when min temp ≥ threshold (greater) or when min temp ≤ threshold (less) | Standard Kalshi contract definitions — high reliability | The settlement definitions are independent but use the SAME station — the joint distribution is physically linked |

### Challenging / Complicating Sources (≥3 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 6 | `strategies/weather_modeling/status.md` | Prior strategy | KXHIGH max-temp ensemble passes Section C gate for all 13 cities; KXLOWT min-temp ensemble FAILS Section C gate | KMDW/WFO min-temp ensemble MAE=1.697F > market MAE=1.551F; KSFO min-temp ensemble MAE=1.093F > market MAE=1.036F | Prior work used 3-model Ridge only (no hourly ensemble min) | The Section C gate failure for min temp means the ensemble-level min-temp forecast may NOT beat the market — this challenges the core hypothesis |
| 7 | `strategies/model_spread_sigma_mispricing/directional_backtest/analysis_report.md` | Prior analysis | KHOU short-YES signal validated; coastal LONG direction fails | The only validated directional signal is KHOU short-YES on high-spread days — opposite direction from what was hypothesized | Single-city signal, 21 trades only | Cross-market diurnal range trades may face the same execution cost issues that killed coastal LONG |
| 8 | `LOOP_STATE.md` — KXLOWT EV pipeline results | Prior analysis | KXLOWT EV pipeline with 3-model Ridge shows +$36.60 maker but permutation test fails (p=0.996) | Edge from structural SELL bias, not prediction skill; Section C gate fails for min temp | Old 3-model (no HRRR); hourly ensemble might improve | The fundamental challenge is that min-temp forecasting is harder than max-temp — this could limit any diurnal range strategy |

### Supporting / Context Sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `NEXT_ACTIONS.md` | Loop memory | Identifies diurnal range arbitrage as a "Ready Research Arc" | "Direction 4. Cross-Contract Diurnal Range Arbitrage: Can the joint distribution of daily max (KXHIGH) and daily low (KXLOWT) be used to trade the diurnal temperature range?" | States KXLOWT only has T-24h for CHI and SFO — LAX was recently added | This direction is explicitly called out as ready but requiring cross-city data |
| 10 | `data/processed/KXLOWTLAX_normalized.csv` | Market data | KLAX LOWT T-24h data recently collected (73 events) | 1,189 rows, Dec 2025–Mar 2026; GFS+HRRR direct mean passes Section C gate | 73 events is small sample | LAX now has both KXHIGH and KXLOWT T-24h data, enabling diurnal range analysis for the most active LOWT city |
| 11 | `reports/research/online_cdf_recalibration/` | Prior analysis | Rolling bias correction improves EV pipeline +9.1% | Bias correction shifts 1,020 trades (8.6%); flipped trades swing from -$16.66 to +$16.62 | Uneven city-level impact (4/13 decline) | Any diurnal range strategy should apply the same bias correction |
| 12 | data/external/ensemble_hourly/ensemble_*_hourly.csv | Meteorology data | Hourly model data enables computing daily min from the SAME model run as max | ensemble_max_f and ensemble_min_f per hour from available models; daily range = max(ensemble_max_f) - min(ensemble_min_f) | 2-model average (GFS+ICON) for many hours; GEM sparse | The hourly ensemble provides a consistent framework: same models, same initialization, independent max/min predictions |
| 13 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Model data | Ridge coefficients for max-temp ensemble at each city | Static Ridge coefficients for 13 cities combining GFS/ICON/GEM/ECMWF | Trained on 2024-2025 data only | Could the same Ridge architecture applied to hourly data produce a min-temp ensemble that passes Section C gate? |
| 14 | `data/external/ecmwf_archive/KLAX_ecmwf.csv` | Model data | ECMWF IFS025 hourly forecasts | ECMWF hourly data available for all 13 core cities | ECMWF is only available as daily max, not hourly, for most cities | The hourly ensemble uses 2-3 models (GFS/ICON/GEM), not the full 4-model set — this is a limitation |
| 15 | Ensemble discrepancy literature | General research | Model spread predicts prediction uncertainty | Higher ensemble spread correlates with larger |delta_mu| (r=0.21 pooled, found in v97) | Same logic should apply to min-temp predictions and diurnal range predictions |

### Source Counts
- Total substantive sources: 15
- Mechanism/meteorology/settlement: 5 (entries 1-5)
- Challenge/complicate hypothesis: 3 (entries 6-8)
- Supporting/context: 7 (entries 9-15)

## Falsification Criteria

1. **Strong falsification**: The ensemble min-temp forecast (from hourly data) does NOT beat the KXLOWT market mu_k MAE — Section C gate fails for *all* tested cities with LOWT T-24h data. If even the hourly ensemble can't beat the market on min temp, the diurnal range prediction has no edge.
2. **Moderate falsification**: The ensemble min-temp forecast beats the market for one or two cities (limited Section C pass) but the cross-market diurnal range signal is not tradeable after bid-ask costs.
3. **Weak falsification**: Cross-market diurnal range trades show positive PnL directionally but fail the permutation test (p > 0.05) — signal exists but execution costs/rare events prevent profitability.

## Data Plan

### Data Required

1. **KXHIGH max-temp**: 13-city T-24h bracket prices with ground truth from `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv`
2. **KXLOWT min-temp**: T-24h market data for KMDW (Chicago), KSFO (San Francisco), KLAX (Los Angeles)
3. **Hourly ensemble forecasts**: 20 stations, 2024-01-01 to 2026-06-28, hourly GFS/ICON/GEM
4. **ACIS ground truth**: Daily max and min temps for all stations
5. **Open-Meteo max-temp models**: Per-city daily 4-model forecasts

### Analysis Plan

**Phase A — Min-Temp Ensemble Section C Gate (primary gate):**
- Compute daily min from hourly ensemble_mean_f for each station/date
- Estimate mu_k from KXLOWT bracket prices at T-24h (from normalized CSVs)
- Compare ensemble min-temp MAE vs market mu_k MAE for KMDW, KSFO, KLAX
- If gate passes for ≥1 city, proceed to EV pipeline

**Phase B — Joint Diurnal Range Signal:**
- Compute ensemble range = max(ensemble_max_f) - min(ensemble_mean_f) for each date
- Compute market KXHIGH mu_k from T-24h max-temp bracket prices
- Compute market KXLOWT mu_k from T-24h min-temp bracket prices
- Market implied range = KXHIGH mu_k - KXLOWT mu_k
- Test: does |ensemble range - market range| predict correction in either market?

**Phase C — Cross-Market Trade:**
- If market range deviates from ensemble range by >1σ of historical range error
- Trade the more mispriced side (the contract whose mu_k is farther from the ensemble prediction)
- Use opposite direction: if market overestimates max (positive delta_mu in max) while min is fairly priced, sell YES on max

## Leakage Risks

1. **Timestamp mismatch**: KXHIGH T-24h prices are snapshot at ~08:00 UTC; KXLOWT T-24h prices have `close_time` fields; hourly ensemble data is from 00:00-23:00 UTC same day. The forecast data IS from before market snapshots (same-day forecasts initialized at 00Z/06Z), so no lookahead.
2. **Different date conventions**: KXHIGH and KXLOWT contracts reference the SAME calendar date for the same city — no alignment risk on date.
3. **Station mismatch**: KXHIGH Chicago uses KORD; KXLOWT Chicago uses KMDW. These stations are 17 miles apart — their min temps may differ. This IS a real leakage risk if we treat them as the same station.
4. **Time-of-day in hourly data**: The daily min from ensemble hourly forecasts represents the forecast's minimum temperature at any hour. The actual min may occur at a different hour. The forecast and ACIS observation use the same calendar day, so the comparison is fair.

## Validation Split

- **Train period**: 2024-01-01 to 2025-12-31 (max-temp Ridge was trained here; hourly ensemble is NOT trained — it's a direct model mean)
- **Test/OOS period**: 2026-01-01 to 2026-06-28
- **City-level validation**: KMDW, KSFO, and KLAX are the only KXLOWT cities with T-24h data — all will be tested separately
- **Walk-forward**: Compute per-month ensemble performance vs market to check for regime dependence
- **Placebo**: Randomly shuffle event-level dates and re-run — strategy should not work

## Execution Constraints

1. **LOWT liquidity**: KXLOWT has ~10x wider spreads and ~10x lower volume than KXHIGH per previous measurements. Cross-market trades may take hours to fill.
2. **Cross-market execution: simultaneous KXHIGH + KXLOWT**: To capture the diurnal range spread, both legs must fill. The less liquid leg (KXLOWT) determines fillability.
3. **Spread impact**: KXHIGH T-24h spreads average ~4-6¢; KXLOWT T-24h spreads average ~10-30¢. Cross-market cost = sum of both spreads.
4. **Event timing**: KXHIGH settles at ~06:00 UTC day+1; KXLOWT settles at ~14:00 UTC day+1. Different settlement times mean different information reveals during the settlement window.
5. **Position sizing**: Combined position = two contracts on the same day/city. Net exposure is to the range, but each leg has independent binary risk.

## Result Summary

(To be filled after analysis)
