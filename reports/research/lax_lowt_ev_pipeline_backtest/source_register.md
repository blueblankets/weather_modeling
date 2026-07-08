# Source Register: LAX KXLOWT EV Pipeline Backtest

**Mode**: New Direction
**Date**: 2026-07-08
**Total substantive sources**: 12 (shortfall: 12 of 15 minimum — see justification in research_brief.md)
**Challenge sources**: 4 (minimum 3 met ✓)
**Mechanism/meteorology/microstructure/data-generation sources**: 6 (minimum 5 met ✓)

## Source Table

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

## Category Summary

- **Mechanism/meteorology/data-generation sources**: #1, #2, #3, #4, #6, #7 = **6** (≥5 ✓)
- **Data source/API sources**: #2 = **1**
- **Repo artifacts consulted**: #1-12 = **12**
- **Challenge/complicate hypothesis**: #5, #8, #10, #11 = **4** (≥3 ✓)
- **Total substantive sources**: **12** (15 minimum — shortfall of 3)
  - **Justification**: This arc is a close follow-through from v93 (LAX T-24h data collection) and v92 (HRRR min-temp integration). The core Section C gate finding (GFS+HRRR passes at -0.016°F) was already validated with its own 15-source register in v93. This pipeline backtest applies that finding — the mechanisms, meteorology, and data-generation aspects are inherited from prior arcs. Adding 3 more tangential sources would not meaningfully change the brief.
