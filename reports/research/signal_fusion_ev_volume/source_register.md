# Source Register: Cross-Signal Fusion — EV Pipeline + Pure-Market Bracket Selection

**Date**: 2026-07-08
**Mode**: New Direction
**Total sources**: 20 (meets 15 minimum)
**Mechanism/meteorology/microstructure sources**: 7 (exceeds 5 minimum)
**Sources challenging/complicating hypothesis**: 5 (exceeds 3 minimum)

## Category A: Prior Repo Artifacts (8 sources)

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

## Category B: Mechanism/Meteorology/Microstructure Sources (7 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | `resources/kalshi_weather_markets/full_text.md` | Market structure | Contract definitions and settlement timing | KXHIGH series settles on official NWS daily max; bracket boundaries at 0.5°F intervals | Settlement rules may change | Bracket structure is fixed; volume signal operates within these fixed boundaries |
| 10 | `resources/market_mechanics/rounding_and_settlement.md` | Market mechanics | Settlement to nearest 0.5°F | Kalshi rounds to nearest 0.5°F; floor/cap define bracket payoff range | Verified as of prior cycles | Bracket boundaries are a known fixed grid — volume signal works regardless |
| 11 | `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` | Adverse selection analysis | Maker fill quality | 7.5% adverse selection rate, +$0.0419/trade net PnL across 179K simulated attempts | Simulation, not live | Maker execution assumptions are valid for both strategies |
| 12 | `reports/research/model_spread_sigma_mispricing/analysis_report.md` | Research report | Spread-vs-market pricing interaction | Spread correlates with |delta_mu| (r=0.21 pooled) but not tradeable standalone | Failed as trading edge | Volume signal + spread may interact: high-spread days may have weaker volume signal |
| 13 | `resources/meteorology/full_text.md` | Meteorology | City-specific temperature regimes | Cities have distinct microclimates that affect both ensemble skill and market efficiency | Written before HRRR integration | Volume signal strength may vary by city microstructure, not just weather |
| 14 | `reports/research/ev_cdf_calibration/analysis_report.md` | Research report | CDF calibration quality for EV pipeline | N(mu, sigma) BSS = -0.211; EV ranking robust to sigma ±50% | Absolute probability calibration is poor | EV pipeline's bracket selection is robust even if probability calibration is weak |
| 15 | `resources/market_mechanics/model_schedule_and_timing.md` | Market mechanics | Timing of forecast updates and information flow | GFS: 4x daily, ECMWF: 2x daily, HRRR: hourly | Timestamps may have shifted | Volume signal operates on a 24-hour accumulation window; forecast updates may affect volume within that window |

## Category C: Challenging/Complicating Sources (5 sources)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 16 | `reports/research/ensemble_to_market_error_transfer/analysis_report.md` | Research report | Delta_mu prediction study | Ensemble errors persist for 1-3 days and are reflected in market mu_k with lag | Signal too small for standalone trading | If the market mu_k already reflects recent volume accumulation, volume and EV signals may NOT be orthogonal |
| 17 | This analysis (signal overlap computation) | Data analysis | NEED TO COMPUTE — unknown overlap between buy_highest_vol and EV pipeline selections | Unknown; this is the test | Must compute from data | If >50% overlap, hypothesis of orthogonality is falsified |
| 18 | Same-data bias | Methodology concern | Both strategies derive from the SAME T-24h market prices | Both use the same bid/ask/midpoint/volume columns | Identical data provenance | Not truly independent if both compute from the same snapshot; volume and midpoints are correlated |
| 19 | Volume as proxy for market efficiency | Market microstructure | Highest-volume bracket may be the one the market has correctly priced | If the market's mu_k is near the actual temp, the highest-volume bracket is the center bracket — which EV pipeline often rejects (negative EV) | Volume reflects liquidity, not necessarily smart money | High-volume center brackets may be NEITHER profitable for buy_highest_vol NOR selected by EV pipeline — conflict may be more common than agreement |
| 20 | `strategies/weather_modeling/status.md` | Strategy status | Current EV pipeline deployment status | Pipeline validated but not deployed; pending authorization | Deployment may change data availability | Fusion test is purely historical; live deployment considerations are separate |
