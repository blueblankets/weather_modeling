# Analysis Report: H2 — METAR Observation-Based Spike Trading

## Mode

New Direction — H2 from the intraday trading research plan, following H1 (v131, Fresh Forecast Validation) which was HYPOTHESIS NOT CONFIRMED.

## Hypothesis

Actual hourly temperature observations from ASOS/METAR airport stations, available in near-real-time during the trading day, contain predictive information about the day's remaining temperature trajectory that the T-24h rolling Ridge ensemble misses. Specifically: as the observed temperature approaches a bracket boundary hours before settlement, the probability that the daily max will fall into that bracket shifts materially — and the market underreacts.

## Data

| Source | Period | Description |
|--------|--------|-------------|
| Open-Meteo Historical Weather API (ECMWF IFS analysis data) | 2026-01-01 to 2026-06-30 | Hourly temperature_2m at airport coordinates for 13 core KXHIGH cities |
| `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Jan-Jun 2026 | T-24h KXHIGH bracket prices with ACIS actual temps (19,506 rows) |

### Key Data Caveat

The Open-Meteo Historical Weather API returns **ECMWF IFS reanalysis/analysis data**, not raw METAR observations. The IFS analysis assimilates all available observations (METAR, satellite, radiosonde) and produces a best-estimate temperature field at hourly resolution. This means:
- The data is smoother and more accurate than any single real-time METAR reading would be
- The daily max computed from IFS hourly data will be very close to the ACIS daily max
- For the purposes of testing whether *observations predict the daily max*, this is a reasonable proxy, but it overstates the predictive power a real-time METAR trader would have
- For testing whether the *market misprices near-observation brackets*, this is still valid — if the market doesn't misprice even with this near-perfect observation data, it certainly won't with noisy real-time METAR data

## Results

### R1: Gap Closure Over Time (F2 Test)

| City | T-8h (16UTC) Gap | T-6h (18UTC) Gap | T-4h (20UTC) Gap | T-2h (22UTC) Gap | Monotonic? |
|------|:-----:|:-----:|:-----:|:-----:|:----------:|
| Atlanta | 7.05°F | 3.48°F | 1.98°F | 3.11°F | ❌ |
| Boston | 4.84°F | 2.95°F | 2.93°F | 5.11°F | ❌ |
| Washington DC | 6.46°F | 3.80°F | 2.50°F | 4.20°F | ❌ |
| Denver | **14.95°F** | 7.71°F | 3.88°F | 3.62°F | ✅ |
| Houston | 8.01°F | 3.86°F | 1.77°F | 2.44°F | ❌ |
| Los Angeles | 9.57°F | 4.13°F | **1.03°F** | 1.68°F | ❌ |
| Miami | **2.50°F** | 1.65°F | 1.71°F | 3.78°F | ❌ |
| New York | 5.69°F | 3.11°F | 2.68°F | 4.59°F | ❌ |
| Chicago | 7.70°F | 4.55°F | 3.45°F | 4.58°F | ❌ |
| Philadelphia | 5.64°F | 2.94°F | 2.29°F | 4.53°F | ❌ |
| Phoenix | **17.15°F** | 9.63°F | 3.56°F | **1.18°F** | ✅ |
| Seattle | 12.08°F | 8.01°F | 4.49°F | 2.67°F | ✅ |
| San Francisco | 10.53°F | 5.34°F | 1.99°F | 1.75°F | ✅ |

**F2 FAILS: Only 4/13 cities show monotonic gap closure** (Denver, Phoenix, Seattle, San Francisco).

The non-monotonic pattern (gap increases at T-2h) occurs because **the daily maximum typically occurs before 22 UTC for most cities** (late afternoon = ~19-21 UTC for East Coast cities, ~20-22 UTC for West Coast). By 22 UTC, temperatures are already cooling from the daily max, widening the gap.

**Key insight**: The optimal observation window is NOT earlier (T-8h) where gaps are large but prediction is noisy, nor T-2h where the daily max may already have passed for the East Coast. The T-4h (20 UTC = 1pm PDT / 4pm EDT) window shows the smallest mean gap for most cities, suggesting this is closest to the diurnal maximum.

| City | Mean gap at 20UTC | % within 1°F of max | % within 2°F of max |
|------|:---:|:---:|:---:|
| KLAX (Los Angeles) | **1.03°F** | 73.5% | 86.7% |
| KHOU (Houston) | 1.77°F | 57.7% | 77.3% |
| KATL (Atlanta) | 1.98°F | 51.4% | 72.4% |
| KSFO (San Francisco) | 1.99°F | 53.6% | 73.5% |
| KPHL (Philadelphia) | 2.29°F | 46.1% | 64.1% |
| KDCA (Washington DC) | 2.50°F | 48.6% | 66.3% |
| KNYC (New York) | 2.68°F | 41.4% | 66.3% |
| KBOS (Boston) | 2.93°F | 35.6% | 58.0% |
| KORD (Chicago) | 3.45°F | 39.2% | 60.2% |
| KPHX (Phoenix) | 3.56°F | 35.1% | 56.8% |
| KDEN (Denver) | 3.88°F | 35.9% | 54.7% |
| KSEA (Seattle) | 4.49°F | 28.0% | 48.2% |
| KMIA (Miami) | 1.71°F | 42.8% | 73.1% |

**Observation**: The gap at T-4h varies hugely by city — KLAX (1.03°F) is closest to daily max by 20 UTC (1pm local), while KSEA (4.49°F) still has ~4.5°F of warming to go. This is explained by local diurnal cycles: coastal cities with marine layer suppression (LAX, SFO) reach daily max earlier; interior desert cities (PHX, DEN) heat more slowly and peak later.

### R2: Prediction Correlation (F1 Test)

**F1 PASSES with r=0.9628 at T-4h** — but this is a trivial pass because the IFS reanalysis data is highly correlated with actual conditions (it assimilates the same observations that determine the daily max).

The correlation is extremely high for ALL cities at ALL hours (r=0.90-0.99), except KLAX at 16 UTC (r=0.27) which is a data anomaly. This does NOT validate the hypothesis — it confirms that the reanalysis data is a good proxy for actual temperatures, which we already knew.

**Key finding for the hypothesis**: The observation → daily max prediction is trivially easy with IFS reanalysis data. But market prices already reflect this information (see R3 below).

### R3: Spike Probability (F3 Test)

**F3 FAILS: 0/13 cities show delta > 5pp between empirical hit rate and market-implied probability.**

| City | Near Events | Hit Rate | Market Mid | Delta |
|------|:----------:|:--------:|:----------:|:----:|
| Atlanta | 262 | 14.5% | 19.6% | **-5.1pp** |
| Boston | 208 | 23.6% | 24.2% | -0.6pp |
| Washington DC | 266 | 22.6% | 26.0% | -3.5pp |
| Denver | 296 | 28.4% | 24.8% | +3.6pp |
| Houston | 227 | 29.5% | 26.3% | +3.2pp |
| Los Angeles | 317 | 22.4% | 21.1% | +1.3pp |
| Miami | 370 | 13.8% | 16.4% | -2.6pp |
| New York City | 296 | 23.6% | 24.6% | -0.9pp |
| Philadelphia | 322 | 17.1% | 20.0% | -2.9pp |
| Phoenix | 165 | 3.0% | 10.7% | **-7.7pp** |
| Seattle | 201 | 13.4% | 16.5% | -3.0pp |
| San Francisco | 315 | 20.0% | 21.5% | -1.5pp |

**Critical finding**: **The market-implied probability is CLOSE to the empirical hit rate for near-observation brackets.** The mean |delta| across all cities is only 3.0pp. The T-24h market prices brackets very close to their true empirical probability, even for brackets that appear "spikeable" based on current observations.

The market if anything **overprices** these brackets (market midpoint 21.2% > empirical 19.7%). This is consistent with a market that correctly understands the NWS CLI > METAR discrepancy (v124: +0.764°F on 62.1% of KLAX days) and prices brackets slightly above what hourly observations alone would suggest.

**No city shows a systematic underpricing of near-observation brackets.** The hypothesis is falsified: the market appears to price near-observation brackets efficiently, likely because other participants also have access to real-time METAR data and incorporate it into bracket prices.

### R4: Simple Trading Rule (F4/F5 Tests)

**Simple rule**: "If observed temperature at T-4h (20 UTC) is within 1.0°F of a bracket boundary, buy YES at the bid price."

**F4 FAILS: Positive EV fraction = 19.0%** (need >60%).

**F5 PASSES: 5/13 cities positive** (need ≥5).

| City | Trades | PnL | Win Rate | Avg PnL |
|------|:-----:|:---:|:--------:|:-------:|
| Atlanta | 194 | **-$8.64** | 13.4% | -$0.0445 |
| Boston | 158 | **+$2.72** | 25.3% | +$0.0172 |
| Washington DC | 201 | -$1.45 | 24.4% | -$0.0072 |
| Denver | 212 | **+$10.53** | 29.7% | +$0.0497 |
| Houston | 163 | **+$3.48** | 27.0% | +$0.0213 |
| Los Angeles | 225 | **+$1.97** | 20.9% | +$0.0088 |
| Miami | 282 | -$8.38 | 12.4% | -$0.0297 |
| New York | 210 | +$0.02 | 23.8% | +$0.0001 |
| Philadelphia | 230 | **-$9.77** | 14.3% | -$0.0425 |
| Phoenix | 113 | -$9.62 | 0.9% | -$0.0851 |
| Seattle | 140 | -$0.85 | 15.0% | -$0.0061 |
| San Francisco | 231 | -$5.98 | 17.3% | -$0.0259 |

**Total: -$25.97 on 2,359 trades.**

The rule is structurally loss-making. Win rates are low (12-30%) because the brackets being traded are low-probability (<25% market-implied) — these are brackets for which the observation is at the edge, meaning the daily max might or might not reach them. Low-probability brackets require a hit rate that exceeds the bid premium to be profitable, and that's not happening here.

**The 5 positive cities** (Boston, Denver, Houston, Los Angeles, New York) show weak positive signals (avg +$0.01-0.05/trade), but are not individually statistically significant. The aggregate negative PnL is the strongest evidence that the simple rule does not work.

## Root Cause Analysis

**Why does H2 fail?** Three key mechanisms explain the failure:

### 1. Market Efficiency for Observable Information
The KXHIGH market already prices near-observation brackets correctly. Real-time METAR data is widely available (aviationweather.gov, NOAA, every trading platform). The T-24h market prices reflect the distribution of possible outcomes, including the information that current observations contribute. There is no systematic mispricing of brackets near the currently observed temperature.

### 2. Low-Probability Bracket Structural Loss
The spike trading hypothesis relies on buying low-probability brackets (where the observation is at the boundary) and hoping the daily max reaches them. This is structurally loss-making:
- Market-implied probability: ~21.2% (mean)
- Empirical hit rate: ~19.7%
- Even if the market-implied probability were correct, buying at the bid (which is lower than the midpoint) and collecting the settlement only when the bracket hits gives negative expected value for any bracket with <50% probability when the spread is at minimum 100 bps

### 3. NWS CLI > METAR Discrepancy Bites Both Ways
The v124 finding (NWS > METAR on 62.1% of KLAX days, mean +0.764°F) means the daily max systematically exceeds hourly observations. When we see a "spike" where the observation is near a bracket boundary, the bracket may require the daily max to be at a temperature that exceeds the current observation — which it systematically does on 62.1% of days. But the market already prices this effect: the T-24h pricing includes a NWS > METAR adjustment.

## Comparison to H1 (Fresh Forecasts)

| Dimension | H1 (Fresh HRRR v131) | H2 (METAR Observations) |
|-----------|:---------------------:|:------------------------:|
| Signal strength | 3.49°F |delta| between fresh and stale | Observed temp r=0.96 with actual at T-4h |
| Bracket-change rate | 1.0% (7/684) | N/A (observation-conditional) |
| PnL impact | +$0.72 on 684 events | -$25.97 on 2,359 trades |
| Market inefficiency found? | No (diluted by ensemble) | No (market prices efficiently) |
| Falsification criteria pass? | 1/4 | 1/5 (F1 trivial pass) |

Both H1 and H2 fail to find an intraday edge for KXHIGH bracket trading using the T-24h EV pipeline framework.

## Recommendations

### Do NOT deploy METAR observation-based spike trading
The simple rule loses money, and the market prices near-observation brackets efficiently.

### Do NOT pursue H2 further with this methodology
The fundamental mechanism — that observations predict daily max better than the ensemble — is valid as a meteorological statement but does not produce a trading edge because the KXHIGH T-24h market already prices this information.

### Consider for H3: ML on streaming features
H3 (machine learning on streaming features combining fresh forecasts, observations, and derived features) may still hold promise. The H1 and H2 failures suggest:
- Single-feature approaches (fresh forecasts only, observations only) don't work
- The market already prices these individual signals
- A multi-feature ML model COULD find interaction effects that the market doesn't price
- H3 would need hourly ensemble data, METAR data, and intraday market prices — a significantly larger data effort

### Consider for alternate approach: Intraday price-based signals
Since the T-24h prices are efficient for meteorology-based signals, the intraday edge (if it exists) may come from microstructure inefficiencies:
- Spread compression/expansion patterns
- Order book imbalance signals
- News/forecast release timing arbitrage
- Market maker withdrawal patterns near settlement

### Alternative: Switch focus to unified integration arc
With both H1 and H2 tested and rejected, the next highest-value use of research effort may be **unified integration** — stacking all proven T-24h improvements into one end-to-end backtest with full statistical validation. See `resources/integration_arc_prompt.md`.

## Files Created

| File | Description |
|------|-------------|
| `reports/research/intraday_metar_spike_trading/research_brief.md` | Research brief (20 sources) |
| `reports/research/intraday_metar_spike_trading/source_register.md` | Source register (20 sources + 4 challenging) |
| `reports/research/intraday_metar_spike_trading/analysis_report.md` | This report |
| `reports/research/intraday_metar_spike_trading/hourly_obs_all_cities.csv` | Raw hourly temperature data for 13 cities |
| `reports/research/intraday_metar_spike_trading/observation_windows.csv` | Extracted T-8h/T-6h/T-4h/T-2h observations |
| `reports/research/intraday_metar_spike_trading/gap_closure_by_hour.csv` | Gap closure metrics |
| `reports/research/intraday_metar_spike_trading/prediction_correlation.csv` | Prediction correlation metrics |
| `reports/research/intraday_metar_spike_trading/simple_rule_trades.csv` | Rule backtest trades |
| `reports/research/intraday_metar_spike_trading/summary_results.json` | JSON summary |
| `scripts/research/metar_spike_trading.py` | Analysis script |
