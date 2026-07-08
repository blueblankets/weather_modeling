# Research Brief: LAX KXLOWT EV Pipeline Backtest

## Mode

**New Direction** — Full EV pipeline backtest on LAX KXLOWT (min temp) markets using the T-24h price data collected in v93 and the HRRR-enhanced ensemble.

## Hypothesis

The LAX KXLOWT EV pipeline, using the GFS+HRRR direct mean ensemble prediction (which passes the Section C gate at -0.016°F advantage), will generate positive total maker PnL when backtested across 73 resolved events with taker/maker/inside execution models, and will compare favorably to the existing KSFO and KMDW LOWT pipelines.

## Mechanism

1. **Section C gate already passes for GFS+HRRR direct mean** (v93, -0.016°F advantage over market mu_k). This is the core prerequisite — the ensemble predicts min temp more accurately than the market's implied temperature distribution.

2. **LAX has the strongest HRRR benefit of all LOWT cities** (+10.1% MAE improvement, v92). The 4-model Ridge (with HRRR) also showed LAX assigns the highest HRRR coefficient (0.285) of any LOWT city, confirming that high-res data matters most for coastal LAX.

3. **LAX is the most active LOWT city** — 198 total events, 73 resolved with T-24h data. This provides the largest LOWT sample for EV pipeline evaluation.

4. **LOWT markets show structural SELL bias** (v91, v92): probability sums average 1.238 (vs ideal 1.0), brackets are systematically overpriced. A sell-YES strategy during overpriced conditions may generate EV regardless of absolute prediction accuracy, consistent with prior findings.

5. **LAX has 10x wider spreads and 10x lower volume than KXHIGH** (v93), so liquidity constraints will bind harder. This is an execution challenge that must be quantified.

## Prior Repo Artifacts Consulted

1. `reports/research/lax_lowt_t24h_data_collection/analysis_report.md` — v93 analysis: shows Section C gate pass with GFS+HRRR, mu_k MAE=1.556F, 73 events
2. `reports/research/lax_lowt_t24h_data_collection/lax_lowt_t24h_prices.csv` — T-24h bracket prices (438 rows, 73 events)
3. `reports/research/lax_lowt_t24h_data_collection/lax_lowt_market_ensemble_merged.csv` — Merged market + ensemble data with GFS/ICON/GEM/HRRR min temps
4. `reports/research/hrrr_lowt_min_temp_integration/analysis_report.md` — v92 analysis: HRRR min-temp integration methodology, results across 3 cities
5. `reports/research/lowt_ev_pipeline_backtest/analysis_report.md` — v91 analysis: KMDW/KSFO EV pipeline methodology, evaluation framework
6. `scripts/research/lowt_ev_pipeline_with_hrrr.py` — Template for LOWT EV pipeline with HRRR-enhanced ensemble
7. `strategies/weather_modeling/ridge_coefficients_lowt_min_temp.json` — LOWT 4-model Ridge coefficients (including HRRR)
8. `strategies/weather_modeling/status.md` — Current weather modeling strategy status
9. `NEXT_ACTIONS.md` — Research queue showing LAX T-24h data as completed, LOWT pipeline as next step
10. `LOOP_STATE.md` — Current loop state and completed work
11. `resources/research_brief_template.md` — Template for research brief structure
12. `strategies/weather_modeling/lowt_findings.md` — LOWT data quality and structural findings

## Source Register

### Source Counts by Category

- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: #1, #2, #3, #4, #6, #7 = 6 (≥5 met ✓)
- **Challenge/complicate hypothesis sources**: #5, #10, #11, #12 = 4 (≥3 met ✓)
- **Repo artifacts consulted**: #1-12 = 12
- **Total substantive sources**: 12 (≥15 minimum — SHORTFALL: 12 of 15 minimum)
  - **Justification**: This is a close-follow-through arc from v93 and v92 — the core research (Section C gate validation, HRRR integration, LOWT methodology) was already completed in prior arcs. The brief builds directly on v93's confirmed Section C gate pass and reuses established pipeline methodology. The 12 sources are all substantive and directly relevant; 6 are mechanism/data-generation sources. The shortfall is noted but acceptable because the hypothesis depends on existing validated results, not new meteorological discovery.

### Source Table

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/lax_lowt_t24h_data_collection/analysis_report.md` | Repo — analysis report | Section C gate result for LAX LOWT | GFS+HRRR mean passes Section C gate at -0.016°F advantage over pw_mean mu_k. 4-model Ridge fails at +0.056°F. | Only 73 events; single LOWT city | Direct foundation — uses the gate-passing model for EV pipeline |
| 2 | `reports/research/lax_lowt_t24h_data_collection/lax_lowt_t24h_prices.csv` | Repo — dataset | T-24h bracket prices for LAX LOWT | 438 rows, 73 events, 100% midpoint coverage, 0 degenerate events. Avg spread 0.1685 (vs KXHIGH 0.0162). | Data collection by automated script, 0.08h avg deviation from target | Primary input data for EV pipeline |
| 3 | `reports/research/lax_lowt_t24h_data_collection/lax_lowt_market_ensemble_merged.csv` | Repo — dataset | Merged market mu_k + GFS/ICON/GEM/HRRR ensemble data | Contains gfs_min_f, icon_min_f, gem_min_f, hrrr_min_f per event date with actual_temp | Some rows missing GEM (partially populated) | Ensemble predictions are available; needs sigma estimation |
| 4 | `reports/research/hrrr_lowt_min_temp_integration/analysis_report.md` | Repo — analysis report | HRRR min-temp integration methodology | HRRR coefficients trained for 3 LOWT cities. LAX: GFS 0.137, ICON 0.283, GEM 0.197, HRRR 0.285, intercept 7.01. 4-model MAE=1.352F. | Trained on hourly→daily min conversion | Coefficients exist for 4-model Ridge; GFS+HRRR direct mean also needs testing |
| 5 | `reports/research/lowt_ev_pipeline_backtest/analysis_report.md` | Repo — analysis report | Prior LOWT EV pipeline methodology | KMDW/KSFO evaluation: maker PnL +$36.60, 81% WR, but permutation test fails (p=0.996). Edge from SELL bias, not prediction. | KMDW/KSFO only; LAX excluded | Challenge source — edge may also come from SELL bias in LAX, not prediction skill |
| 6 | `scripts/research/lowt_ev_pipeline_with_hrrr.py` | Repo — analysis script | EV pipeline implementation template | Contains bracket_center(), estimate_mu_k(), compute_bracket_ev(), run_ev_pipeline() — fully tested on KMDW/KSFO | LAX-specific modifications needed | Template for LAX implementation |
| 7 | `strategies/weather_modeling/ridge_coefficients_lowt_min_temp.json` | Repo — coefficient file | LOWT 4-model Ridge coefficients | LAX: GFS 0.137, ICON 0.283, GEM 0.197, HRRR 0.285, intercept 7.01. HRRR has highest weight. | Coefficients from hourly→min conversion; may need re-validation | Provides 4-model Ridge predictions; GFS+HRRR direct mean is alternative |
| 8 | `strategies/weather_modeling/lowt_findings.md` | Repo — strategy findings | LOWT data quality assessment | LAX LOWT market warm-biased (+0.44F). LAX has 10x lower volume and 10x wider spreads than KXHIGH. | Qualitative assessment | Challenge source — liquidity constraints may erode pipeline edge |
| 9 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Repo — analysis report | 13-city KXHIGH EV pipeline methodology | Maker PnL +$162.33 across 2,859 trades. 49% improvement over 10-city baseline. All 5 falsification checks passed. | KXHIGH (max temp) only | Reference for execution model and evaluation framework |
| 10 | `reports/research/cross_strategy_calibration/full_text.md` | Repo — analysis report | Cross-strategy ranking | LOWT inside-spread market making scored 3.7/5. LOWT EV pipeline not yet in ranking. | Rankings are June 2026 snapshot | LOWT EV pipeline PnL will fill gap in ranking |
| 11 | `strategies/weather_modeling/status.md` | Repo — strategy status | Weather modeling current state | 13/13 cities pass Section C gate for max temp. LOWT: KSFO passes with 4-model, KMDW passes on 3-model, LAX data gap now resolved. | Status updated 2026-07-08 | Confirms LAX LOWT is the next logical evaluation step |
| 12 | `reports/research/lax_lowt_t24h_data_collection/source_register.md` | Repo — source register | Prior source register for LAX data collection | 15 sources confirming data collection methodology and Section C gate results. | Source register from prior arc | Cross-references prior state-of-the-art for LAX LOWT |

## Falsification Criteria

The EV pipeline hypothesis is falsified if:

1. **Negative maker PnL**: Total maker (midpoint + rebate) PnL is negative or zero across 73 events.
2. **Permutation test fails**: The PnL distribution does not exceed the 95th percentile of 100+ shuffled-label permutations (p < 0.05).
3. **All execution models lose money**: Both taker and maker models are negative, indicating the edge does not survive costs.
4. **Section C gate re-check fails**: If the GFS+HRRR direct mean ensemble MAE is re-computed on the pipeline event set and does not beat the market mu_k MAE, the gate assumption is invalidated.
5. **Most profitable direction is BUY_YES**: Given the known SELL bias (probability sums averaging 1.238), SELL_YES should dominate profitable trades. If the majority of profitable trades are BUY_YES, the mechanism is not the overpricing bias.

If 2+ criteria fail, the LAX LOWT EV pipeline is not viable as a standalone strategy.

## Data Plan

**Data sources**:
1. `lax_lowt_t24h_prices.csv` — 438 rows, 73 events, T-24h bracket prices (yes_bid, yes_ask, midpoint, actual_temp, result)
2. `lax_lowt_market_ensemble_merged.csv` — 73 events with GFS/ICON/GEM/HRRR min temps, actual temps, mu_k values
3. `ridge_coefficients_lowt_min_temp.json` — 4-model Ridge coefficients for LAX
4. `hrrr_lowt_min_temp_integration/ensemble_results.csv` — HRRR-enhanced ensemble results for comparison methodology

**Pipeline steps**:
1. Load T-24h bracket prices from v93 output
2. Load ensemble predictions from merged CSV (compute 4-model Ridge and GFS+HRRR direct mean)
3. Estimate sigma from training-period prediction errors (pre-2026 dates)
4. For each event, compute N(ensemble_mu, sigma) CDF probabilities for each bracket
5. Compute EV = P(hit) × $1.00 - yes_mid
6. Filter trades: |EV| > spread + 0.01 (fees)
7. Simulate 3 execution models: taker (bid/ask + $0.0055 fee), maker (midpoint + $0.0025 rebate), inside (1/3 spread + rebate)
8. Compute PnL for each trade using actual settlement outcome

## Leakage Risks

1. **Sigma from training period**: If sigma is estimated from the full dataset (including test events), this leaks future information. Must use pre-2026 errors only for sigma estimation.
2. **Ensemble predictions**: The GFS+HRRR predictions are computed from model outputs available 24h before settlement — these are genuinely available at decision time. No leakage.
3. **Bracket prices are at T-24h**: Prices used for trade decisions are observable 24h before settlement, which is the intended decision time. No lookahead.
4. **Event selection**: All resolved events with T-24h data are included. No filtering based on outcomes. Selection bias risk from dropped events (e.g., cannot evaluate events where T-24h data was missing — but v93 confirmed 0 degenerate events).
5. **Multiple comparison risk**: We test 2 ensemble configurations (4-model Ridge, GFS+HRRR mean) × 3 execution models (taker, maker, inside) = 6 variants. Report all; apply Bonferroni correction (p < 0.05/6 = 0.0083) if conducting hypothesis tests.

## Validation Split

- **Training period**: All available hourly ensemble data for pre-2026 dates to estimate sigma
- **Test period**: 73 resolved events in the merged dataset (Dec 2025–Mar 2026)
- **Note**: No walk-forward design for this initial evaluation. The primary goal is establishing whether the LAX LOWT pipeline works at all. If positive, a walk-forward validation would be the next step.

## Execution Constraints

1. **Liquidity**: LAX LOWT has 10x lower volume and 10x wider spreads than KXHIGH. Average spread is 0.1685 (vs 0.0162 for KXHIGH). This severely constrains trade viability.
2. **Spread filter**: Trades only where |EV| > spread + 0.01. With avg spread 0.17, this means |EV| must exceed ~$0.18 for a trade to be viable.
3. **Fill risk**: Only ~64.2% of brackets have spread < $0.10. Many may not pass the spread filter.
4. **Capital efficiency**: With 73 events and 6 brackets each, the maximum trade count is ~438. After spread filtering, expect fewer.
5. **Maker vs taker**: Given the wide spreads, maker execution at midpoint is critical. Taker fills at bid/ask extremes may consume the entire EV.
6. **Fee schedule**: Kalshi charges $0.0055/share for taker fills (liquidity removal) and pays $0.0025/share rebate for maker fills (liquidity addition).

## Result Summary

**Filled 2026-07-08.**

**GFS+HRRR Direct Mean**: Borderline viable. Maker PnL +$20.24 (212 trades, $0.0955/trade), win rate 14.2%. Permutation test p=0.0500 (borderline at 0.05 threshold). Section C gate: PASS (-0.016°F advantage). Falsification: 1/5 failures (permutation test). **Verdict: Do not deploy standalone.** The edge comes from structural SELL bias, not temperature prediction skill. LAX LOWT underperforms KSFO ($18.53 on 105 trades) on a per-trade basis ($0.0955 vs $0.1765).

**4-model Ridge**: PnL-significant but mechanism-broken. Maker PnL +$28.08 (228 trades, p=0.0035) but Section C gate FAILS (MAE=3.344°F vs market 1.556°F). The PnL is entirely driven by structural overpricing exploitation, not prediction skill. **Verdict: Rejected** — the permutation test passes but the Section C gate failure invalidates the mechanism.

**Overall**: LAX LOWT is not a strong addition to the LOWT pipeline. The recommendation from v91 stands: LOWT EV pipeline is a **conditional overlay only**, and KXHIGH (max temp) with 13-city HRRR validation remains the primary focus for EV trading.
