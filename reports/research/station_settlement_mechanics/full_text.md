# Station-Specific Settlement Mechanics Catalog

**Date**: 2026-07-07
**Mode**: New Direction — NEXT_ACTIONS.md #7
**Status**: Phase 1 complete — station metadata catalog assembled. Phase 2 (historical bias analysis) is the next logical arc.

## Table of Contents
1. [Universal Mechanics: How All ASOS Stations Settle Kalshi Markets](#universal-mechanics)
2. [Two-Layer Rounding: The Noise Floor](#two-layer-rounding)
3. [Station Catalog (13 Cities)](#station-catalog)
4. [Cross-Cutting Findings](#cross-cutting-findings)
5. [Trading Implications](#trading-implications)
6. [Future Work](#future-work)

---

## Universal Mechanics: How All ASOS Stations Settle Kalshi Markets

Every Kalshi weather contract uses the same settlement pipeline:

1. **Sensor**: HO-1088 hygrothermometer (or equivalent) at the ASOS station measures temperature every 10 seconds with 0.1°F precision in Celsius
2. **1-minute average**: At least 4 of the 6 ten-second samples are averaged to produce a 1-minute value
3. **5-minute running average**: The 1-minute values are smoothed with a 5-minute boxcar moving average
4. **Extreme selection**: The daily high is the maximum of the 5-minute running averages for the LST day (midnight to midnight local standard time)
5. **Celsius rounding**: The raw sensor reading is in Celsius, rounded to nearest whole °C internally
6. **Fahrenheit conversion**: Rounded °C → multiply by 1.8, add 32
7. **Fahrenheit rounding**: The result is rounded to nearest whole °F (0.5 rounds up)
8. **CLI publication**: The NWS Daily Climatological Report (CLI) publishes the rounded °F value — this is Kalshi's binding settlement source
9. **First published CLI wins**: Kalshi uses the first published CLI report. Any subsequent corrections do not affect settlement.

**Key implication**: The settlement temperature is NOT the temperature experienced at the airport. It is the outcome of a specific measurement and reporting pipeline. A NWP model that predicts "the temperature at the airport" is predicting a different quantity than the CLI report records.

### LST vs DST Trap

- The NWS CLI report uses **Local Standard Time** (LST), not Daylight Saving Time (clock time)
- During DST (March-November for most US cities), the reporting window runs from 1:00 AM to 12:59 AM the next day in clock time
- A temperature spike at 11:30 PM clock time in July falls inside the correct LST day, not the next one
- When aligning forecasts with settlement dates, always convert to LST for the target city's timezone

---

## Two-Layer Rounding: The Noise Floor

The Celsius→Fahrenheit conversion introduces a systematic uncertainty that is purely measurement noise. Here is why:

### Path from Sensor to CLI

```
Sensor reading (°C, 0.1°F precision) → Round to nearest °C → Convert to °F → Round to nearest °F
```

### Example: How 74.4°F vs 74.6°F produce different outcomes

**Scenario A**: Sensor reads 23.5°C (74.3°F)
- Rounded to nearest °C: 24°C
- Converted to °F: 75.2°F
- Rounded to nearest °F: **75°F**

**Scenario B**: Sensor reads 23.6°C (74.5°F)
- Rounded to nearest °C: 24°C
- Converted to °F: 75.2°F
- Rounded to nearest °F: **75°F**

**Scenario C**: Sensor reads 23.4°C (74.1°F)
- Rounded to nearest °C: 23°C
- Converted to °F: 73.4°F
- Rounded to nearest °F: **73°F**

The Celsius rounding threshold (23.5°C↔24°C) means that a 0.1°C (0.18°F) change in the sensor reading can produce a 2°F difference in the CLI output near certain boundaries.

### Practical Impact

- **Typical noise floor**: ±0.5-1.0°F of uncertainty in the settlement value relative to the "true" air temperature at the station
- **Bracket-boundary risk**: For contracts where the ensemble mean is within 1.5°F of a bracket threshold, the rounding noise dominates the signal
- **Recommendation**: Minimum EV threshold should be widened for bracket boundaries. A 5-10% margin on probability estimates is consumed by measurement noise alone.

---

## Station Catalog (13 Cities)

### KLAX — Los Angeles International Airport

| Property | Value |
|---|---|
| ICAO | KLAX |
| Full name | Los Angeles International Airport |
| ASOS station type | ASOS |
| Elevation | 128 ft (39 m) |
| Coordinates | 33.9425°N, 118.4081°W |
| Distance from coast | ~2 miles (adjacent to Pacific Ocean) |
| Sensor model | HO-1088 (standard ASOS) |
| Network | CA_ASOS |
| Data since | 1931 (IEM record) |
| Notable microclimate | **Marine layer dominance**. LAX sits on the coast where cool, moist Pacific air is capped by a temperature inversion. Summer afternoons frequently see the marine layer burn off by noon and the station temperature spike. But on overcast "June gloom" days, the high can be 10-15°F cooler than inland LA. |
| Known biases | Seasonal marine layer modulation (Predict & Profit source). KLAX is the best-performing city in the ensemble (0.988F MAE vs market 1.539F — +0.551F advantage), suggesting the marine layer is already well-captured by the 4-model ensemble. |
| Wind regime | Sea breezes (SW-W) dominate afternoon hours, bringing cool marine air. Offshore (NE-E) Santa Ana winds can spike temperatures 10-20°F above normal. |
| Note for trading | KLAX is the most forgiving city — the ensemble already has the largest advantage here. Station mechanics matter least for KLAX of all 13 cities. |

### KNYC — Central Park, New York City

| Property | Value |
|---|---|
| ICAO | KNYC |
| Full name | Central Park Observatory / Belvedere Castle |
| ASOS station type | ASOS (non-airport — unique in this catalog) |
| Elevation | 128 ft (39 m) |
| Coordinates | 40.7789°N, 73.9692°W |
| Distance from water | ~5 miles from Atlantic, adjacent to Central Park reservoir |
| Sensor model | HO-1088 |
| Data since | 1876 (longest record of any station here) |
| Notable microclimate | **Urban park in the most dense city in the US**. Central Park is NOT an airport — it sits in a large green space surrounded by urban heat island. The park itself is slightly cooler than surrounding Manhattan, but the station still reads warmer than suburban/rural stations. |
| Seasonal bias | Summer: urban heat island elevates night-time lows, but daytime highs are moderated by park vegetation and tree canopy. Winter: slightly warmer than surrounding areas due to heat retention from the city. |
| Notable comparison | LaGuardia (KLGA) and JFK (KJFK) have different microclimates and consistently different temperatures from Central Park. A trade on KNYC must NOT use LGA or JFK data for ground truth. |
| Note for trading | The NY market family has THREE distinct station markets (KNYC, KLGA, KJFK) from wethr.net. Ensure you are trading the correct one. The existing repo uses KNYC (Central Park). |

### KORD — Chicago O'Hare International Airport

| Property | Value |
|---|---|
| ICAO | KORD |
| Full name | Chicago O'Hare International Airport |
| ASOS station type | ASOS |
| Elevation | 668 ft (204 m) |
| Coordinates | 41.9786°N, 87.9048°W |
| Distance from Lake Michigan | ~15 miles (west of the lake) |
| Notable microclimate | **Great Lakes lake breeze is the dominant systematic bias**. Lake Michigan's thermal mass moderates temperatures near the shore. In summer, lake breezes can drop KORD's max temps 5-10°F when the wind shifts onshore. This is a threshold phenomenon — present or absent — that linear models cannot learn. |
| Known biases | **Cold bias during lake breeze events** (Predict & Profit). When the wind is from the east (off Lake Michigan), KORD's high is suppressed. When the wind is from the west (continental), no suppression. |
| Seasonality | Lake breeze strongest in late spring through early fall (April-October). Winter: lake effect snow dominates but temperature effects are smaller. |
| NWP failure mode | Global models at 25-50km cannot resolve the lake breeze front. They predict the regional temperature gradient correctly but miss the sharp local boundary. HRRR (3km) can resolve it. |
| Note for trading | KORD has the largest ensemble-market gap (-0.609F) among the 3 failing cities. Lake breeze is the primary cause. A lake-breeze flag feature (wind direction × season) could close much of this gap. |

### KDCA — Ronald Reagan Washington National Airport

| Property | Value |
|---|---|
| ICAO | KDCA |
| Full name | Ronald Reagan Washington National Airport |
| ASOS station type | ASOS |
| Elevation | 15 ft (5 m) |
| Coordinates | 38.8521°N, 77.0377°W |
| Distance from water | Adjacent to Potomac River |
| Notable microclimate | **Urban heat island + river proximity**. KDCA sits on the Potomac River in the dense DC metro area. The airport is surrounded by asphalt, concrete, and urban development. |
| Known biases | **Warm bias during SW flow (~1.2°F)** (Predict & Profit). When the wind is from the southwest, the station reads significantly warmer than the regional NWP average. During northeast flow, the bias is much smaller. |
| River effect | The Potomac River moderates temperatures slightly but the dominant effect is the urban heat island. Summers are hot and humid. |
| Note for trading | KDCA is a gate-passing city (+0.075F ensemble advantage — narrow margin). The wind-direction-dependent bias could explain why the margin is so thin. A wind-direction-conditioned correction would be the highest-value station-specific feature to add. |

### KBOS — Boston Logan International Airport

| Property | Value |
|---|---|
| ICAO | KBOS |
| Full name | Boston Logan International Airport |
| ASOS station type | ASOS |
| Elevation | 20 ft (6 m) |
| Coordinates | 42.3601°N, 71.0589°W |
| Distance from water | On Boston Harbor (Atlantic Ocean) |
| Notable microclimate | **Sea breeze timing determines afternoon high**. KBOS sits on a peninsula in Boston Harbor. Sea breezes from the Atlantic arrive in the afternoon, capping temperatures when they arrive early but allowing them to rise when delayed. |
| Known biases | **Sea breeze timing effect** (Predict & Profit). The timing of the sea breeze front arrival determines whether the afternoon high occurs before or after the marine influence begins. |
| Seasonal effect | Strongest in spring and summer when land-sea temperature gradients are largest. Fall and winter: weaker, smaller effect. |
| Note for trading | KBOS is a gate-passing city (+0.111F ensemble advantage). The edge is narrow. Sea breeze timing is hard to predict with daily-resolution data. Intraday data would help. |

### KDEN — Denver International Airport

| Property | Value |
|---|---|
| ICAO | KDEN |
| Full name | Denver International Airport |
| ASOS station type | ASOS |
| Elevation | 5,404 ft (1,647 m) |
| Coordinates | 39.7392°N, 104.9903°W |
| Notable microclimate | **Complex terrain + high elevation**. Denver sits on the high plains east of the Rocky Mountains. The Front Range orography creates non-linear weather effects that global NWP models at 25-50km cannot resolve. |
| Known biases | **Elevation mismatch**: NWP models have ~3-5°F systematic errors at Denver's elevation. The model grid cell represents a larger area at lower average elevation. |
| Non-linear effects (not correctable with linear regression) | **Chinook winds**: Downslope winds from the Rockies can raise temperatures 30-50°F in hours in winter. **Thunderstorm outflow boundaries**: Summer convection creates 15-20°F drops in minutes. |
| NWP failure mode | Denver is the worst-performing city for essentially all NWP models globally. The 4-model Ridge ensemble has 3.045F MAE vs market 1.928F — the largest gap (-1.117F) of any city. |
| Note for trading | KDEN is likely structurally impossible to beat with global NWP models alone. HRRR (3km) data may help. The market likely already prices Denver's difficulty into spreads. |

### KPHX — Phoenix Sky Harbor International Airport

| Property | Value |
|---|---|
| ICAO | KPHX |
| Full name | Phoenix Sky Harbor International Airport |
| ASOS station type | ASOS |
| Elevation | 1,135 ft (346 m) |
| Coordinates | 33.4484°N, 112.0740°W |
| Notable microclimate | **Urban heat island in a desert city**. Phoenix experiences extreme urban heat island effects — the airport and surrounding metro area are 5-10°F warmer than the surrounding Sonoran Desert. The airport is near the Salt River bed. |
| Seasonal bias | Summer: Monsoon season (July-September) brings humidity and thunderstorms that can cause sharp temperature drops. Winter: Clear, dry conditions with large diurnal swings (30-40°F day/night). |
| Note for trading | KPHX passes the gate (+0.144F advantage) and has the best ensemble MAE (0.924F) of any city. The high-volume KXHIGHTPHX market makes this a valuable direction. The desert urban heat island seems well-captured by the ensemble. |

### KMIA — Miami International Airport

| Property | Value |
|---|---|
| ICAO | KMIA |
| Full name | Miami International Airport |
| ASOS station type | ASOS |
| Elevation | 8 ft (2 m) |
| Coordinates | 25.7617°N, 80.1918°W |
| Distance from water | ~5 miles from Atlantic, adjacent to Biscayne Bay |
| Notable microclimate | **Coastal subtropical, sea breeze dominant**. Miami's temperature is strongly modulated by sea breezes from the Atlantic and Biscayne Bay. Afternoon convection (thunderstorms) is common in summer, capping temperatures. |
| Known peculiarity | ACIS data for Miami is the most likely to have station substitution issues — the official NWS observation station for Miami was historically at different locations (Miami International vs Opa Locka). |
| Note for trading | KMIA passes the gate (+0.120F advantage) with a tight margin. The sea breeze and afternoon convection are predictable patterns. |

### KSFO — San Francisco International Airport

| Property | Value |
|---|---|
| ICAO | KSFO |
| Full name | San Francisco International Airport |
| ASOS station type | ASOS |
| Elevation | 13 ft (4 m) |
| Coordinates | 37.6213°N, 122.3790°W |
| Distance from water | Adjacent to San Francisco Bay, ~5 miles from Pacific |
| Notable microclimate | **Marine layer fog is the defining feature**. KSFO sits on the western edge of San Francisco Bay. Summer fog (Karl the Fog) can keep temperatures in the 60s°F while inland areas reach 90s°F. The temperature gradient from KSFO to inland East Bay can exceed 30°F. |
| Marine layer mechanics | Summer: Cold Pacific upwelling → fog/marine layer → burns off by afternoon in some areas → KSFO may be in fog all day or clear by noon. Winter: Rainy season, less fog. |
| Known bias | Predict & Profit notes marine layer influence varies significantly by season at KLAX — the same applies more strongly to KSFO. The marine stratus forecast (NWS ZOA) is a key input. |
| Note for trading | KSFO is a recent gate addition (+0.044F advantage — the thinnest margin). The marine layer creates massive variability that the ensemble only partially captures. This is the city where station mechanics likely explain the most residual variance. |

### KSEA — Seattle-Tacoma International Airport

| Property | Value |
|---|---|
| ICAO | KSEA |
| Full name | Seattle-Tacoma International Airport |
| ASOS station type | ASOS |
| Elevation | 433 ft (132 m) |
| Coordinates | 47.6062°N, 122.3321°W |
| Distance from water | ~10 miles from Puget Sound |
| Notable microclimate | **Puget Sound convergence zone + marine influence**. KSEA sits in the Puget Sound lowlands, between the Olympic Mountains (west) and Cascade Range (east). The convergence zone creates unpredictable precipitation patterns and cloud cover that moderates temperatures. |
| Seasonal bias | Summer: Dry, sunny, mild — temperatures are predictable. Winter: Cloudy, rainy, with occasional arctic outflow events that drop temperatures below freezing. |
| Note for trading | KSEA is a recent gate pass (+0.201F advantage). The marine influence and convergence zone are partially captured by the ensemble. Station mechanics are less critical here than at KSFO or KORD. |

### KATL — Hartsfield-Jackson Atlanta International Airport

| Property | Value |
|---|---|
| ICAO | KATL |
| Full name | Hartsfield-Jackson Atlanta International Airport |
| ASOS station type | ASOS |
| Elevation | 1,026 ft (313 m) |
| Coordinates | 33.6407°N, 84.4277°W |
| Notable microclimate | **Urban heat island in the Piedmont region**. Atlanta is one of the most heat-island-intense US cities — the airport sits in a massive urban/suburban matrix with extensive asphalt and concrete. |
| Seasonal patterns | Summer: Hot, humid, with afternoon thunderstorms that cap temperatures. Winter: Variable — occasional snow/ice events from the collision of Gulf moisture and Arctic air. |
| Note for trading | KATL passes the gate with a solid +0.362F advantage. The heat island effect is likely already captured by the ensemble. |

### KHOU — George Bush Intercontinental Airport (IAH)

| Property | Value |
|---|---|
| ICAO | KHOU (note: Kalshi uses KHOU, but the actual ASOS station is at IAH/KIAH) |
| Full name | George Bush Intercontinental Airport |
| **Important station note** | The Kalshi ticker uses KHOU, but the actual ASOS station is at **KIAH** (George Bush Intercontinental). The Kalshi API maps KHOU to the Houston market but the NWS climate report uses KIAH. This is a known station-ID inconsistency. |
| Elevation | 97 ft (30 m) |
| Coordinates | 29.9902°N, 95.3368°W |
| Notable microclimate | **Subtropical, Gulf moisture dominant**. Houston's temperature is heavily moderated by Gulf of Mexico moisture. High humidity keeps overnight temperatures high. Sea breeze from the Gulf can arrive in the afternoon, dropping temperatures. |
| Note for trading | KHOU has the thinnest ensemble advantage of the gate-passing cities (+0.029F — essentially a tie). The KHOU/KIAH station mapping inconsistency should be verified. If the ACIS data uses a different station than the Kalshi settlement, the MAE comparison is inaccurate. |

### KPHL — Philadelphia International Airport

| Property | Value |
|---|---|
| ICAO | KPHL |
| Full name | Philadelphia International Airport |
| ASOS station type | ASOS |
| Elevation | 36 ft (11 m) |
| Coordinates | 39.9526°N, 75.1652°W |
| Distance from water | Adjacent to Delaware River |
| Notable microclimate | **Coastal plain urban heat island + river proximity**. KPHL sits on the Delaware River in a major urban area. |
| Failing city status | KPHL is the closest to passing the gate (-0.112F). The meteorology research concluded this is mainly a data-limited problem (545 training rows vs 911 for KORD). |
| Known issues | ECMWF IFS025 data missing from the training set. Data extension to include 2024 (another 366+ rows) should close most of the gap. |
| Seasonal note | Urban heat island is strongest during heat waves. Occasional bay breeze from Delaware Bay can cool the station on summer afternoons. |

---

## Cross-Cutting Findings

### 1. KNYC is Unique — Not an Airport

New York City's Central Park station (KNYC) is the only non-airport station in the 13-city catalog. Its urban-park microclimate is fundamentally different from the other 12 airport stations. This means:
- The ensemble may be systematically more accurate for KNYC than for airport stations (park vegetation moderates extremes)
- Temperature data from LGA or JFK should never be substituted
- KNYC has the longest data record (since 1876) and is the most studied climate station in the US

### 2. Station-ID Inconsistency at KHOU

KHOU (Kalshi ticker) → KIAH (actual ASOS station) needs verification. If the repo's ACIS data uses KIAH but the ACIS station mapping says "KHOU icao", the data may be coming from the wrong station. This should be validated by checking the meta.sid field in the ACIS API response.

### 3. Wind Direction Is the Single Most Informative Station Feature

Across 4 stations with documented biases (KDCA SW flow warm, KORD lake breeze NE→E cold, KLAX marine layer SW cool, KBOS sea breeze E arrival), **wind direction** is the common conditioning variable. This is a feature the existing ensemble does not use. Adding wind-direction-conditioned bias corrections could close much of the ensemble-market gap.

### 4. Urban Heat Island Is Pervasive But Partially Priced

Airport ASOS stations are consistently warmer than properly-sited reference stations (1-3°F, per the Reno study/AMS literature). The Kalshi market already prices this — traders know airports run warm. But the ensemble does not correct for it, which explains why gate-passing cities like KDCA (+0.075F) and KSFO (+0.044F) have such thin margins.

### 5. The Two-Layer Rounding Creates an Irreducible Noise Floor

The Celsius→Fahrenheit→rounding pipeline means that even with a perfect temperature measurement, the CLI report has ±0.5-1.0°F of rounding uncertainty. This is:
- **Irreducible**: Cannot be predicted or hedged
- **Uniform across stations**: All stations face the same pipeline
- **Critical for bracket boundaries**: Trades within ~1.5°F of a threshold are partially bets on rounding noise
- **A minimum EV requirement**: If the edge is smaller than the rounding uncertainty, it's noise

---

## Trading Implications

### For the EV Pipeline

1. **KDCA wind-direction correction**: Add a SW-flow warm bias adjustment (+0.5-1.2°F) to the ensemble prediction when wind is from SW. This alone could turn KDCA's thin +0.075F advantage into a more comfortable margin.
2. **KORD lake breeze flag**: Add a lake-breeze suppression when wind is from the east quadrant (NE-SE) in summer. This is the single highest-value station-specific feature — KORD has the second-largest ensemble gap.
3. **KSFO marine layer adjustment**: The thin +0.044F margin at KSFO suggests the marine layer is causing large residual variance. This city needs intraday data to confirm.

### For Market Making

1. **Minimum EV thresholds by station**: For stations with large rounding uncertainty (all of them), set minimum EV thresholds higher than the rounding noise floor (~1-2¢ per contract).
2. **Avoid KORD and KDEN for maker quoting**: These stations have the most unpredictable station-measurement deviations. Widening maker spreads significantly or avoiding altogether is prudent.
3. **KNYC is the safest station for maker quoting**: Long data record, well-characterized microclimate, moderate urban heat island.

### For Strategy Ranking

Station-specific settlement mechanics add noise that is:
- **Low for**: KLAX, KPHX, KATL (large ensemble advantage already)
- **Medium for**: KBOS, KMIA, KSEA, KNYC (small biases, well-characterized)
- **High for**: KDCA, KORD, KDEN, KSFO, KPHL (structural issues, wind-direction dependence)

---

## Future Work

### Phase 2 — Historical Bias Analysis (recommended next research arc)

For each station, compute:
- Ensemble prediction error vs ACIS ground truth
- Partition residuals by wind direction (from Open-Meteo hourly wind data or the archive endpoint)
- Measure bias magnitude for each wind quadrant
- Check if the bias is consistent across seasons
- Verify the KHOU/KIAH station mapping

### Phase 3 — Trading Overlay (deliverable)

Create a `station_bias_corrections.json` file with:
- Per-city mean bias by wind direction
- Per-city rounding noise floor
- Recommended minimum EV threshold
- Recommended maker spread width adjustment
- Station trust score (1-5)

Then integrate as an overlay into the EV pipeline and market-making simulator.

### Phase 4 — Data Source Verification

- Cross-check ACIS station IDs against the NOAA ISD station history file to ensure the correct station is being queried
- Verify Kalshi settlement station by reading market rules for a sample of contracts
- Check whether Kalshi uses KMDW (Midway) or KORD (O'Hare) for Chicago — some sources suggest KMDW is the reference for Chicago markets
