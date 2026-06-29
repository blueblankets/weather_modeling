# 🔬 Deep Research: Weather Model Failure Modes as Features

## 1. Know Your Opponent: Who Is Pricing These Markets?

Before looking for model failures, we need to understand what the sophisticated participants are already doing.

### 1.1 The Market Participant Stack

| Tier | Tools | Likely Edge |
|------|-------|-------------|
| **Retail** | Apple Weather, AccuWeather, Google Weather | Anchored on single point forecast. No distribution thinking. |
| **Semi-pro** | wethr.net ensemble viewer, NWS point forecast | Can see model spread. May compute basic EV. |
| **Pro market makers** | Open-Meteo archived forecasts, GFS ensemble (GEFS 31 members), own post-processing code | Compute probability distributions from ensemble output. May run EMOS/BMA calibration. |
| **Institutional / quant** | Direct NOMADS model access, custom WRF runs, METAR/ASOS feeds | Could exploit physical model failures, sensor-level data. |

### 1.2 What wethr.net Provides (the semi-pro baseline)

wethr.net aggregates **16+ models**: GFS, HRRR, NAM, RAP, NBM, ECMWF IFS, ICON, GEM (GDPS/HRDPS), JMA (GSM/MSM), UK Met Office (Global/UKV), Météo-France (ARPEGE/AROME). Data sourced from Open-Meteo API.

**What this means for feature discovery:** Any feature that is simply "model X disagrees with model Y" is likely already visible to wethr.net users. The semi-pro baseline has multi-model spread information. Features need to go deeper than this.

### 1.3 What Pro Market Makers Likely Do

Based on Reddit discussions and trading community analysis:
- Use **GFS ensemble (GEFS) 31 members** to compute actual probability distributions
- Understand NWS settlement source specifics (station-level biases)
- Monitor METAR observations in real-time for intraday edge
- Use Kelly Criterion for sizing; prioritize maker orders for fee optimization
- Markets are described as getting "sharper" — easy edges are disappearing

> [!IMPORTANT]
> **Implication**: Simple model disagreement, forecast revision tracking, or "the market uses the wrong weather app" are NOT viable edges against this participant pool. They already do all of this. We need to find failures in the **physics** of the models themselves — failures that persist even when you ensemble-average across all models.

---

## 2. The Model Physics: Where ALL Models Fail Together

The key insight: if all 16+ models share a common physics failure, then ensembling them together (which is what wethr.net and pro MMs do) does NOT correct the error. You need to find **correlated model failures** — situations where the shared architecture of NWP models produces systematic bias that survives averaging.

### 2.1 The Cloud-Radiation Feedback Loop (HRRR's Primary Failure Mode)

**The physics:**
1. HRRR uses the MYNN (Mellor-Yamada-Nakanishi-Niino) PBL scheme
2. The MYNN scheme is a TKE-based local closure — it parameterizes turbulent mixing
3. When HRRR underestimates cloud fraction → it overestimates downward shortwave radiation → surface heats more → 2m temperature has **warm bias**

**Documented magnitude:**
- HRRR often produces cloud tops ~150m lower than satellite-observed reality
- Cloud fraction is systematically underestimated vs. satellite and buoy data
- The resulting **warm bias** is most pronounced during the warm season (Jun–Aug)
- Bias accumulates with forecast lead time: small at analysis time (data assimilation helps), significant by hour 18–24

**Why ensembling doesn't fix this:**
- GFS, NAM, ECMWF all use different PBL schemes (GFS uses EDMF, ECMWF uses hybrid eddy-diffusivity/mass-flux)
- BUT they all share a fundamental limitation: sub-grid cloud representation is parameterized, not resolved
- Marine stratocumulus along the Southern California coast is particularly hard because the cloud layer is thin (~200–500m), sits right at the inversion, and its persistence depends on a delicate balance of:
  - Radiative cooling at cloud top
  - Turbulent mixing from below
  - Large-scale subsidence from the Pacific High
- **All models struggle with this specific set of coupled processes**

**LAX relevance:** Marine stratocumulus IS the marine layer. When it persists, max temp drops 5–10°F below what clear-sky models predict. When it burns off earlier than expected, temps spike above forecasts.

### 2.2 Land Surface Model: The RUC LSM Soil Moisture Problem

**The physics:**
- HRRR uses the RUC (Rapid Update Cycle) Land Surface Model
- The RUC LSM has a **documented systematic wet bias in the western US** (overestimates soil moisture when absolute values are low, i.e., in semi-arid environments)
- This matters because soil moisture controls the **Bowen ratio** — the split between sensible heat (warming the air) and latent heat (evaporating water)
- In the western US including LAX: overestimated soil moisture → too much latent heat → **cold bias** in surface temps in some conditions
- Conversely, when the LSM is dry-biased (eastern US), you get warm bias from excess sensible heat

**Why this is subtle:**
- The RUC LSM is unique to HRRR. Other models use Noah-MP (GFS v16+) or their own LSMs
- But ALL land surface models struggle with the same fundamental problem: representing sub-grid heterogeneity in soil moisture, vegetation, and urban surfaces
- LAX airport sits in an urban/coastal environment — models treat this as a specific land-use type with simplified surface energy balance

**When this matters most:**
- After rain events (soil moisture initialization errors compound)
- During seasonal transitions (spring dry-down, fall first rains)
- When temperature is marginal (a 1–2°F LSM bias is the difference between bucket outcomes)

### 2.3 Sea Surface Temperature Initialization

**The physics:**
- Coastal temperature forecasts are **extremely sensitive** to SST because SST drives:
  - Sea breeze intensity (thermal contrast between land and ocean)
  - Marine layer thickness and persistence
  - Overnight minimum temperatures at coastal stations
- Models use SST from various products (OSTIA, RTG_SST, GHRSST) — these are observed, not modeled
- BUT these products have limitations:
  - They smooth out coastal upwelling features
  - Diurnal SST cycles are often poorly captured
  - Resolution may miss sharp gradients near the coast

**The exploitable pattern:**
- During California coastal **upwelling events** (common in spring/summer), actual SST drops rapidly at the coast
- If the SST product lags this drop → models initialize with SST too warm → weaker marine layer → **warm bias** in surface temp at LAX
- Conversely, during relaxation events when upwelling weakens, SST warms and the marine layer thins — but if the SST product is slow to update, models maintain too-strong marine layer → **cold bias**

**Data source for this feature:**
- Real-time buoy SST from NDBC buoy 46221 (Santa Monica Bay) or 46025
- Compare buoy SST vs. model-initialized SST
- The delta is a proxy for SST initialization error

### 2.4 The Catalina Eddy: A Regime Where ALL Models Fail

**The physics:**
- A mesoscale cyclonic circulation in the Southern California Bight
- Forms when northwesterly flow interacts with Point Conception and the Transverse Ranges
- Deepens the marine layer, pushes cool, moist air inland, triggers stratus/fog formation
- Effects: coastal temps can drop 5–15°F below what flow-following models predict

**Why models fail:**
- The eddy is 100–200 km in scale — right at the edge of what even HRRR (3km grid) can resolve
- Its formation depends on the **exact** strength and position of synoptic forcing — small upstream errors cascade
- GFS (13km at the time of this research) is too coarse to capture it
- Even HRRR often gets the timing and intensity wrong
- The eddy's interaction with complex coastal topography requires resolution the models don't have

**When it matters:**
- Late spring through early fall (May–September)
- Often triggered by an upper-level trough passing to the north
- Can persist for 1–3 days before dissipating

**Feature proxy:**
- 925mb or 850mb wind direction from GFS/HRRR at a point offshore Southern California
- If winds show cyclonic signature not well-resolved by the models → potential for Catalina Eddy → potential for cold surprise at LAX
- NWS LOX Area Forecast Discussions explicitly discuss Catalina Eddy predictions and model disagreement

### 2.5 Marine Layer Timing: The Burn-Off Problem

**The physics:**
- Even when models correctly predict marine layer presence, they often get the **timing of clearing ("burn-off")** wrong
- Burn-off depends on solar angle, cloud thickness, large-scale subsidence rate, and inland thermal contrast
- **Thicker cloud decks take longer to burn off** — but models underestimate thickness (see 2.1)

**Impact on daily max temperature:**
- The daily high at LAX depends critically on WHEN the marine layer clears:
  - Clears by 10 AM → sunny afternoon → max temp 75–80°F
  - Clears by 2 PM → limited solar heating → max temp 68–72°F
  - Never clears → max temp 62–66°F

**NWS reporting quirk:**
- The NWS Daily Climate Report (what Kalshi settles against) measures max temp over a specific 24-hour window
- **During Standard Time:** midnight to midnight LST
- **During Daylight Saving Time:** 1:00 AM to 1:00 AM local time
- This means the observation window shifts by 1 hour at DST transitions (March/November)
- Model forecasts typically target "daily maximum" without accounting for the exact observation window boundaries

> [!WARNING]
> **The DST transition quirk**: Right around March and November DST changes, the NWS reporting window shifts. If the hottest hour of the day falls near the boundary, the reported max temp could differ by 1–3°F from what a naive "daily max" forecast predicts. This is a micro-edge that most participants probably don't model, precisely because it only matters ~4 times per year (2 transitions × ~2 days of impact each).

---

## 3. The Universal Ensemble Problem: Under-Dispersion

### 3.1 What Under-Dispersion Means

All major ensemble systems (GEFS, ECMWF ENS, MOGREPS) share a fundamental flaw: **their spread is too narrow**. The observed temperature falls outside the ensemble range more often than it should.

This manifests as:
- U-shaped rank histograms (observations too frequently extreme relative to ensemble)
- Real σ > ensemble σ
- Probabilistic forecasts that are **overconfident**

### 3.2 Quantitative Scale

The literature consistently documents this, though specific numbers vary by region and season:
- Ensemble spread typically captures only **60–80%** of the true forecast uncertainty for 2m temperature
- Statistical post-processing (EMOS, BMA) can correct this — NBM does this operationally
- BUT post-processing is trained on historical biases, so it struggles during **regime transitions** or novel weather patterns

### 3.3 Why This Matters for Kalshi

If the market makers are deriving their probability distributions from raw or lightly-processed ensembles, their distributions are **too sharp**. This means:
- **Tail buckets (the open-ended "> X°" and "< Y°") are systematically underpriced**
- Center brackets are systematically overpriced
- This is the σ/z² signal from our earlier discussion

### 3.4 When Under-Dispersion Is Worst

Under-dispersion is NOT constant — it's worst during:
- Weather pattern transitions (frontal passages, marine layer onset/dissipation)
- Extreme events (heat waves, cold intrusions)
- Weak forcing days (high uncertainty in which regime will dominate)

These are precisely the days where the z² signal would be strongest.

---

## 4. Feature Taxonomy: What's Already Captured vs. What's Not

### Tier A: Almost Certainly Already Captured by Pro MMs

| Feature | Why it's captured |
|---------|-------------------|
| Multi-model spread (GFS vs HRRR vs ECMWF) | wethr.net makes this trivially visible |
| Raw forecast bias (model says 72, tends to verify at 70) | NBM post-processing exists specifically for this |
| Forecast revision direction | Easy to track; anyone watching the market sees this |
| Day-of-week / volume effects | Basic market microstructure; any quant trader models this |

### Tier B: Partially Captured — Edge May Exist At The Margins

| Feature | Why edge may remain |
|---------|-------------------|
| Marine layer presence (from METAR cloud ceiling) | Semi-pros know about marine layer, but may not quantify the *model error conditional on marine layer depth* |
| Ensemble under-dispersion (z² > 1) | MMs may use raw ensembles without adequate spread calibration — esp. on regime transition days |
| Santa Ana wind events | Well-known phenomenon, but model error *magnitude* during these events may be underpriced |
| Forecast timing (burn-off hour) | Models forecast "daily max" but the NWS reporting window matters; the gap is real but small |

### Tier C: Genuinely Non-Obvious — Where Deep Physics Knowledge Creates Edge

| Feature | Why it's likely NOT captured |
|---------|---------------------------|
| **SST initialization error** (buoy vs. model SST) | Requires monitoring NDBC buoy data and comparing to model input SST. Very few Kalshi participants do this. The causal chain (SST error → marine layer error → surface temp error) is multi-step. |
| **Cloud-radiation feedback conditional on inversion strength** | Even if you know HRRR has a warm bias, knowing *when* the bias activates (low inversion + thin stratus → HRRR misses clouds → excess radiation → warm bias) requires vertical profile analysis most participants don't perform. |
| **RUC LSM soil moisture state** | After rain events, the HRRR LSM's soil moisture initialization determines the Bowen ratio split. Post-rain forecast biases are systematic but time-varying — they depend on how many days since the last rain and the LSM's drainage rate, which has known errors. |
| **Catalina Eddy detection beyond model resolution** | When satellite imagery or local pressure gradient data shows eddy formation that models haven't captured, there's a brief (hours) window where the market price reflects a non-eddy scenario but reality is eddy-locked. |
| **The regime transition "whiplash"** | When weather switches between dominant marine layer and clear/offshore conditions within 24–48 hours, models exhibit maximum error because: (a) the LSM hasn't equilibrated, (b) SST products lag, (c) ensemble members disagree maximally. The market's confidence (low σ_k) doesn't reflect this elevated uncertainty. |
| **DST reporting window edge** | During DST transitions (~March/November), the NWS observation window shifts by 1 hour. If the daily temperature trajectory peaks near the boundary time, the reported max differs from what "daily max" models predict. Very few participants account for this. |

---

## 5. The Most Promising Research Directions

Based on the depth of documented model failures and the likelihood that market participants AREN'T already capturing them:

### Priority 1: Inversion Strength × Cloud Cover Interaction
- **Mechanism:** When the marine inversion is strong but thin (detectable from morning radiosonde at VBG or NKX), HRRR systematically underestimates stratus persistence → warm bias
- **Data needed:** Morning sounding data (06Z or 12Z) from nearest upper-air station, specifically inversion base height and strength (ΔT across inversion)
- **Why MMs miss this:** Requires processing raw vertical profile data, not just surface observations

### Priority 2: SST Initialization Error Signal
- **Mechanism:** When coastal buoy SST diverges from the SST product used by models, the marine layer forecast is wrong
- **Data needed:** NDBC buoy 46221/46025 SST vs. OSTIA or RTG_SST grid point value
- **Why MMs miss this:** Multi-step causal chain; buoy data is freely available but few traders think to compare it against model initialization

### Priority 3: Post-Rain LSM Bias Window
- **Mechanism:** After rain at LAX, the RUC LSM overestimates soil moisture → excess latent heat → cold bias in max temp for 2–5 days until model drainage catches up with reality
- **Data needed:** Precipitation occurrence (binary: rained in last 1/2/3/5 days) combined with Δμ analysis
- **Why MMs miss this:** The bias is time-varying and regime-dependent; it's not a static "HRRR is 1° cold" — it's "HRRR is 2° cold for ~3 days after rain, then reverts"

### Priority 4: Regime Transition Uncertainty Premium
- **Mechanism:** When multiple models show conflicting regime signals (some predict marine layer, some predict clearing), ensemble spread is high BUT the market may still be overconfident (under-dispersive ensemble)
- **Data needed:** Ensemble spread from GEFS + z² historical calibration for high-spread days
- **Why MMs miss this:** They see the spread but may not properly calibrate their probability distribution — relying on raw ensemble percentiles rather than properly inflated distributions

---

## 6. Data Sources for Tier C Features

| Feature | Data Source | API/Access | Cost |
|---------|-----------|------------|------|
| Morning inversion strength | University of Wyoming sounding archive | Free web scrape / `http://weather.uwyo.edu/upperair/sounding.html` | Free |
| NDBC buoy SST | NDBC real-time data | `https://www.ndbc.noaa.gov/data/realtime2/` | Free |
| Model-initialized SST | Open-Meteo or NOMADS (GFS/HRRR grib2 files) | Open-Meteo API or direct GRIB download | Free |
| Precipitation history at KLAX | ACIS API | `https://data.rcc-acis.org/StnData` (elems=pcpn) | Free |
| GEFS ensemble member spread | Open-Meteo Previous Runs API (Jan 2024+) or NOMADS | Open-Meteo or HTTPS | Free |
| METAR cloud ceiling | Aviation Weather Center | `https://aviationweather.gov/api/` | Free |
| NWS Area Forecast Discussion | NWS LOX | `https://api.weather.gov/products/types/AFD/locations/LOX` | Free |
| Archived model forecasts (HRRR/GFS) | Open-Meteo Historical Forecast API | REST API, 2021/2022+ | Free |

---

## 7. Key Academic References

1. **Fovell & Gallagher (2020)** — "Boundary layer and surface verification of HRRR v3." Documented HRRR wind speed biases inversely correlated with observed speeds; morning potential temperature profiles with excessively steep lapse rates. Biases small at analysis time but significant by 24h forecast.

2. **WFIP2/WFIP3 Field Campaigns** — Wind Forecast Improvement Projects providing lidar and buoy data specifically documenting HRRR boundary layer failures in coastal/marine environments.

3. **HRRR Cloud-Radiation Studies** — Multiple papers documenting the cloud fraction underestimation → shortwave overestimation → warm bias feedback loop, most pronounced during warm season.

4. **NBM v4.0 Cold Bias** — Documented operational issue where NBM TMAX forecasts were consistently below observed highs, especially when higher maximum temperatures were expected. NWS addressed through tuning in subsequent versions.

5. **Ensemble Spread Calibration Literature** — University of Washington mesoscale ensemble studies and NAEFS verification showing systematic under-dispersion. BMA and EMOS methods documented as corrections.

---

## 8. Honest Assessment: How Hard Is This?

> [!CAUTION]
> **Reality check:** The features in Tier C are genuinely non-obvious and backed by physical mechanisms. But they are also:
> - **Hard to operationalize** — requiring multiple heterogeneous data streams
> - **Noisy** — the effect sizes may be 1–3°F in specific conditions, which could be within the noise floor given ~400 data points
> - **Regime-dependent** — some features only matter during specific seasons (e.g., marine layer features are irrelevant in winter offshore flow events)
> - **Time-varying** — model updates (HRRR v4 → RRFS transition, NBM version updates) may change or eliminate specific biases
>
> The most realistic path to edge is identifying **1–2 features** with large, stable effect sizes and building a simple model around them, rather than trying to capture all failure modes simultaneously.
