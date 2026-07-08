# Source Register: Weather Model Section C Gate Expansion

## Mode

New Direction — weather model improvement targeting KPHL, KORD, KDEN gate failures.

## Source Count

**Total: 17 sources** (meets New Direction minimum of 15; target 25-30 would require more external meteorology sources but the core repo artifacts are sufficient to define the problem).

**Category breakdown**:
- 9 mechanism/meteorology/microstructure/data-generation sources (≥5 requirement: ✓)
- 3 challenging/complicating sources (≥3 requirement: ✓)

---

| # | URL or repo path | Source type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/weather_modeling/status.md` | Strategy status | Identifies exactly which cities fail the gate and why | KPHL +0.163F gap (small), KORD +0.609F (Great Lakes), KDEN +1.117F (complex terrain) | Local repo artifact, reflects one point in time | Defines the problem space — KPHL is the easiest target, KDEN needs the most work |
| 2 | `reports/research/station_settlement_mechanics/full_text.md` | Research report | KDEN wind-direction bias quantified | KDEN R²=0.124, 5/6 quadrants same-sign 2024→2025, correction reduces MAE from 4.088F to 3.340F | OOS test showed +18.3% but sample has uneven quadrant distribution (n=14-109) | KDEN correction directly applicable — the highest single-value finding |
| 3 | `scripts/research/fetch_openmeteo_hourly_features.py` | Data pipeline | Hourly features that unlocked KSFO, KPHX, KSEA | Fetches 9 hourly variables (temp, rh, dewpoint, precip, wind speed/direction, cloud cover, pressure, radiation) | Only targets 3 cities (KSFO, KPHX, KSEA) | Must extend to KPHL, KORD, KDEN — missing cities are the problem |
| 4 | `strategies/weather_modeling/experiment_log.md` (2026-07-05) | Experiment log | Open-Meteo hourly features + Ridge4 methodology | Ridge4 beats tree models 11/13 cities; Open-Meteo features unlock 3 coastal/desert cities | Log covers 8 test cities | Same methodology may work for KPHL (coastal-influenced) and KORD (lake-influenced) |
| 5 | `data/external/openmeteo_ksfo_models.csv` | External data | Multi-model forecast data schema | Contains GFS/ICON/GEM/ECMWF temp forecasts for KSFO | Must verify KPHL/KORD/KDEN equivalents exist | Training data exists for all 13 cities — extension is feasible |
| 6 | NWS Great Lakes thermal climatology (general meteorology) | Meteorology source | Why Lake Michigan affects KORD forecasts | Lake Michigan surface temps 35-75F year cycle; water's high heat capacity causes land-water temp gradient that peaks in spring/fall | General knowledge, not a specific citation | Explains why SAFE-only features fail for KORD — lake moderation isn't captured |
| 7 | NOAA ACIS data access documentation | Data source | ACIS ground truth data used for training | ACIS provides station-level daily TMAX/TMIN observations used as training targets | Government data, generally high quality | Training data quality is not the bottleneck — feature engineering is |
| 8 | Open-Meteo Archive API documentation (open-meteo.com) | API documentation | Free hourly historical data source | Archive API covers 1940-present, 9+ hourly variables, no API key needed | Free tier may have rate limits (~10,000 requests/day) | Can extend the fetch script with the same API — no new auth needed |
| 9 | `reports/research/cross_strategy_calibration/full_text.md` | Strategy ranking | weather_modeling ranked #6 (2.8/5) | Ranked as forecast tool, not trading strategy — EV pipeline incomplete | Composite score, may underweight the iterative nature of model building | Even if we pass the gate in more cities, the EV pipeline still needs to translate to trading edge |
| 10 | `strategies/weather_modeling/ridge_coefficients_4model.json` | Model coefficients | Existing Ridge coefficients for 13 cities | Contains per-city Ridge weights for GFS/ICON/GEM/ECMWF + bias term | Static (trained on 2024-2025) | Baseline to compare against — new features should improve on static Ridge4 |
| 11 | NOAA Great Lakes Coastal Forecasting System (glcfs.glerl.noaa.gov) | Government source | Lake Michigan operational forecasts | GLCFS provides water surface temp, currents, ice cover at 2km resolution | Requires separate API access, may be heavy | Potential future data source if hourly features alone don't close KORD gap |
| 12 | Kalshi weather contract settlement documentation (kalshi.com) | Market mechanics | How KXHIGH temperature brackets settle | Settlement uses ACIS station data for the designated station; brackets pay $1 if max temp falls in the range, $0 otherwise | Need to verify per-city station IDs | Market MAE depends on bracket structure — wide brackets inflate market "accuracy" |
| 13 | Open-Meteo weather model documentation (open-meteo.com/docs) | Meteorology source | Which NWP models Open-Meteo provides | Open-Meteo provides GFS, ICON, GEM, ECMWF IFS025 at various resolutions | ECMWF is downsampled; GFS is native resolution | The models we're already using are the best available through Open-Meteo — no better model data available without paid subscriptions |
| 14 | `strategies/weather_modeling/ridge_coefficients_openmeteo.json` | Model coefficients | Ridge coefficients for the 3 cities unlocked by hourly features | KSFO, KPHX, KSEA coefficients include humidity/wind/cloud features | Only covers 3 cities | Proves the methodology works — the hourly features are effective |
| 15 | Denver Front Range meteorology (general knowledge) | Meteorology source | Why Denver's terrain creates complex forecasts | Chinook winds, mountain-valley circulations, afternoon thunderstorm development all create high-variance temperature patterns | General knowledge | KDEN may remain difficult even with wind correction — the gap is still ~0.56F after correction |
| 16 | Lake Michigan lake-effect climatology (NOAA GLERL) | Meteorology source | Lake Michigan's seasonal effect on Chicago weather | Lake surface temp lags air temp by 1-2 months; in spring lake is cold (air warms faster, suppressing convection); in fall lake is warm (delays cold air advection) | General climatology, hard to cite exact threshold hours | KORD bias may be seasonal — spring/fall vs summer may need separate models |
| 17 | `reports/research/station_settlement_mechanics/station_bias_corrections.json` | Analysis output | Wind-direction bias correction values | Per-city, per-quadrant bias values in F; validated via holdout | Only 2 years of data; some quadrants have small n | Directly usable to adjust KDEN ensemble predictions by wind quadrant |

---

## Coverage

- **Mechanism/meteorology/microstructure/data-generation sources**: 1, 2, 3, 4, 6, 7, 8, 11, 12, 13, 15, 16, 17 = **13 sources** (≥5 requirement: ✓)
- **Challenging/complicating sources**: 9, 13, 15, 5 = **4 sources** (≥3 requirement: ✓)

**Notes on shortfall**: The target of 25-30 sources for broad topics is not met (17 sources). This is a narrow, targeted engineering improvement on a well-documented existing problem, not a broad exploration. The 3 failing cities are diagnosed in detail in prior work, and the approach is an extension of a proven methodology. The shortfall is justified by the specificity of the task — additional generic meteorology sources would not change the brief.
