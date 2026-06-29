# Tier C Feature Data Audit: Definitive Answers

For each Tier C feature, this document answers: **How do we get the data? What does the quality look like? How far back does it go? What are the gotchas?**

---

## 1. SST Initialization Error (Buoy vs. Model SST)

### The Concept
Compare the actual sea surface temperature (measured by a buoy near LAX) with the SST the weather model *thinks* is there. When they diverge, the marine layer forecast is wrong, and ALL models inherit the same error.

### The Buoy Side: NDBC Stations

**Best station: Buoy 46025 (Santa Monica Basin)**
- Location: 33.749°N, 119.053°W — ~60 miles offshore, in the Santa Monica Basin
- **History: 1982–present (44 years)**
- Reports: hourly standard meteorological data including `WTMP` (water temperature)
- Data format: fixed-width text files, one file per year

**Alternative: Buoy 46221 (Santa Monica Bay)**
- Location: 33.855°N, 118.633°W — much closer to shore (~6 miles off Santa Monica)
- **History: 2004–present (22 years)**
- Reports: same format as 46025

**How to get historical data:**
- Direct download: `https://www.ndbc.noaa.gov/view_text_file.php?filename=46025h{YEAR}.txt.gz&dir=data/historical/stdmet/`
- Programmatic: NOAA ERDDAP server at `https://coastwatch.pfeg.noaa.gov/erddap/` — query by station ID, time range, returns CSV/NetCDF
- Python: `erddapy` library or direct `requests` to ERDDAP REST API

### Data Quality & Reliability

> [!WARNING]
> **Gotcha #1: Data gaps are common.** Buoys go offline for maintenance, vandalism, sensor failure, and storms. There is no guaranteed uptime percentage. You must inspect each year's data file and count missing hours (coded as `99.0` or `999.0` in the `WTMP` column).

> [!WARNING]
> **Gotcha #2: 46025 is far offshore.** It's 60 miles from LAX. The SST at 46025 may not perfectly represent the coastal SST that drives the marine layer at the airport. Coastal upwelling can create 3–5°F cold anomalies very close to shore that 46025 doesn't capture. 46221 is much closer but has shorter history.

> [!IMPORTANT]
> **Gotcha #3: Sensor drift and replacement.** When buoys are serviced, the SST sensor may be replaced. The new sensor may have a slightly different calibration. Historical data files have been QC'd by NDBC, but subtle discontinuities can exist. The quality-controlled historical archive is more reliable than real-time data (which only gets "gross error checking").

**Quality verdict: 7/10.** Long history, reliable bulk, but gaps and coastal representativeness are real issues.

### The Model Side: What SST Do Models Actually Use?

This is more complicated than "just look up the model's SST." Here's what actually happens:

- **GFS** uses the **NSST (Near Sea Surface Temperature)** model — it doesn't just ingest a fixed SST product. It runs its own simplified ocean model to simulate skin temperature, diurnal warming, and sub-layer cooling. The "foundation temperature" (deep, diurnal-free SST) is a control variable analyzed within GFS data assimilation (GSI).
- **HRRR** initializes from RAP, which inherits SST from GFS.
- **ECMWF** uses **OSTIA** (Met Office product, ~6km resolution).

**How to get the model's SST:**
- **Option A: Open-Meteo Historical Forecast API** — query for `surface_temperature` or `soil_temperature_0cm` at the buoy's coordinates. Available from **2022 onwards**. This gives you "what GFS/HRRR thought the surface temp was." You'd compare this against buoy WTMP.
  - Endpoint: `https://historical-forecast-api.open-meteo.com/v1/forecast?latitude=33.749&longitude=-119.053&hourly=surface_temperature&start_date=2022-01-01&end_date=2022-12-31`
- **Option B: Download raw GRIB2 files from NOMADS** — gives you exact SST field. But this is heavy: each GFS cycle is ~40GB.
- **Option C: RTG_SST archive** — NCEP's 0.5° and 0.083° operational SST analysis. Archived at NCEI. But this is what feeds INTO the model, not the model's actual used value.

> [!IMPORTANT]
> **Gotcha #4: Getting the model's SST is not straightforward.** The simplest path is Open-Meteo for surface_temperature at the buoy location, but this is technically "what the atmospheric model predicted for surface temp at that point" — which over ocean should approximate the SST input. You'd need to verify this assumption with a few spot checks.

**Historical overlap available:** You can compute `buoy_SST − model_SST` from **2022 to present** using Open-Meteo + NDBC. That gives ~4 years. For pre-2022, you'd need raw GRIB files from NOMADS (which are archived back to ~2004 for GFS).

### Summary Scorecard

| Dimension | Score | Notes |
|-----------|-------|-------|
| Historical depth | ⭐⭐⭐⭐ | Buoy: 1982+. Model SST via Open-Meteo: 2022+. Raw GRIB: 2004+. |
| Ease of collection | ⭐⭐⭐ | Buoy data is trivial. Model SST requires either Open-Meteo (easy) or GRIB parsing (hard). |
| Data quality | ⭐⭐⭐ | Buoy gaps + offshore representativeness issue. Model-side is a proxy. |
| Relevance to LAX temp | ⭐⭐⭐⭐ | SST directly drives marine layer → strong causal link. |
| **Overall feasibility** | **⭐⭐⭐** | Doable with caveats. The buoy-model comparison is straightforward but the signal chain (SST error → marine layer error → surface temp error) adds noise. |

---

## 2. Cloud-Radiation Feedback Conditional on Inversion Strength

### The Concept
When the marine inversion is strong but thin, models systematically underestimate stratus cloud persistence → they let too much solar radiation through → warm bias in max temp. The idea is to detect this condition from morning sounding data and use it to predict model error direction.

### What Data Do You Actually Need?

You need **two things**:
1. **Inversion strength** — measured from a morning radiosonde (weather balloon)
2. **Whether the model got the clouds right** — compared against observed cloud cover

### Data Source #1: Radiosondes (Soundings)

**Stations near LAX:**
- **VBG (Vandenberg SFB)** — ~140 miles NW of LAX. WMO ID: 72393.
- **NKX (Miramar/San Diego)** — ~120 miles SE of LAX.
- **Neither station is AT LAX.** There is no routine upper-air station at LAX itself.

**Launch frequency:** Twice daily, at **00Z and 12Z** (4 PM and 4 AM Pacific Standard Time).
- The **12Z (4 AM PST)** sounding captures the pre-dawn boundary layer — this is the one that shows the marine inversion before solar heating begins. This is your primary data.
- The **00Z (4 PM PST)** sounding captures the afternoon well-mixed boundary layer — less useful for inversion detection.

**Historical availability:**
- University of Wyoming archive: **1973–present** (53 years)
- Programmatic access via Python `siphon` library or direct URL scraping
- URL pattern: `http://weather.uwyo.edu/cgi-bin/sounding?region=naconf&TYPE=TEXT%3ALIST&YEAR=YYYY&MONTH=MM&FROM=DDHH&TO=DDHH&STNM=72393`

**How to compute inversion strength:**
From the raw sounding text data, you extract the temperature at each pressure level and compute:
- **LTS (Lower-Tropospheric Stability)** = θ_700mb − θ_surface (potential temperature difference)
- **EIS (Estimated Inversion Strength)** = LTS adjusted for moist adiabatic lapse rate
- Or simply: ΔT_inversion = T_top_of_inversion − T_base_of_inversion (requires identifying the inversion layer in the profile)

> [!WARNING]
> **Gotcha #1: The stations are not at LAX.** VBG is 140 miles away, NKX is 120 miles away. The marine inversion varies spatially — what VBG shows may not match LAX. The inversion can be deeper or shallower over the Santa Monica Bay. This adds **significant noise** to the feature.

> [!WARNING]
> **Gotcha #2: Only 2 soundings per day.** The 12Z (4 AM) sounding is your best shot at capturing the pre-dawn inversion, but the inversion evolves over the course of the morning. By the time the daily max temp matters (noon–3 PM), the boundary layer has changed dramatically. You're using a 4 AM snapshot to predict a 2 PM outcome.

> [!WARNING]
> **Gotcha #3: Data format is messy.** The Wyoming archive returns HTML-wrapped text tables. Parsing is error-prone. The `siphon` library handles this but isn't perfect — it can fail on malformed soundings, partial flights (balloon burst early), or missing levels.

> [!IMPORTANT]
> **Gotcha #4: You don't observe "cloud radiation" directly.** The concept "HRRR underestimates cloud fraction → excess radiation → warm bias" is a model diagnostic. You can't measure "how wrong was the model's radiation." What you CAN measure is: (a) what the inversion looked like at 4 AM, and (b) what the actual cloud cover was at the surface (from METAR). You're inferring the radiation error indirectly.

### Data Source #2: Cloud Cover Observations (METAR at KLAX)

This is much simpler:

- **Source:** Iowa Environmental Mesonet (IEM) ASOS archive
- **URL:** `https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py?station=KLAX&data=all&year1=2020&month1=1&day1=1&year2=2020&month2=12&day2=31&format=comma&direct=yes`
- **History:** IEM archive goes back to **~1998** for most ASOS stations. KLAX data is continuously available.
- **Frequency:** Hourly routine observations + special observations when conditions change rapidly
- **The `skyc1/skyc2/skyc3` and `skyl1/skyl2/skyl3` columns** give cloud cover layers (FEW/SCT/BKN/OVC) and ceiling heights in feet
- **Quality:** Very high — these are automated, calibrated instruments (ceilometers)

**What you'd compute:**
- Morning cloud state at KLAX: was the 8 AM and 10 AM METAR showing BKN/OVC below 2000 ft? (= marine layer present)
- Burn-off time: when did cloud cover transition from BKN/OVC to SCT/FEW/CLR?

### Putting It Together

The composite feature would be:
```
IF inversion_strength (from VBG 12Z sounding) > threshold
AND morning_METAR shows BKN/OVC < 2000ft
THEN models are likely to have warm bias (underestimate cloud persistence)
```

### Summary Scorecard

| Dimension | Score | Notes |
|-----------|-------|-------|
| Historical depth | ⭐⭐⭐⭐⭐ | Soundings: 1973+. METAR: 1998+. More than enough. |
| Ease of collection | ⭐⭐ | Sounding data requires HTML parsing. METAR from IEM is easy (direct CSV). |
| Data quality | ⭐⭐ | Soundings are 140mi away! Only 2/day. METAR is great quality but is at the surface (tells you clouds exist, not why). |
| Relevance to LAX temp | ⭐⭐⭐ | Strong causal chain but diluted by spatial mismatch of sounding station. |
| **Overall feasibility** | **⭐⭐** | The biggest problem is that VBG/NKX soundings are poor proxies for the inversion directly over LAX. This could work but the noise floor is high. |

### A Better Proxy?

Instead of raw soundings, you could use **model pressure-level data** (which IS available at LAX coordinates) as a proxy for the inversion:
- Open-Meteo Historical Forecast API provides `temperature_850hPa`, `temperature_925hPa`, `temperature_1000hPa` at LAX coordinates
- You compute: `LTS_model = θ_700 − θ_surface` from the model itself
- Then ask: "when the model thinks the inversion is weak (low LTS), is it systematically wrong?"
- This is circular (using the model to diagnose the model's error), but if you combine it with OBSERVED cloud cover from METAR (ground truth), you can detect: "model says weak inversion BUT observations show persistent stratus" → "model will have warm bias today"

This proxy approach is **much easier** and avoids the sounding spatial issue entirely. It's available from **2022 onwards** via Open-Meteo.

---

## 3. Post-Rain LSM Bias Window

### The Concept
After rain at LAX, the HRRR's RUC Land Surface Model overestimates soil moisture → excess latent heat → cold bias in max temp for 2–5 days until the model's soil moisture drainage catches up with reality.

### What Data Do You Need?

Just **one thing**: whether it rained at LAX on each day. That's it. The feature is binary/count-based:
- `days_since_rain` — an integer feature (0, 1, 2, 3...)
- Or `rained_in_last_N_days` — binary flags

### Data Source: ACIS API (Same Source as Ground Truth Temp)

- **Endpoint:** `https://data.rcc-acis.org/StnData`
- **Query:** `{"sid":"KLAX","sdate":"2020-01-01","edate":"2025-12-31","elems":"pcpn"}`
- **History:** Goes back decades. Complete daily precipitation record from NWS.
- **Quality:** Official NWS data. Missing values coded as `M`, trace amounts as `T`.
- **Frequency:** Daily totals.

**That's literally all you need.** This is the easiest feature to collect of all six.

> [!TIP]
> You can pull temperature AND precipitation in a single ACIS call: `"elems":"maxt,pcpn"` — you're already calling this API for ground truth, so add precip to the same request.

### Nuances

> [!NOTE]
> **Gotcha #1: The mechanism is HRRR-specific.** The post-rain LSM bias is documented for the RUC LSM used in HRRR. Other models (GFS with Noah-MP, ECMWF with their own LSM) may NOT have the same bias. If the market price is dominated by GFS ensemble output (which uses a different LSM), this feature may not predict Δμ.

> [!NOTE]
> **Gotcha #2: Rainfall amount matters.** A trace of 0.01" may not saturate the LSM the same way a 1" event does. You'll want to test both binary (any rain) and quantitative (amount) features.

> [!NOTE]
> **Gotcha #3: It rains rarely in LA.** Especially May–October (near zero rain). This feature is only active during the rainy season (Nov–Apr), which limits the number of testable events per year to perhaps 10–20 rain events.

### Summary Scorecard

| Dimension | Score | Notes |
|-----------|-------|-------|
| Historical depth | ⭐⭐⭐⭐⭐ | Decades of NWS daily precip records. |
| Ease of collection | ⭐⭐⭐⭐⭐ | One API call adds it to existing ACIS data pull. |
| Data quality | ⭐⭐⭐⭐⭐ | Official NWS data, virtually no gaps. |
| Relevance to LAX temp | ⭐⭐⭐ | Strong mechanism for HRRR, uncertain for other models. Only active during rainy season. Limited events per year. |
| **Overall feasibility** | **⭐⭐⭐⭐** | Easiest to collect by far. Main risk is low sample size (few rain events in LA) and model-specificity. |

---

## 4. Catalina Eddy Detection Beyond Model Resolution

### The Concept
The Catalina Eddy is a mesoscale cyclonic vortex in the Southern California Bight that dramatically cools coastal temps by deepening the marine layer. Models often miss it or mis-time it. Detecting when a real eddy forms but models haven't captured it = large Δμ opportunity.

### What Data Would You Need?

You need to detect eddy presence from observations (ground truth) and compare against model predictions. Options:

**Option A: Surface wind direction at coastal stations**
- The eddy produces anomalous **southerly/southeasterly** winds at LAX (normally winds are NW/W)
- METAR at KLAX includes wind direction (columns `drct` and `sped` in IEM archive)
- If METAR shows sustained S/SE winds while model forecasted NW winds → eddy is present and model missed it
- This is available from IEM, same source as cloud data above. **Easy.**

**Option B: Satellite imagery**
- Visible satellite shows swirling stratus pattern
- GOES data is available from NOAA CLASS archive
- BUT processing satellite imagery to detect eddies is a significant computer vision problem — not practical for a simple trading model

**Option C: Surface pressure gradient**
- The eddy is associated with specific pressure gradient patterns
- METAR reports pressure (SLP column in IEM data)
- You could compute pressure difference between LAX and stations to the north/south
- This is doable but noisy

### Best Approach: Just Use Wind Direction from METAR

The simplest eddy proxy is: **does KLAX METAR show southerly wind when models predicted westerly/northwesterly?**

- Data: already being collected via IEM METAR archive
- Feature: `observed_wind_direction_morning` — specifically, count of hours with wind from 90°–210° during morning (midnight–10 AM)
- No additional data source needed beyond METAR

> [!WARNING]
> **Gotcha #1: This is a detection signal, not a prediction signal.** By the time METAR shows the eddy is present, it's already happening. To use this for trading, you'd need to detect it BEFORE the market adjusts — meaning you need morning observations while the market is still trading on the prior day's model run. The window is narrow.

> [!WARNING]
> **Gotcha #2: Catalina Eddies are infrequent.** Maybe 10–20 events per year during May–September. Each lasts 1–3 days. You're looking at ~30–60 potential data points per year, and only those where the model missed it matter. Sample size will be very small.

> [!IMPORTANT]
> **Gotcha #3: No automated "eddy present" flag exists.** There is no historical dataset that says "Catalina Eddy present on date X." You'd need to define your own detection criteria from METAR wind data and validate it. This is circular — you're building a detector to use as a feature.

### Summary Scorecard

| Dimension | Score | Notes |
|-----------|-------|-------|
| Historical depth | ⭐⭐⭐⭐⭐ | METAR wind data from IEM: 1998+. |
| Ease of collection | ⭐⭐⭐⭐ | Already collected with METAR data. No extra source needed. |
| Data quality | ⭐⭐⭐⭐ | ASOS wind sensors are reliable and well-calibrated. |
| Relevance to LAX temp | ⭐⭐⭐⭐ | Eddies cause massive temp drops. But they're rare. |
| **Overall feasibility** | **⭐⭐⭐** | Easy to get the data, hard to get signal. Too few events. Best used as a binary regime flag rather than a continuous feature. |

---

## 5. Regime Transition Uncertainty Premium

### The Concept
When the weather is transitioning between regimes (marine layer → clear, or clear → marine layer), all models have maximum uncertainty. Even when ensemble spread is high, the ensemble is still under-dispersive → market confidence is too high → tail buckets are underpriced.

### What Data Do You Need?

This is a **compound feature** that requires:
1. **Ensemble spread** — how much do the GEFS members disagree?
2. **Regime state** — is the weather currently transitioning?

### Data Source #1: Ensemble Spread

**Ideal: Full GEFS ensemble (31 members) temperature forecasts archived historically.**

- **Open-Meteo Ensemble API** provides GEFS member-level data for CURRENT forecasts
- **Open-Meteo Previous Runs API** provides archived forecasts from **January 2024 onwards**
- **Before Jan 2024:** You'd need raw GRIB2 files from NOAA's AWS Open Data Registry (`s3://noaa-gefs-pds/`). This contains full ensemble data back to **2017**. But you'd need to extract the LAX grid point from each of 31 members for each forecast cycle — this is heavy data processing (dozens of GB per day).

> [!WARNING]
> **Gotcha #1: Full historical GEFS via Open-Meteo only goes to Jan 2024.** That gives ~2 years of easy ensemble data. Before that, you're processing raw GRIB files, which is a significant engineering effort.

> [!NOTE]
> **Gotcha #2: Open-Meteo doesn't store all 31 members historically.** The Ensemble API has current data; the Historical Forecast API stores the "best match" result (typically a single deterministic value), not ensemble members. For full member-level historical data, you MUST go to NOAA GRIB files.

**Practical alternative:** Instead of full ensemble data, use the **model-to-model spread** from Open-Meteo Historical Forecast API. You can query GFS, HRRR, ECMWF, and ICON forecasts for the same day/location (all available from 2022+) and compute the spread across those 4 models. Not the same as ensemble spread, but a reasonable proxy.

### Data Source #2: Regime Transition Detection

The "regime state" can be inferred from METAR data you're already collecting:
- **Yesterday's cloud state** (BKN/OVC vs CLR/FEW)
- **Today's model forecast** (from Open-Meteo)
- **Transition flag:** `yesterday_cloudy AND today_forecast_clear` or vice versa

No additional data source needed.

### Summary Scorecard

| Dimension | Score | Notes |
|-----------|-------|-------|
| Historical depth | ⭐⭐ | Full ensemble: Jan 2024+. Model spread proxy: 2022+. Raw GRIB: 2017+. |
| Ease of collection | ⭐⭐ | Full ensemble is hard (GRIB processing). Multi-model spread proxy is moderate (multiple Open-Meteo calls). Regime flag is easy (METAR). |
| Data quality | ⭐⭐⭐ | Model output is complete and reliable. The "translation" into a feature is the hard part. |
| Relevance to LAX temp | ⭐⭐⭐⭐ | Strong theoretical backing (documented under-dispersion). |
| **Overall feasibility** | **⭐⭐⭐** | The concept is sound but hard to implement for historical backtesting due to ensemble data limitations pre-2024. Better to start collecting going forward and test after 1 year. |

---

## 6. DST Reporting Window Edge

### The Concept
During DST transitions, the NWS observation window shifts by 1 hour. If the temperature profile peaks near the boundary, the reported max differs from the modeled "daily max."

### What Data Do You Need?

**Just the hourly temperature profile at LAX on DST transition days.** You need to see where the true peak falls relative to the observation window boundaries.

- **Source:** METAR hourly temperatures from IEM (already collected)
- **DST dates:** Fixed — 2nd Sunday of March and 1st Sunday of November each year. Fully deterministic.
- **NWS reporting rules:**
  - Standard Time: midnight–midnight LST
  - DST: 1:00 AM – 1:00 AM local time

### The Reality Check

> [!CAUTION]
> **Gotcha #1: This matters ~4 days per year.** Two DST transitions × ~2 days of possible impact = 4 events/year. With 13 months of Kalshi data, that's **maybe 2 events** you can test historically. This is not statistically testable.

> [!NOTE]
> **Gotcha #2: The temperature difference at the boundary hour is typically 1–2°F.** LAX temperatures don't change dramatically between, say, midnight and 1 AM. The edge (if it exists) is tiny.

### Summary Scorecard

| Dimension | Score | Notes |
|-----------|-------|-------|
| Historical depth | ⭐⭐⭐⭐⭐ | Hourly temp is trivially available. |
| Ease of collection | ⭐⭐⭐⭐⭐ | Already have this data. |
| Data quality | ⭐⭐⭐⭐⭐ | Perfect. |
| Relevance to LAX temp | ⭐ | Tiny effect, ~4 days per year. Untestable. |
| **Overall feasibility** | **⭐** | Not worth pursuing. Too few events, too small effect. |

---

## Overall Ranking: What To Actually Pursue

| Feature | Data Ease | Data Quality | Signal Potential | Events/Year | **Verdict** |
|---------|-----------|-------------|-----------------|-------------|------------|
| **3. Post-Rain LSM Bias** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐ | 10–20 rain events | **START HERE.** Free, one API call. Test immediately. |
| **1. SST Init Error** | ⭐⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐ | Daily (continuous) | **SECOND PRIORITY.** Requires combining two data sources but produces a daily signal. |
| **4. Catalina Eddy** | ⭐⭐⭐⭐ | ⭐⭐⭐⭐ | ⭐⭐⭐⭐ | 10–20 eddy events | **THIRD.** Easy data but low sample size. Best as a regression flag. |
| **2. Cloud-Inversion** | ⭐⭐ | ⭐⭐ | ⭐⭐⭐ | Daily (marine layer season) | **FOURTH.** Use Open-Meteo model-level proxy, not raw soundings. |
| **5. Regime Transition** | ⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐ | ~30–50 transitions/yr | **COLLECT FORWARD.** Not enough historical ensemble data. Start logging now, test later. |
| **6. DST Window** | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐ | 4 | **SKIP.** Untestable with available data. |

---

## Recommended Data Collection Strategy

### Phase 0: What You Can Pull Right Now (Historical)

With a single script, pull for entire Kalshi history (~Feb 2025 – present):

```
ACIS API → daily max temp (maxt) + daily precip (pcpn) for KLAX
```

This gives you:
- Ground truth for Δμ
- Post-rain feature (#3) for free
- Total cost: $0, one HTTP call

### Phase 1: Add METAR (Historical, Easy)

```
IEM ASOS Archive → hourly METAR for KLAX (cloud ceiling, wind direction, temperature)
```

This gives you:
- Marine layer presence (cloud cover feature)
- Catalina Eddy proxy (wind direction feature)
- Burn-off timing
- Historical depth: 1998+ (way more than needed)

### Phase 2: Add Buoy SST (Historical, Moderate)

```
NDBC Archive → hourly WTMP for buoy 46025 or 46221
Open-Meteo Historical Forecast → surface_temperature at buoy coordinates
```

This gives you:
- SST initialization error feature
- Historical overlap: 2022+ for the comparison

### Phase 3: Forward Collection Only (Start Now, Test Later)

Set up a daily cron that logs:
- GEFS ensemble member temperatures for LAX (via Open-Meteo Ensemble API)
- Model-level pressure-height data for inversion calculation (via Open-Meteo)
- These cannot be easily backfilled — you must start collecting now
