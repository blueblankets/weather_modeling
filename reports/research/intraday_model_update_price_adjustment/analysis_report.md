# Analysis Report: Intraday Model-Update Price Adjustment

**Mode**: New Direction
**Hypothesis**: When a fresh NWP model run (HRRR hourly, GFS 4x daily) produces a temperature forecast for the target day's daily max that differs materially from the previous run, the market underreacts — bracket prices adjust slowly over the next 30-120 minutes, creating tradeable opportunities.

**Status**: **HYPOTHESIS FALSIFIED** — Both Phase 1 and Phase 2 reject the hypothesis with high confidence.

---

## Phase 1: Ensemble Hourly Data (GFS/ICON Seamless)

**Method**: Using the hourly ensemble data embedded in the 1-min merged KXHIGH data. Tested whether hourly changes in `ensemble_mean_f` correlate with forward midpoint deltas in bracket prices. GFS update windows (hours 4, 10, 16, 22 UTC) were event-studied for pre/post price changes.

**Results**:
| Metric | Value |
|--------|-------|
| Cities tested | 6/13 (with matching merged data) |
| Mean Pearson r (model delta vs price delta) | **0.0014** |
| Cities with significant correlation | **0/6** |
| Mean direction match rate | **0.331** (below 0.5 = anti-correlated) |
| C1: Pre vs post GFS update price change | 1/6 cities marginal (KLAX p=0.044) |

**Interpretation**: The ensemble hourly data tracks the diurnal temperature cycle (GFS seamless evolves through the day), but bracket prices do not follow model deltas. In fact, prices tend to move opposite to model deltas (match rate 0.33), suggesting mean-reversion rather than momentum.

---

## Phase 2: HRRR Daily-Max Fresh Forecast

**Method**: Used the HRRR backfill data (`canonical_snapshots.csv`, 12,454 filtered rows, 13 core cities, Apr 2 - May 29 2026). For each HRRR init time where the `daily_max_temp_f_for_target_date` changed by >0.5°F from the previous run, we tracked the specific bracket prices in the 1-min merged data at 15/30/60 min intervals after the init time.

**Results**:
| Metric | Value |
|--------|-------|
| Cities tested | 13/13 core cities |
| Total aligned events | 12,454 (8,529 with >0.5°F delta) |
| Overall direction match rate | **0.4177** |
| Overall Pearson r | **-0.0039** (p=0.664) |
| Cities with significant direction match | **0/13** |
| Pooled binomial test | **5139/12302 matches, p=1.0000** |
| Regression R² | **~0.0000 for all cities** |
| HRRR delta magnitude >5°F | 721 events, still no price response |

**Key finding**: The HRRR daily_max changes by a mean 3.37°F between consecutive runs. 32.2% exceed 1°F, 22.9% exceed 2°F. These are large, tradeable signals — yet the market shows ZERO systematic price response. Prices are more likely to move AGAINST the HRRR delta (41.8% match) than with it.

### Stratified by HRRR delta magnitude (pooled across cities):

| HRRR Delta | N events | Direction match | Mean price delta |
|------------|----------|----------------|------------------|
| 0-1°F | 4,923 | 0.448 | +0.00040 |
| 1-2°F | 4,119 | 0.410 | +0.00023 |
| 2-5°F | 2,389 | 0.394 | +0.00054 |
| 5-10°F | 546 | 0.363 | -0.00021 |
| 10°F+ | 175 | 0.391 | -0.00033 |

Even the largest forecast deltas (>10°F) produce no systematic price response. The direction match rate actually DECREASES with larger HRRR deltas, suggesting these large changes are either:
- Known/expected by the market (priced in before the HRRR run)
- Noise that the market correctly ignores

---

## Falsification Criteria Check

| Criterion | Result | Detail |
|-----------|--------|--------|
| C1: Price adjustment post-model-update | **FAIL** | No significant price change in 0/13 cities |
| C2: Correlation model delta vs price delta | **FAIL** | r=-0.004, antisignificant |
| C3: Tradeable PnL from model-update signal | **FAIL** | Zero basis for a strategy |
| C4: City generality | **FAIL** | 0/13 cities show any effect |
| C5: Placebo (would fail by construction) | N/A | Signal doesn't exist |

---

## Root Cause Analysis

**Why does the hypothesis fail?**

1. **The market prices already reflect HRRR information through cheaper, universally-available channels.** HRRR data is freely available from NWS/NCEP. If HRRR predicts a 5°F higher daily max, any participant can load this data at zero cost. The market has already adjusted before the retail-snapshot delay.

2. **GFS/ICON/ECMWF are the primary models the market follows.** HRRR is higher resolution but shorter range (<48h). The existing T-24h EV pipeline uses GFS+ICON+ECMWF. These lower-resolution models may be the market's "mental model" of temperature, and HRRR deviations are correctly ignored as overfitting/overconfidence of a short-range model.

3. **Bracket prices are discrete, not continuous.** A 3°F shift in predicted daily max may or may not change the probability of crossing a specific bracket threshold. If the bracket is at 100°F and the HRRR shifts from 85°F to 88°F, the bracket YES price should barely move (still ~0% probability). The EV pipeline already addresses this with its CDF-based p_hit calculation — but the market's pricing may already reflect the true odds.

4. **Price discovery is trade-flow driven, not model-driven.** The KXHIGH market is retail-dominated. Orders are placed by humans reacting to their local weather forecast (what they see on their phone's weather app, which uses GFS/ICON, not HRRR), not by algorithms monitoring model update feeds. The price moves when trades happen, not when model data refreshes.

5. **The diurnal cycle dominates model signals.** The ensemble mean evolves to track the actual temperature through the day. GFS seamless at hour 0 predicts the entire day's temperature curve; by hour 8, the prediction incorporates that the morning temperature has been observed. This is not a "fresh forecast" — it's the same model run, anchored to the day's actual progression. Prices already move with observations, not forecasts.

---

## Implications

1. **Fresh model forecasts (GFS, HRRR, ICON) do NOT create systematic, tradeable intraday price adjustments.** The market either prices them too quickly (opportunity window < 1 minute) or correctly ignores them as non-new-informative.

2. **This closes an entire class of intraday hypotheses**: any strategy based on "wait for fresh model data, then trade the stale bracket price" is likely to fail.

3. **The remaining untested intraday directions are**:
   - **True sub-hourly ASOS observations** (1-5 min actual temp data, not hourly IFS proxy) — H2 was tested with wrong data and should be revisited with proper ASOS data from IEM
   - **Settlement-time convergence trading** — as settlement approaches, do bracket prices converge to the expected value? Are there systematic biases in the final hour?
   - **Cross-bracket arbitrage** — when model forecasts shift, do neighboring bracket prices adjust at different rates, creating relative-value opportunities?
   - **Real-temperature observation lag** — does the market lag actual temperature observations by more than 10 minutes, creating a brief window?

4. **The T-24h EV pipeline remains the only validated mechanism.** Any intraday extension must use a fundamentally different signal type (observations, not forecasts) or a fundamentally different strategy type (cross-sectional, not single-bracket).

---

## Files Produced

- `scripts/research/intraday_model_update_price_adjustment.py` — Phase 1 analysis (ensemble hourly deltas)
- `scripts/research/intraday_model_update_hhrr_analysis.py` — Phase 2 analysis (HRRR daily-max deltas)
- `reports/research/intraday_model_update_price_adjustment/research_brief.md` — Research brief (20 sources)
- `reports/research/intraday_model_update_price_adjustment/source_register.md` — Source register (20 sources)
- `reports/research/intraday_model_update_price_adjustment/phase1_event_study_results.csv` — Phase 1 by city
- `reports/research/intraday_model_update_price_adjustment/phase1_block_test_results.csv` — Phase 1 block tests
- `reports/research/intraday_model_update_price_adjustment/phase1_summary_results.json` — Phase 1 summary
- `reports/research/intraday_model_update_price_adjustment/phase2_hhrr_aligned_events.csv` — Phase 2 combined events
- `reports/research/intraday_model_update_price_adjustment/phase2_summary_results.json` — Phase 2 summary
- `reports/research/intraday_model_update_price_adjustment/analysis_report.md` — This report

## Next Actions

1. **Add to Do Not Revisit**: "Intraday fresh-forecast price adjustment (model-update underreaction)" — HYPOTHESIS FALSIFIED in both ensemble hourly and HRRR daily-max tests. The market does not systematically underreact to fresh model forecasts.

2. **Consider revisiting H2 (METAR spike trading)** with proper 1-5 minute ASOS/IEM data. The intraday research doc explicitly flags that H2 was tested with the wrong data (hourly IFS reanalysis) and should be re-tested with genuine sub-hourly observations.

3. **Consider settlement-time convergence analysis** — does the bracket's price approach its expected value systematically in the final 1-2 hours before settlement? If there's a consistent mispricing pattern, this could be traded without relying on model data.
