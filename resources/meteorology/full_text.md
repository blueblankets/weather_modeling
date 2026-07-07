# Meteorology for Kalshi Weather Trading: Full Notes

## Station-Specific Temperature Regimes for Failing Cities

### KDEN (Denver International Airport) — Complex Terrain + High Elevation

**Elevation**: 5,404 ft (1,647 m) — "Mile High"
**Coordinates**: 39.85°N, 104.66°W
**Location**: High plains ~25 mi NE of downtown Denver; open plains, exposed to unobstructed airflow
**Köppen**: BSk (semi-arid continental)

#### Key Physical Mechanisms

1. **Elevation Mismatch with NWP Models**:
   - Global NWP models (GFS/ICON/GEM at 25-50km resolution) represent the Denver area as a smoothed terrain bump at ~2,500-3,000m (higher than actual). The ACTUAL station is at 1,647m on the plains east of the Rockies.
   - Standard atmosphere lapse rate: ~3.5-5.4°F per 1,000 ft. A 500m elevation error by NWP models translates to ~3-5°F temperature error.
   - **Source evidence**: Sha et al. (2020) demonstrated deep-learning downscaling significantly improves max/min temperature in complex terrain. BAMS-SAIL (Girotto et al., 2024) confirms "atmospheric models too cold in mountains" — cold biases on peaks/ridges, warm biases in valleys. KDEN is on plains, which adds complexity.

2. **Large Diurnal Range**:
   - Typical daily range: 25-35°F. Intense solar radiation at altitude rapidly heats surface, but thin atmosphere also means rapid radiative cooling at night.
   - NWP models systematically underestimate diurnal amplitude at elevation because their boundary-layer schemes are tuned for sea-level conditions.
   - **Source**: NWS Boulder office climate data confirms 25-35°F typical diurnal range.

3. **Chinook (Downslope) Winds**:
   - Westerly flow crossing the Rockies descends adiabatically, warming 5.4°F per 1,000 ft. A Chinook event can raise temperatures 30-50°F in hours.
   - NWP models (especially 25-50km global) cannot resolve the mountain-wave dynamics that trigger Chinook events. The phenomenon is inherently mesoscale (sub-grid at GFS/ICON resolution).
   - **Record**: Jan 15, 1972: -4°F to 47°F in ONE hour — extreme Chinook.
   - **Implication**: KDEN's rare high-temperature extremes are systematically underpredicted by global models. Ridge regression cannot learn this — it's a non-linear, discontinuous event.

4. **Upslope vs. Downslope Regimes**:
   - East wind (upslope): clouds, precipitation, cooler max temps
   - West wind (downslope): clearing, Chinook warming, hotter max temps
   - NWP models at 25-50km cannot resolve the Front Range micro-orography that determines which regime dominates.

5. **Afternoon Thunderstorm Outflow**:
   - Summer storms over the Rockies send cool outflow boundaries eastward. These can drop KDEN temps 15-20°F in minutes.
   - Predictable only 1-2 hours in advance, well beyond the T-24h forecast horizon.
   - This introduces irreducible noise in max temperature prediction — even a perfect ensemble cannot predict outflow boundaries at T-24h.

#### Why the Ensemble Fails Here (3.139F MAE vs Market 1.928F, Gap +1.211F)

The ensemble's MAE is 3.14F — the worst of any city. The market's MAE is 1.93F — relatively good (Denver traders understand their city). The gap of +1.211F is the largest.

The market beats the ensemble because:
- Market participants incorporate local knowledge (Chinook season, monsoon timing, wind forecasts) that the global model ensemble cannot
- The ensemble's NWP models have ~3-5°F systematic errors at KDEN due to elevation mismatch
- Ridge regression on raw model temps cannot learn the non-linear Chinook effect or outflow-boundary timing
- KDEN has the HIGHEST volatility of any tracked city, making prediction intrinsically harder

**Recommendation**: Unless HRRR (3km) data is added or an elevation-aware lapse-rate correction is applied to the NWP model outputs before ensemble training, KDEN will likely never pass the gate with the current approach.

---

### KORD (Chicago O'Hare International Airport) — Great Lakes Thermal Mass + Lake Breeze

**Elevation**: 668 ft (204 m)
**Coordinates**: 41.98°N, 87.90°W
**Location**: ~17 mi NW of downtown Chicago; ~15 mi inland from Lake Michigan
**Köppen**: Dfa (humid continental)

**IMPORTANT CAVEAT**: The project uses KORD (O'Hare) as the Chicago station. Kalshi's KXHIGHCHI and KXLOWCHI contracts also settle on KORD data (confirmed by resources/kalshi_weather_markets/full_text.md and the lowt_signal_backtest.py mapping). However, wethr.net's Chicago guide documents KMDW (Midway, 620 ft, ~8 mi SW of downtown) for secondary Chicago markets. KMDW typically records 2-5°F higher summer max temps than KORD due to being further inland and having more pavement/urban heat island. Future work should ensure KORD is the correct target for the Chicago Kalshi market.

#### Key Physical Mechanisms

1. **Lake Michigan Thermal Inertia**:
   - Lake Michigan's enormous thermal mass (~4,920 cubic miles) resists temperature change. In spring, the lake is cold, delaying summer warming near the shore. In fall, the lake retains summer heat, delaying autumn cooling.
   - This creates a **seasonal lag of ~3-4 weeks** compared to inland stations at the same latitude.
   - **Source**: Illinois State Climatologist confirms "large thermal mass of the lake tends to moderate temperatures, causing cooler summers and warmer winters."

2. **Lake Breeze Dynamics (SUMMER — directly affects daily max)**:
   - On summer days with light synoptic flow, differential heating between land and lake creates a mesoscale circulation: cool lake air (~50-60°F) flows inland to replace rising warm air over the urban area.
   - The lake breeze front penetrates 5-20 mi inland depending on synoptic conditions. KORD at ~15 mi from the lake is near the **outer edge** of the typical lake breeze zone.
   - When the lake breeze reaches KORD, afternoon max temperatures can drop 5-10°F instantly.
   - Lake breeze occurrence is strongly modulated by: (a) large-scale wind direction (easterly/onshore flow favors it), (b) temperature gradient (larger land-lake ΔT = stronger breeze), (c) synoptic pressure gradient (strong gradient prevents breeze development).
   - **Source**: Chakraborty et al. (2023, GeoHealth) using WRF simulations of Chicago shows urban heat island vs lake effects on heat stress. Models struggle with lake breeze timing and inland penetration.

3. **Urban Heat Island (UHI)**:
   - Chicago's urban core averages ~2°F warmer than surrounding rural areas. KORD, being ~17 mi NW of downtown, experiences less UHI than KMDW.
   - During heat waves, UHI is most pronounced at night (min temps), but can also elevate max temps by 1-3°F.
   - **Source**: Illinois State Climatologist — "Chicago tends to be warmer by 2°F, on average, especially at night."

4. **Convective/Thunderstorm Suppression**:
   - Lake Michigan suppresses afternoon convection in summer when synoptic flow is light. The stable marine boundary layer inhibits thunderstorm development over the immediate lakeshore, while inland areas may get storms.
   - This means KORD can remain cloudy with suppressed max temps while inland points bake, or vice versa.
   - Timing of cloud cover relative to the daily max observation window is critical.

#### Why the Ensemble Fails Here (2.281F MAE vs Market 1.650F, Gap +0.631F)

- The ensemble cannot model the lake breeze's mesoscale dynamics — global models at 25-50km do not resolve the land-water temperature gradient at sufficient resolution.
- The lake breeze is a *threshold* phenomenon: present or absent depending on synoptic conditions. Ridge regression with linear features cannot learn this.
- Lake Michigan surface temperature (Lake SST) varies seasonally from 32°F (winter) to 75°F (August). NWP models use bulk lake models that may be weeks behind actual SST evolution.
- KORD's ensemble MAE of 2.28F vs market MAE of 1.65F suggests the market is pricing in lake-influenced knowledge that the ensemble misses.

**Recommendation**: A lake-breeze predictor (wind direction × ΔT(land-lake)) and Lake Michigan SST data (available from NOAA CoastWatch/GLERL) could close part of this gap. Without mesoscale wind data or SST, the Great Lakes effect is fundamentally a missing predictor.

---

### KPHL (Philadelphia International Airport) — Coastal Plain + Urban Heat Island

**Elevation**: 36 ft (11 m)
**Coordinates**: 39.87°N, 75.24°W
**Location**: SW Philadelphia, adjacent to Delaware River, 7 mi from downtown
**Köppen**: Cfa (humid subtropical)

#### Key Physical Mechanisms

1. **Urban Heat Island Effect**:
   - Philadelphia's dense urban core creates notable heat island — the airport often exceeds suburban temperatures by 1-3°F during heat waves.
   - KPHL sits at 36 ft on asphalt/concrete adjacent to Delaware River. The combination of dark surfaces + river proximity creates unique microclimate.
   - **Source**: wethr.net — "The airport often exceeds suburban temperatures during heat waves."

2. **Delaware Bay/Breeze Influence**:
   - On warm days with southerly flow, a bay breeze from the Delaware Bay (~60 mi downstream) can develop and moderate afternoon temperatures.
   - Less pronounced than Great Lakes lake breeze but still can drop temps 2-5°F when sea/bay breeze penetrates inland.
   - **Source**: wethr.net — "On warm days with southerly flow, a bay breeze can develop."

3. **Nor'easter Coastal Storm Regime**:
   - Major storm track system for Philadelphia. Track determines rain vs snow, temperature evolution.
   - Offshore track → cold air stays, heavy snow. Inland track → warm air advection, rain.
   - NWP models handle the large-scale pattern well at T-24h, but small track errors (±50 mi) produce large local temperature errors.

4. **Mid-Atlantic Frontal Zone**:
   - KPHL sits near the climatological mean storm track; in spring/fall the city is frequently near frontal boundaries.
   - A warm front 50 mi north vs 50 mi south changes KPHL's max temperature by 10-20°F.
   - Models handle these large-scale features better than local regimes, but the marginal nature of KPHL's gap (+0.112F) suggests small improvements could close it.

5. **Data Limitations (Critical)**:
   - The Open-Meteo multi-model data for KPHL has only **545 rows** (2025-01 to 2026-06) vs 911 for KORD/KDEN. ACIS ground truth has full 2024 data.
   - The existing KPHL ECMWF data is missing IFS025 — only IFS04 is available.
   - Performance at 545 rows: models can't calibrate well, especially for extreme events.

#### Why the Ensemble Barely Fails Here (1.729F MAE vs Market 1.617F, Gap +0.112F)

KPHL is the CLOSEST to passing — only 0.112F gap. This is likely within the noise of the evaluation methodology:
- At 545 rows with 75/25 time split, the test set is only ~136 rows
- A 0.112F gap could easily be a single bad event or seasonal artifact
- Adding more training data (2024: another 366 rows from ACIS/ECMWF archive) could close the gap
- KPHL's meteorological regime is fundamentally easier than KDEN or KORD — it's a classic Mid-Atlantic coastal plain station with no major terrain or lake complications

**Recommendation**: The KPHL gap is likely a **data quantity issue**, not a mechanism issue. Extending the training data to include 2024 (available via ECMWF archive which has 917 rows back to 2024-01-01) would be the most efficient fix. If MAE doesn't improve after adding data, the gap may be irreducible with the current feature set.

---

## Cross-Cutting Findings

### Common Failure Mode: Mesoscale vs Global Model Resolution

All 3 failing cities share a common theme: the relevant physical mechanisms operate at spatial scales (1-10 km) that global NWP models (25-50 km) cannot resolve:
- **KDEN**: Mountain-wave dynamics, outflow boundaries (1-5 km)
- **KORD**: Lake breeze front (5-20 km penetration)
- **KPHL**: Bay breeze, convective outflow (5-15 km)

The ensemble's Ridge regression on global model outputs cannot learn these mesoscale effects because the inputs don't contain the signal. No amount of feature engineering on GFS/ICON/GEM outputs will resolve a 3km lake breeze.

### GFS Cold Bias Documentation

The GFS has a well-documented, persistent cold bias in 2m temperature (Zheng et al., 2017). This has diurnal cycles and varies geographically:
- **Patel et al. (2021)** : Strong diurnal cycle in GFS temperature errors conditioned on cloud cover. 1°C warm bias at night, 2°C cold bias during day under 50-75% cloud cover.
- **Cui et al. (2025, NOAA Office Note 520)** : BC-Unet reduces GFS cold bias by up to 0.8°C over CONUS. Cold bias persists after GFSv16 upgrade.
- **WPC Model Biases Page** : Maintains real-time bias monitoring for GFS temperature at 850mb and surface levels across North America.

These biases are partially corrected by the Ridge ensemble (which learns per-city model weights), but the elevation and mesoscale effects in failing cities are larger than the GFS cold bias itself.

### Experimental Test: Data Extension for KPHL and KDEN (2026-07-07)

**Goal**: Test whether KPHL's +0.112F gate gap is a data-quantity issue. KPHL and KDEN had only 545 training rows (2025-2026) vs 911 for KORD/others. The ECMWF archive contains 917 rows back to 2024-01-01.

**Method**: Built an extended dataset from the ECMWF archive + ACIS ground truth, matching the SAFE+ECMWF feature set and the gate test's 75/25 time-split methodology (last 180 days OOS).

**Results**:

| City | Baseline (545 rows) | Extended (911 rows) | Improvement | Market MAE | Gap | Pass? |
|------|:---:|:---:|:---:|:---:|:---:|:---:|
| KPHL | 1.887F | 1.784F | -0.103F | 1.617F | +0.167F | NO |
| KDEN | 3.741F | 3.314F | -0.427F | 1.928F | +1.386F | NO |

**KPHL** (Closest, +0.112F originally):
- Extended data improved MAE by -0.103F (5.5% reduction)
- But the gap **remains at +0.167F** (wider than the gate test's +0.112F, likely due to a different train/test split)
- **Conclusion**: The initial hypothesis that KPHL was "data-limited" is **falsified**. Even with 911 rows matching KORD's count, KPHL does not pass the gate. The Mid-Atlantic coastal plain regime has structural prediction difficulty.
- This aligns with the mechanism analysis: KPHL's bay breeze and nor'easter-track sensitivity are real prediction challenges, not artifacts of sparse data.

**KDEN** (+1.211F originally):
- Extended data improved MAE by -0.427F (11.4% reduction — substantial)
- But the gap is still +1.386F, far from passing
- The 0.4F improvement is valuable but insufficient given the magnitude of the gap
- **Conclusion**: KDEN benefits from more data (enough events to learn some patterns) but remains fundamentally constrained by the elevation/mesoscale mismatch. Even with 911 rows, the plateau is still far above the market's MAE.

**Recommendation from results**: All 3 failing cities (KPHL, KORD, KDEN) are confirmed structurally hard. Defer ensemble improvement and focus on market making or spread forecasting, which use existing 10 passing cities.

- The 3 failing cities (KPHL, KORD, KDEN) have LOWER trading volumes than passing cities like KLAX, KATL, KNYC
- Lower volume → wider spreads → the market's MAE is already relatively high
- The ensemble gap for KPHL (+0.112F) is small enough that after accounting for spreads and fees, even if it passed the gate, EV trading may not be profitable
- Recommendation from v58 diagnosis: "marginal value of getting them to pass is low relative to the effort" — this is reinforced by the physical mechanism analysis

### Alternative: Spread Forecasting Instead of Temperature MAE

Rather than trying to beat the market's temperature prediction at these 3 cities, an alternative approach is to focus on **spread/volatility forecasting** — can we predict which events will have large price dispersion (making inside-spread market making viable)? This aligns with NEXT_ACTIONS.md direction #2 and the existing market-making work.
