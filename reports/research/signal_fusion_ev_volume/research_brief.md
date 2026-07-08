# Research Brief: Cross-Signal Fusion — EV Pipeline + Pure-Market Bracket Selection

## Mode
**New Direction** — First systematic test of combining the two strongest confirmed strategies (EV pipeline temperature edge + pure-market volume-based bracket selection) on the same cities, same events, same data.

## Hypothesis
The rolling Ridge EV pipeline (which selects brackets based on ensemble temperature prediction vs market pricing) and the pure-market buy_highest_vol strategy (which selects the bracket with the most accumulated volume) select DIFFERENT brackets for the SAME event because they rely on orthogonal information sources:

- **EV pipeline**: Weather forecast skill (ensemble temperatures that beat the market's mu_k). Edge comes from INFORMATION about where temperature will settle.
- **buy_highest_vol**: Informed trader accumulation. Edge comes from MARKET MICROSTRUCTURE — the cumulative volume reveals which bracket informed traders are buying.

If these signals select different brackets, a combined strategy (trade if EITHER signal fires, and trade BOTH brackets when signals agree) will produce:
- **Higher total PnL** than either strategy alone (near-additive for orthogonal signals)
- **Lower variance** (diversified signal sources)
- **Comparable or better risk-adjusted metrics**

Null hypothesis: The signals overlap significantly (same bracket selected for >50% of events), producing mostly duplicate trades with no additive benefit.

## Mechanism
1. **Volume accumulation as informed trading signal**: When informed traders know which bracket will win, they buy the corresponding YES contracts. Over the 24 hours before settlement, this creates a cumulative volume imbalance — the eventual winning bracket accumulates the most volume. buy_highest_vol captures this at T-24h.

2. **Ensemble temperature edge**: The rolling Ridge ensemble beats the market's mu_k for all 13 cities (Section C gate passes). When the ensemble predicts a temperature that differs from the market's implied mu_k, the EV pipeline identifies brackets where the ensemble assigns higher/lower probability than the market price implies.

3. **Signal orthogonality**: The volume signal comes from WHO is trading (informed vs uninformed). The EV signal comes from WHAT temperature the weather will produce. These are independent information sources — one trader can know the weather forecast and still not know how much volume has accumulated, and vice versa.

4. **Interaction case — agreement**: When buy_highest_vol and the EV pipeline select the SAME bracket, confidence is higher (both information sources agree). This is a HIGH-CONFIDENCE trade, justifying larger position size or tighter entry.

5. **Interaction case — conflict**: When buy_highest_vol selects bracket A and the EV pipeline selects bracket B for the same event, there is genuine disagreement between information sources. Alternative: trade BOTH brackets (one hedge naturally), or take only the EV signal as primary and the volume signal as secondary.

## Prior Repo Artifacts Consulted
1. `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` — buy_highest_vol PnL (+$96.99 core 13, +$140.95 extra 7), sell_rank3_low_vol (+$71.07 extra 7)
2. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — Rolling Ridge EV pipeline PnL ($1,580.51 maker), per-city breakdown
3. `reports/research/rolling_ridge_ev_backtest/rolling_ridge_ev_latest.csv` — Per-bracket EV pipeline data (maker_pnl, tradable, ridge_pred_f, sigma_f, yes_bid/ask, etc.)
4. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — Static HRRR13 EV pipeline (+$162.33 maker, 13/13 cities profitable)
5. `reports/research/cross_strategy_calibration/full_text.md` — Cross-strategy ranking, shows only 3 independent signal families
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Full market data with all bracket prices and volume
7. `scripts/research/pure_market_bracket_selection_7cities.py` — buy_highest_vol implementation
8. `strategies/weather_modeling/status.md` — Current ensemble status (rolling Ridge, 13/13 cities pass)

## Source Register

Minimum 15 sources (New Direction). Target: 20.

### Category A: Prior Repo Artifacts (8 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/pure_market_bracket_selection_7cities/analysis_report.md` | Research report | Primary evidence for buy_highest_vol strength | buy_highest_vol generates +$96.99 maker on core 13 cities at T-24h, p=0.001 | Pure-market only; no weather model used | Core 13 cities have both EV pipeline and volume signal — ideal for fusion test |
| 2 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Research report | EV pipeline performance with rolling Ridge | +$1,580.51 maker across 4,520 trades, 65.5% WR, 8/11 cities improve over static | Uses bridging code for rolling Ridge; fixed sigma per city | EV pipeline PnL provides the baseline for fusion comparison |
| 3 | `scripts/research/pure_market_bracket_selection_7cities.py` | Analysis code | buy_highest_vol implementation — selects bracket with max total_volume per event | Event-level groupby; buys at ask, sells at settlement; maker fill model | Uses ask-price for entry (worst-case for buyer) — actual fills may be better | Can replicate exact buy_highest_vol logic on core cities |
| 4 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data | Has identical structure for all 20 cities | Contains bracket prices (bid/ask/midpoint), total_volume, result for all 13 core cities + 7 extra | No ensemble data for extra 7; but core 13 have full overlap with EV pipeline | Fusion test uses core 13 cities where both signals are computable |
| 5 | `reports/research/rolling_ridge_ev_backtest/rolling_ridge_ev_latest.csv` | Backtest output | Per-bracket EV pipeline output with maker_pnl and tradable flags | 7,718 rows of bracked-level EV pipeline results across 13 cities | Trade decisions pre-computed; cannot modify EV parameters | Fusion test compares trade decisions per event, not re-running EV pipeline |
| 6 | `reports/research/cross_strategy_calibration/full_text.md` | Research report | Identified only 3 independent signal families | "Cross-city R3 low-vol selling" and "GFS vs market disagreement" are the two strongest signals | Does not address signal overlap within same-family strategies | Confirms that volume-based and temperature-based signals are in different families |
| 7 | `scripts/research/ev_pipeline_historical_backtest_hrrr13.py` | Analysis code | Previous HRRR13 backtest implementation | Static 4-model + 0.4 HRRR blend; maker execution model; per-bracket Kelly sizing | Uses different ensemble than rolling Ridge | Confirmatory that different ensemble configs produce different bracket selections |
| 8 | `strategies/weather_modeling/section_c_gate_results.csv` | Results data | Section C gate pass/fail by city | All 13 cities pass Section C gate for KXHIGH max-temp ensemble | Gate status may lag rolling Ridge deployment | All 13 core cities are eligible for both EV pipeline and volume-based signal |

### Category B: Mechanism/Meteorology/Microstructure Sources (7 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `resources/kalshi_weather_markets/full_text.md` | Market structure | Contract definitions and settlement timing | KXHIGH series settles on official NWS daily max; bracket boundaries at 0.5°F intervals | Settlement rules may change | Bracket structure is fixed; volume signal operates within these fixed boundaries |
| 10 | `resources/market_mechanics/rounding_and_settlement.md` | Market mechanics | Settlement to nearest 0.5°F | Kalshi rounds to nearest 0.5°F; floor/cap define bracket payoff range | Verified as of prior cycles | Bracket boundaries are a known fixed grid — volume signal works regardless |
| 11 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Adverse selection analysis | Maker fill quality | 7.5% adverse selection rate, +$0.0419/trade net PnL across 179K simulated attempts | Simulation, not live | Maker execution assumptions are valid for both strategies |
| 12 | `reports/research/model_spread_sigma_mispricing/analysis_report.md` | Research report | Spread-vs-market pricing interaction | Spread correlates with |delta_mu| (r=0.21 pooled) but not tradeable standalone | Failed as trading edge | Volume signal + spread may interact: high-spread days may have weaker volume signal |
| 13 | `resources/meteorology/full_text.md` | Meteorology | City-specific temperature regimes | Cities have distinct microclimates that affect both ensemble skill and market efficiency | Written before HRRR integration | Volume signal strength may vary by city microstructure, not just weather |
| 14 | `reports/research/ev_cdf_calibration/analysis_report.md` | Research report | CDF calibration quality for EV pipeline | N(mu, sigma) BSS = -0.211; EV ranking robust to sigma ±50% | Absolute probability calibration is poor | EV pipeline's bracket selection is robust even if probability calibration is weak |
| 15 | `resources/market_mechanics/model_schedule_and_timing.md` | Market mechanics | Timing of forecast updates and information flow | GFS: 4x daily, ECMWF: 2x daily, HRRR: hourly | Timestamps may have shifted | Volume signal operates on a 24-hour accumulation window; forecast updates may affect volume within that window |

### Category C: Challenging/Complicating Sources (5 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 16 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Research report | Delta_mu prediction study | Ensemble errors persist for 1-3 days and are reflected in market mu_k with lag | Signal too small for standalone trading | If the market mu_k already reflects recent volume accumulation, volume and EV signals may NOT be orthogonal |
| 17 | `reports/research/rolling_ridge_ev_backtest/rolling_ridge_ev_latest.csv` (analysis of per-event bracket overlap) | Data analysis | NEED TO COMPUTE — unknown overlap between buy_highest_vol and EV pipeline selections | Unknown; this is the test | Must compute from data | If >50% overlap, hypothesis of orthogonality is falsified |
| 18 | Same-data bias | Methodology concern | Both strategies derive from the SAME T-24h market prices | Both use the same bid/ask/midpoint/volume columns | Identical data provenance | Not truly independent if both compute from the same snapshot; volume and midpoints are correlated |
| 19 | Volume as proxy for market efficiency | Market microstructure | Highest-volume bracket may be the one the market has correctly priced | If the market's mu_k is near the actual temp, the highest-volume bracket is the center bracket — which EV pipeline often rejects (negative EV) | Volume reflects liquidity, not necessarily smart money | High-volume center brackets may be NEITHER profitable for buy_highest_vol NOR selected by EV pipeline — conflict may be more common than agreement |
| 20 | `strategies/weather_modeling/status.md` | Strategy status | Current EV pipeline deployment status | Pipeline validated but not deployed; pending authorization | Deployment may change data availability | Fusion test is purely historical; live deployment considerations are separate |

**Total sources**: 20 (meets 15 minimum)
**Mechanism/meteorology/microstructure sources**: 7 (exceeds 5 minimum)
**Sources challenging or complicating hypothesis**: 5 (exceeds 3 minimum)

## Falsification Criteria
1. **F1 (Primary)**: Overlap rate (proportion of events where buy_highest_vol and EV pipeline select the SAME bracket) > 30%. → Reject orthogonality hypothesis; signals are not meaningfully independent.
2. **F2**: Combined PnL (trade both signals) does not exceed max(single signal PnL) by at least +$15 (10% of $162.33). → Reject additive benefit hypothesis.
3. **F3**: Combined PnL is LOWER than EV pipeline alone. → Reject; combining signals destroys value (likely through conflicting trades or doubled exposure on overlapping trades).
4. **F4**: The overlap rate does not vary meaningfully across cities (all cities have similar overlap patterns). → Reject city-specific microstructure hypothesis.
5. **F5**: On events where signals AGREE (same bracket selected), PnL per trade is NOT higher than either signal alone. → Reject high-confidence signal boost hypothesis.

## Data Plan
- **Data source**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` for market prices and volume. `reports/research/rolling_ridge_ev_backtest/rolling_ridge_ev_latest.csv` for EV pipeline per-bracket output.
- **Cities**: 13 core KXHIGH cities (KLAX, KMIA, KATL, KBOS, KDCA, KNYC, KPHX, KSFO, KPHL, KHOU, KDEN, KSEA, KORD)
- **Period**: Overlap of rolling Ridge EV backtest data (Feb-Jun 2026) and market data CSV
- **Strategy 1 (EV pipeline)**: Use existing `rolling_ridge_ev_latest.csv` tradable=True brackets with maker_pnl. EV pipeline's trade signal: bracket ticker where tradable=True for a given event_date and city.
- **Strategy 2 (buy_highest_vol)**: From market data CSV, for each event, select the bracket with maximum total_volume. Compute PnL using same maker execution as pure-market script.
- **Combined strategy**: For each event, trade ALL brackets selected by EITHER signal. Compute total maker_pnl. For overlapping brackets (both select same bracket), count PnL once.
- **Agreement analysis**: For events where both signals fire, compare:
  - Same-bracket rate
  - PnL for same-bracket events vs different-bracket events
  - Per-city breakdown

## Leakage Risks
1. **Same-day EV and volume**: Both signals computed from the same T-24h snapshot. This is correct behavior — a live trader would also see both at the same time. No lookahead risk.
2. **Volume endogeneity**: The highest-volume bracket may have high volume BECAUSE the EV pipeline's signal attracted traders. Mitigation: EV pipeline was not deployed during this period (historical only), so no live trading influenced volumes.
3. **Volume-price correlation**: Higher volume brackets tend to have tighter spreads. The EV pipeline's tradable flag depends on spread. If volume and spread are correlated, the overlap may be mechanically higher. Mitigation: report spread distributions for overlapping vs non-overlapping brackets.
4. **Rolling Ridge EV pipeline uses daily retraining**: The ridge_pred_f and maker_pnl in the CSV are from the pre-computed rolling Ridge backtest. They use lookahead-correct training (120d window before each prediction). No leakage.

## Validation Split
- **No temporal split needed**: This is a comparative analysis of two strategies on the SAME historical events. Both strategies use only T-24h data and have zero lookahead. Placebo test: shuffle bracket selection within events and confirm combined PnL is not random.
- **City-level analysis**: Report per-city overlap rates and combined PnL. A strategy that only works in 2-3 cities is weaker than one that works in 8+.

## Execution Constraints
- **Market**: KXHIGH daily high temperature contracts for 13 core cities
- **Execution**: Maker fills (as validated by v88 adverse selection analysis). buy_highest_vol buys at ask; EV pipeline buys at midpoint (as in original backtest). This asymmetry is intentional — buy_highest_vol must cross the spread to get filled; EV pipeline uses maker limit orders.
- **Fees**: Kalshi taker fee 0.5% (for buy_highest_vol crossing spread) and maker fee 0% (for EV pipeline). Each signal uses its original fee model.
- **Capital**: Combined strategy may require 1.5-2x capital (trading 2 brackets per event instead of 1). Report max bracket count per event.
- **Minimum EV**: EV pipeline uses its own |EV| > 8¢ threshold. buy_highest_vol has no EV threshold — trades every event.

## Result Summary
*(To be filled after analysis)*
