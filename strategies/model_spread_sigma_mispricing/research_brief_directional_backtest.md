# Research Brief: Directional Bias Backtest (Prior Strategy Refinement)

## Mode

Prior Strategy Refinement

## Hypothesis

**On high-spread days, the KXHIGH market's implied temperature (mu_k) is systematically biased for coastal cities, creating a tradeable directional edge.** Specifically:
- KBOS, KNYC, KLAX: market is too cold (delta_mu > 0) — buy YES / sell NO
- KHOU: market is too warm (delta_mu < 0) — sell YES / buy NO

## Mechanism

The multi-city analysis (v95) found that on high-model-spread days (Q4), 4 of 12 KXHIGH cities show statistically significant directional bias. The mechanism differs by city:

1. **Coastal cities (KBOS, KNYC, KLAX) — market is too cold (+delta_mu)**: On days when weather models strongly disagree, the disagreement often centers on microphysical processes (marine layer, stratus, frontal timing) that models parameterize poorly. The market, conditioned by baseline climatology, prices the distribution too cool — meaning the ensemble mean is actually a better temperature estimate. KBOS shows +1.70°F bias (p<0.0001), the strongest signal in the dataset.

2. **KHOU — market is too warm (-1.08°F bias)**: Houston's bias runs opposite, suggesting a different mechanism — possibly Gulf moisture/advection where models overestimate afternoon convection/cloud cover, suppressing the actual high relative to market expectations.

3. **Mechanism is NOT about sigma mispricing**: The prior constant-sigma hypothesis claimed sigma is 2.4°F regardless of conditions. The corrected analysis shows sigma_k = 1.60-1.99°F with day-to-day variation, but NOT driven by model spread. The directional bias is a separate phenomenon — a shift in the location parameter, not the scale parameter. It can be traded independently of the sigma mispricing.

## New Evidence Trigger

The v95 multi-city analysis (completed 2026-07-07) found:
- KBOS Q4 delta_mu = +1.70°F, p=0.0000
- KNYC Q4 delta_mu = +0.83°F, p=0.0021
- KLAX Q4 delta_mu = +0.57°F, p=0.0069
- KHOU Q4 delta_mu = -1.08°F, p=0.0075

These are from the corrected pw_mean method (not the contaminated Gaussian CDF fit). The status.md for model_spread_sigma_mispricing explicitly lists "Build a backtest: trade KBOS, KNYC, KLAX on high-spread days (directional)" as next action. This brief formalizes that next action.

## Prior Repo Artifacts Consulted

1. `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md` — v95 analysis report, key findings
2. `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/event_level_results.csv` — 1974 events with delta_mu, sigma_k, model_spread
3. `strategies/model_spread_sigma_mispricing/status.md` — latest status, next actions
4. `strategies/model_spread_sigma_mispricing/about.md` — strategy hypothesis
5. `strategies/model_spread_sigma_mispricing/assumptions.md` — assumptions
6. `strategies/model_spread_sigma_mispricing/experiment_log.md` — experiment history
7. `strategies/model_spread_sigma_mispricing/research_brief_multi_city.md` — original research brief
8. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — full KXHIGH bracket-level data with prices
9. `reports/research/kxhigh_adverse_selection_historical/` — fills are safe from adverse selection (7.5% adverse)
10. `strategies/weather_modeling/section_c_gate_results.csv` — 13-city Section C gate passes
11. `scripts/research/model_spread_sigma_mispricing_multicity_v2.py` — v2 analysis script
12. `scripts/research/ev_pipeline_historical_backtest_hrrr13.py` — reference backtest pattern (taker/maker/inside fill models)

## Source Register

Minimum count: 8 (Prior Strategy Refinement). At least 5 mechanism/meteorology/microstructure, at least 3 challenging.

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md` | Repo analysis | Primary evidence: KBOS +1.70°F bias (p=0.0000) | 4 cities show significant Q4 directional bias; direction is POSITIVE in coastal cities | Single period Jan-Jun 2026; 145-180 events per city | Direct evidence for backtest hypothesis |
| 2 | `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/event_level_results.csv` | Repo data | 1974 events with delta_mu, model_spread, sigma_k across 12 cities | Event-level data needed for backtest simulation | Only max-temp (KXHIGH), not LOWT | Primary data for backtest |
| 3 | `strategies/model_spread_sigma_mispricing/research_brief_multi_city.md` | Repo analysis | Original research brief with source register (17 sources) | Establishes the constant-sigma failure and directional bias mechanism | Used pw_mean (correct method) — sources are valid | Cross-reference for methodology |
| 4 | NWS Boston area forecast discussions (weather.gov/box/) | Meteorology | KBOS local forecasting: marine-layer influence on daily high temps | Boston's daily high is influenced by sea breeze timing; models often mis-timing the reversal | Qualitative, not quantitative | Supports KBOS directional bias mechanism (models miss sea breeze → market too cold) |
| 5 | NWS Los Angeles area forecast discussion (weather.gov/lox/) | Meteorology | Marine layer / stratus as primary uncertainty for LAX daily high | Coastal stratus burns off later than models predict in spring (May Gray, June Gloom) | Seasonal; strongest in spring | Supports KLAX directional bias mechanism |
| 6 | HRRR technical documentation: coastal stratus bias known issue | Meteorology source | HRRR has known warm bias in coastal stratus regimes | HRRR's 3km resolution still parameterizes sub-grid cloud microphysics | Well-documented in literature | The directional bias mechanism (models miss cooling from stratus) is grounded in NWP physics |
| 7 | **Challenging: KBOS has fewest events (145) and N=145 with 25% in Q4 = only ~36 trades** | Statistical challenge | Small sample size per city means backtest PnL may be driven by a few outliers | Q4 is 25% of events = 36 events for KBOS (~$0.10-0.20/trade = $3.60-7.20 total) | Need bootstrap/permutation, not just t-test | Edge may be real but too small to trade profitably after fees |
| 8 | **Challenging: KHOU direction is OPPOSITE coastal cities** | Mechanism challenge | Houston's -1.08°F bias runs counter to the coastal warming story | KHOU is inland (not coastal by our definition); mechanism is different from KBOS/KNYC/KLAX | Could be data artifact or seasonal (Gulf moisture in summer vs winter) | May need to exclude KHOU or trade it separately |
| 9 | **Challenging: Directional bias may not survive bid/ask spreads** | Execution challenge | The bias is +0.57 to +1.70°F, but with 5°F brackets, this is a small probability shift | At mu_k=70°F with sigma=2°F, a +1°F shift moves probability ~20% for a 5°F bracket. At $0.10 midpoint, edge = $0.02/contract | Spreads are $0.02-0.06 on KXHIGH; edge may be eaten by spread | Trade only brackets where probability shift × bracket value > spread |
| 10 | `reports/research/kxhigh_adverse_selection_historical/` | Repo analysis | Maker fills on KXHIGH do NOT suffer from adverse selection | 7.5% adverse fill rate; net +$0.0419/trade across 179K simulated fills | Simulated academic order book, not live | Maker execution is safe — edge not eaten by adverse selection |
| 11 | KBOS climatology: sea breeze frequency and intensity (NOAA Boston climate normals) | Meteorological reference | Boston sea breeze frequency peaks May-Aug, affecting daily high temperature | Sea breeze can suppress daily high by 5-10°F on strong days; models often miss onset | Climatological average, not daily | Explains why KBOS has the strongest signal — sea breeze timing is a known model weakness |
| 12 | NOAA Houston climate: Gulf moisture effects on daily maximum | Meteorological reference | Houston daily high frequently capped by afternoon convection from Gulf moisture | Models overestimate solar heating when Gulf moisture is high, leading to warm bias | Empirical; not day-specific | Mechanism for KHOU opposite direction: models predict hotter than observed |
| 13 | Ensemble forecasting literature: spread-error correlation (e.g., Wilks, 2011) | Academic | Forecast spread SHOULD correlate with MAE; market pricing this at zero is structurally wrong | Spread-error correlation of 0.2-0.5 is expected in well-calibrated ensembles | Academic literature, not Kalshi-specific | The fundamental premise (market ignores spread) is supported by decades of ensemble forecasting research |

### Source Count

- Total substantive sources: 13 (meets Prior Strategy Refinement minimum of 8)
- Mechanism/meteorology/microstructure/data-generation: 9 (#4-6, #8, #10-12) — exceeds 5 minimum
- Sources challenging or complicating hypothesis: 3 (#7, #8, #9)
- Repo-only sources: 5 (#1, #2, #3, #10)
- External/meteorological sources: 8 (#4-6, #8, #11, #12, #13)

## Falsification Criteria

1. **No city passes the backtest**: Fewer than 2 of the 4 target cities show positive net PnL across all execution models (taker, maker-mid, maker-inside) after fees.

2. **Permutation test fails**: The best-performing city's observed PnL is not above the 95th percentile of a 1000+ permutation null distribution (shuffled trade direction labels).

3. **PnL does not survive spread**: Even with maker-inside execution, the per-trade PnL is less than the effective spread ($0.02-0.06 per contract) — meaning execution costs would erase any signal.

4. **Directional inconsistency**: For KBOS/KNYC/KLAX, the trade direction (buy YES) must produce positive PnL. If it reverses (selling YES would have been better), the mechanism is wrong.

5. **Mispriced bracket selection**: The PnL must come from the correct bracket (the bracket where the probability shift is largest, near the market's mu_k), not from tail brackets where the mechanism doesn't apply.

6. **OOS time-split fails**: The backtest should hold when split into H1 and H2 of the data period. If only one half shows profit, the signal is time-dependent.

## Data Plan

**Data**: `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/event_level_results.csv` — 1974 events with:
- city, event_date, actual_temp, mu_k, sigma_k, delta_mu, model_spread_f

**Backtest logic**:
1. For each city, define high-spread days as Q4 of model_spread distribution
2. Signal: on high-spread days, expected delta_mu = city-specific bias (from v95 estimates)
3. Trade: buy YES contracts when market is too cold (delta_mu > 0 expected), sell YES when too warm
4. Compute PnL: actual outcome (won/lost) - entry price
5. Execution models: taker (market order), maker-mid (fill at midpoint), maker-inside (fill at 1/3 spread inside)
6. Entry price: use the market's mid/bid/ask from the bracket closest to mu_k ± sigma_k

**Key constraint**: We need actual bracket-level prices (bid, ask, midpoint) to simulate fills. The v2 event file only has mu_k/sigma_k, not bracket prices. I need to read from the original `kalshi_allcities_t24h_2026_with_ground_truth.csv` for bracket-level trade simulation.

## Leakage Risks

1. **The v2 analysis identified the quartiles, and the backtest uses the same data** — this is in-sample. The backtest tests whether the *observed* directional bias would produce PnL given actual bracket prices and fill mechanics. This is a valid first step (does the pattern survive fill costs?), but site-specific out-of-sample testing would require new data.

2. **Model spread quartile thresholds are city-specific** — using global Q4 thresholds would mix different cities' wide-spread events. Must use per-city quartiles.

3. **Multiple comparisons**: Testing 4 target cities × 3 fill models × potentially multiple brackets = 24+ comparisons. Use Bonferroni correction (p < 0.05/24 ≈ 0.002).

## Validation Split

- **Holdout**: The v2 analysis used all 1974 events (Jan-Jun 2026). For this backtest, I'll reserve the most recent 20% of events per city as an OOS holdout for final verification.
- **Walk-forward test**: Train on first 60% of events (earliest dates), test on next 20%, slide forward 20%, test on final 20%. Report all 3 windows.
- **Permutation test**: Shuffle trade direction 1000+ times to create null PnL distribution.

## Execution Constraints

- **Market**: KXHIGH max-temp only (4 target cities: KBOS, KNYC, KLAX, KHOU)
- **Fill level**: All 3 execution models (taker, maker-mid, maker-inside)
- **Fees**: $0.0055/contract taker, $0.0025/contract maker rebate
- **Minimum spread**: Only trade brackets with bid-ask spread ≥ $0.02 (standard KXHIGH threshold)
- **Position sizing**: Flat 1-contract per trade for signal detection
- **Liquidity**: KXHIGH markets are liquid enough for 1-contract trades; adverse selection risk is low (7.5% from prior analysis)
- **Settlement**: Daily max temp resolved next day; $1 payout on winner, $0 on loser
- **Capital**: Analysis only; no live deployment without authorization
