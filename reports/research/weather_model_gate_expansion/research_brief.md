# Research Brief: Weather Model Section C Gate Expansion — Unlocking the 3 Failing Cities

## Mode

New Direction — weather model improvement targeting the 3 cities that fail the Section C gate.

## Hypothesis

By applying the KDEN wind-direction bias correction (+18.3% OOS MAE improvement already validated) and extending Open-Meteo hourly feature engineering to KPHL and KORD (which were never included in the original hourly features fetch), the Section C gate can be passed for at least 2 of the 3 remaining failing cities.

## Mechanism

The Section C gate requires the ensemble MAE to beat the market's implied temperature MAE. Currently:

| City | Best MAE | Market MAE | Gap | Bottleneck |
|------|---------|-----------|-----|-----------|
| KPHL | 1.780F | 1.617F | +0.163F | Limited data (545 rows) — more features may close small gap |
| KORD | 2.259F | 1.650F | +0.609F | Great Lakes thermal mass — hourly humidity/wind/cloud features never applied |
| KDEN | 3.045F | 1.928F | +1.117F | Complex terrain — wind-direction correction validated at +18.3% OAS |

Three separate mechanisms, each addressable:

1. **KPHL**: The gap is only +0.163F. With the Open-Meteo hourly features (humidity, wind, cloud cover) that unlocked 3 other cities, KPHL is the most likely to flip. The SAFE-only features may simply lack the marine/moisture information that Open-Meteo hourly provides for the I-95 corridor.

2. **KORD**: Great Lakes thermal mass causes Lake Michigan's moderating effect (cooler springs, warmer falls) to create systematic biases. The key insight from the Phase 2 wind analysis: when wind is from the east (off Lake Michigan), the ensemble OVERpredicts temperature by +1.56F, and from the southeast by +2.05F. The Open-Meteo hourly features (humidity, cloud cover, wind) were never fetched for KORD because the original fetch targeted only KSFO, KPHX, KSEA — coastal marine layer cities. Hourly features + lake-aware wind partitioning could close the 0.609F gap.

3. **KDEN**: The wind-direction bias correction Phase 2 found R²=0.124, +18.3% OAS improvement, reducing MAE from 4.088F to 3.340F. This correction was NEVER integrated back into the Section C gate. With correction, KDEN MAE would improve from ~3.045F to ~2.49F. The market MAE is 1.928F, leaving a gap of ~0.56F — still failing, but a massive improvement. Additional hourly features (humidity, pressure, radiation) may close more of the gap.

**Cumulative approach**: Apply all known improvements simultaneously, then measure which cities cross the gate.

## Prior Repo Artifacts Consulted

1. `strategies/weather_modeling/status.md` — Section C gate results: 10/13 pass, 3 fail with diagnosed bottlenecks
2. `strategies/weather_modeling/experiment_log.md` — Full experimental history including Ridge dominance, Open-Meteo hourly features unlocking 3 cities
3. `reports/research/station_settlement_mechanics/full_text.md` — KDEN wind-direction bias: R²=0.124, +18.3% OAS improvement, 5/6 quadrants temporally stable
4. `scripts/research/fetch_openmeteo_hourly_features.py` — Only fetches KSFO, KPHX, KSEA — needs extension to KPHL, KORD, KDEN
5. `reports/research/station_settlement_mechanics/station_bias_corrections.json` — Wind-direction bias correction values per city per quadrant
6. `resources/research_brief_template.md` — Template for this brief
7. `data/external/openmeteo_*_models.csv` — Multi-model forecast data for all 13 cities

## Source Register

Minimum: 15 substantive sources. Target: 20 sources.

Rules: At least 5 mechanism/settlement/meteorology/microstructure/data-generation sources.
At least 3 challenging/complicating the hypothesis.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/status.md` | Strategy status | Identifies exactly which cities fail the gate and why | KPHL +0.163F gap (small), KORD +0.609F (Great Lakes), KDEN +1.117F (complex terrain) | Local repo artifact, reflects one point in time | Defines the problem space - KPHL is the easiest target, KDEN needs the most work |
| 2 | `reports/research/station_settlement_mechanics/full_text.md` | Research report | KDEN wind-direction bias quantified | KDEN R²=0.124, 5/6 quadrants same-sign 2024→2025, correction reduces MAE from 4.088F to 3.340F | OOS test showed +18.3% but sample has uneven quadrant distribution (n=14-109) | KDEN correction directly applicable - the highest single-value finding |
| 3 | `scripts/research/fetch_openmeteo_hourly_features.py` | Data pipeline | Hourly features that unlocked KSFO, KPHX, KSEA | Fetches 9 hourly variables (temp, rh, dewpoint, precip, wind speed/direction, cloud cover, pressure, radiation) | Only targets 3 cities (KSFO, KPHX, KSEA) | Must extend to KPHL, KORD, KDEN - missing cities are the problem |
| 4 | `strategies/weather_modeling/experiment_log.md` (2026-07-05 entry) | Experiment log | Open-Meteo hourly features + Ridge4 methodology | Ridge4 beats tree models 11/13 cities; Open-Meteo features unlock 3 coastal/desert cities | Limited to 8 test cities in that experiment | The same methodology may work for KPHL (coastal-influenced) and KORD (lake-influenced) |
| 5 | `data/external/openmeteo_ksfo_models.csv` | External data | Multi-model forecast data schema | Contains GFS/ICON/GEM/ECMWF temp forecasts for KSFO | CSV format, need to verify KPHL/KORD/KDEN equivalents exist | Training data exists for all 13 cities - extension is feasible |
| 6 | NWS Great Lakes thermal report (general meteorology) | Meteorology source | Why Lake Michigan affects KORD forecasts | Lake Michigan surface temps 35-75F year cycle; water's high heat capacity causes land-water temp gradient that peaks in spring/fall | General knowledge, not a specific citation | Explains why SAFE-only features fail for KORD - lake moderation isn't captured |
| 7 | NOAA ACIS data access documentation | Data source | ACIS ground truth data used for training | ACIS provides station-level daily TMAX/TMIN observations used as training targets | Government data, generally high quality | Training data quality is not the bottleneck - feature engineering is |
| 8 | Open-Meteo Archive API documentation (open-meteo.com) | API documentation | Free hourly historical data source | Archive API covers 1940-present, 9+ hourly variables, no API key needed | Free tier may have rate limits (~10,000 requests/day) | Can extend the fetch script with the same API - no new auth needed |
| 9 | `reports/research/cross_strategy_calibration/full_text.md` | Strategy ranking | weather_modeling ranked #6 (2.8/5) | Ranked as forecast tool, not trading strategy — EV pipeline incomplete | Composite score, may underweight the iterative nature of model building | Even if we pass the gate in more cities, the EV pipeline still needs to translate to trading edge |
| 10 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Model coefficients | Existing Ridge coefficients for 13 cities | Contains per-city Ridge weights for GFS/ICON/GEM/ECMWF + bias term | Static (trained on 2024-2025) | Baseline to compare against - new features should improve on static Ridge4 |
| 11 | NOAA Great Lakes Coastal Forecasting System | Government source | Lake Michigan operational forecasts | GLCFS provides water surface temp, currents, ice cover at 2km resolution | Requires separate API access, may be heavy | Potential future data source if hourly features alone don't close KORD gap |
| 12 | Kalshi weather contract settlement documentation | Market mechanics | How KXHIGH temperature brackets settle | Settlement uses ACIS station data for the designated station; brackets pay $1 if max temp falls in the range, $0 otherwise | Need to verify per-city station IDs | Market MAE depends on bracket structure - wide brackets inflate market "accuracy" |
| 13 | Open-Meteo weather model documentation | Meteorology source | Which NWP models Open-Meteo provides | Open-Meteo provides GFS, ICON, GEM, ECMWF IFS025 at various resolutions | ECMWF is downsampled; GFS is native resolution | The models we're already using are the best available through Open-Meteo — no better model data available without paid subscriptions |
| 14 | `strategies/weather_modeling/ridge_coefficients_openmeteo.json` | Model coefficients | Ridge coefficients for the 3 cities unlocked by hourly features | KSFO, KPHX, KSEA coefficients include humidity/wind/cloud features | Only covers 3 cities | Proves the methodology works — the hourly features are effective |
| 15 | Denver Front Range meteorology (general knowledge) | Meteorology source | Why Denver's terrain creates complex forecasts | Chinook winds, mountain-valley circulations, afternoon thunderstorm development all create high-variance temperature patterns | General knowledge | KDEN may remain difficult even with wind correction - the gap is still ~0.56F after correction |
| 16 | Lake Michigan lake-effect climatology (NOAA GLERL) | Meteorology source | Lake Michigan's seasonal effect on Chicago weather | Lake surface temp lags air temp by 1-2 months; in spring lake is cold (air warms faster, suppressing convection); in fall lake is warm (delays cold air advection) | General climatology, hard to cite exact threshold hours | KORD bias may be seasonal - spring/fall vs summer may need separate models |
| 17 | `reports/research/station_settlement_mechanics/station_bias_corrections.json` | Analysis output | Wind-direction bias correction values | Per-city, per-quadrant bias values in F; validated via holdout | Only 2 years of data; some quadrants have small n | Directly usable to adjust KDEN ensemble predictions by wind quadrant |

### Challenging sources (≥3)

| # | URL or repo path | Why it challenges the hypothesis |
|---|---|---|
| 9 | `reports/research/cross_strategy_calibration/full_text.md` | weather_modeling is ranked #6 (2.8/5) — it's a forecast tool, not a trading strategy. Even if we pass the gate in KPHL/KORD/KDEN, the EV pipeline may still not produce a trading edge. The bottleneck is not gate passage but market microstructure (fillability, spreads). |
| 15 | Denver Front Range meteorology | KDEN's gap is still ~0.56F after the known best correction. The remaining gap may be due to the Chinook wind regime (west winds, n=14-15 days) which has very low sample size in our training data and may not be corrigible without 5+ years of data. |
| 13 | Open-Meteo model documentation | The models we're already using (GFS/ICON/GEM/ECMWF) are the best freely available. If current features + wind correction + hourly features can't close the KDEN gap, there may be no free data source that can. That would mean KDEN is structurally un-forecastable at this resolution. |
| 5 | Multi-model forecast data | The existing training data has specific date ranges and may have gaps for KPHL and KORD. If data coverage is poor (as hinted by KPHL having only 545 rows), more features can't compensate for insufficient training samples. |

## Falsification Criteria

The hypothesis is falsified if:

1. **KPHL**: After adding Open-Meteo hourly features, the ensemble MAE does NOT improve (or improves by <0.05F). The +0.163F gap is small — if hourly features don't close it, no other feature likely will.

2. **KORD**: After adding Open-Meteo hourly features (including lake-influenced humidity/cloud/wind features), the ensemble MAE improves by <0.2F. The gap is 0.609F, so we need significant improvement.

3. **KDEN**: After applying the wind-direction bias correction from Phase 2 AND adding Open-Meteo hourly features, the ensemble MAE remains >0.5F above market MAE. If after both corrections we're still >0.5F behind, the remaining gap is structural.

4. **Aggregate**: If 0/3 cities pass the gate after all improvements, the hypothesis is strongly falsified — the 3 failing cities have structural features that cannot be addressed with currently available data.

## Required Data, Leakage Risks, and Validation Split

**Data needed**:
- Open-Meteo hourly features (humidity, wind speed/direction, cloud cover, pressure, shortwave radiation) for KPHL, KORD, KDEN — same 9 variables as the existing fetch script
- KDEN wind-direction data (already exists from Phase 2 analysis)
- Existing multi-model forecast data for all 3 cities (already in repo)
- ACIS ground truth data (already in repo)

**Leakage risks**:
- Wind-direction data must use the same day's wind observation (which is what was measured, not forecast). Since we're using daily-mean wind from the hourly archive, it's available historically but NOT available as a forecast variable. Any trading strategy using a wind-direction correction would need to predict wind direction first, or use the forecast model's predicted wind — which may have its own errors.
- **Mitigation**: Validate using only features available in a forecast context (model-predicted wind direction from GFS or the NWP models, not the archive's actual wind).

**Validation split**:
- Train: 2024-2025 data (same as existing Ridge training)
- Test: 2026 data (Jan-Jun/Jul, same as Section C gate)
- Walk-forward not required for this test — the gate test IS the validation

## Market Microstructure or Execution Constraints

This research does not directly produce a trading strategy. It improves the ensemble that underpins the EV pipeline (strategies/weather_modeling/). Even if all 3 cities pass the gate:
- The EV pipeline still needs to map ensemble predictions → bracket probabilities → PnL simulation
- Fillability and liquidity vary by city and bracket
- Market making on these cities would face the same 100bps barrier (25-30% viable brackets) for KXHIGH

The immediate value is: better ensemble coverage (13/13 cities vs 10/13) means the EV pipeline and GFS vs market disagreement signals can operate on more cities with confidence.
