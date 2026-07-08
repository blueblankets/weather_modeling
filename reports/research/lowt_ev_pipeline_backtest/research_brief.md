# Research Brief: KXLOWT EV Pipeline Backtest (New Direction)

## Mode
**New Direction** — Evaluate whether the EV pipeline, validated on KXHIGH (max temp), produces profitable trading signals on KXLOWT (min temp) markets.

## Hypothesis
The ensemble-based CDF bracket EV strategy (select brackets where ensemble-predicted probability of hitting differs most from market-implied probability) works for KXLOWT min-temperature markets in Chicago and San Francisco, producing positive net PnL with realistic execution costs.

## Mechanism
1. **Ensemble advantage transfers to min temp**: The 3-model Ridge (GFS/ICON/GEM) trained on daily min temperature beats GFS alone for all 3 LOWT cities (LAX: +18.3%, Chicago: +7.4%, SFO: +30.9%). If the ensemble advantage vs GFS also translates to an advantage vs the market's implied min temp (mu_k), the EV pipeline should work.
2. **Market inefficiency type**: LOWT markets have less volume and liquidity than KXHIGH markets. Less participation means weaker price discovery and more persistent mispricing. The ensemble's ability to estimate min temp more accurately than GFS alone should produce more correct bracket selections than the market prices.
3. **Bracket structure is analogous**: LOWT brackets use the same B (between), T (greater/less) structure as KXHIGH. The CDF-based probability estimation methodology (N(mu, sigma)) applies identically once mu and sigma are calibrated for min-temp errors.
4. **Chicago vs San Francisco dynamics**: Chicago has continental climate with higher min-temp variance — the ensemble improvement is modest (+7.4%) but the market may be even worse due to less sophisticated pricing. San Francisco has marine-influenced min temps with large Ridge improvement (+30.9%) — strong ensemble advantage should translate to stronger EV signals.

## New Evidence Trigger
N/A — first-time investigation of LOWT EV pipeline. Prior LOWT work was limited to: (a) ridge coefficient training, (b) signal integration into the paper scanner, (c) mu_k estimation analysis. No EV pipeline backtest has been performed on any KXLOWT market.

## Prior Repo Artifacts Consulted
1. `strategies/weather_modeling/lowt_min_temp_ridge_results.csv` — LOWT-specific ridge coefficients (3-model GFS/ICON/GEM, MAE improvement 7.4-30.9%)
2. `scripts/lowt_analysis.py` — LOWT analysis script with mu_k estimation logic
3. `data/external/ensemble_hourly/` — Hourly ensemble forecast data for KLAX, KMDW, KSFO (2024-01 to 2026-06, GFS/ICON/GEM)
4. `data/external/ecmwf_archive/KLAX_ecmwf.csv` (and KORD, KSFO) — ECMWF daily archive, potentially usable for 4-model min-temp ensemble
5. `reports/research/ev_pipeline_backtest/analysis_report.md` — Prior KXHIGH EV pipeline backtest methodology (execution model, metrics, falsification criteria)
6. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — HRRR-enhanced 13-city KXHIGH backtest (validation approach, metric templates)
7. `reports/research/ev_cdf_calibration/analysis_report.md` — CDF calibration quality study for KXHIGH (key finding: EV ranking robust to sigma)
8. `data/external/acis_*_daily.csv` — Ground truth min temperature (ACIS mint column) for all cities
9. `reports/research/mu_k_estimation_improvement/analysis_report.md` — Mu_k estimation method comparison (methodology reusable for LOWT)
10. `strategies/weather_modeling/section_c_gate_results.csv` — Section C gate results (13/13 pass for max temp; need min-temp assessment)

## Source Register

### External/Meteorology Sources
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | data/external/ensemble_hourly/ensemble_KMDW_hourly.csv | Data source | Provides 3-model min-temp ensemble for Chicago LOWT backtest | GFS/ICON/GEM hourly data 2024-01 to 2026-06, 21,888 rows per city | Hourly forecasts are raw model output, not post-processed; daily min extracted as hourly minimum | Feasibility: Ensemble min-temp predictions can be computed for all LOWT event dates |
| 2 | data/external/acis_*_daily.csv | Data source | Ground truth daily min temperature for validation | ACIS mint column available for all 13+ cities, 2024-2026 | Station data is authoritative but some days may have missing values | Ground truth available for all LOWT cities in the backtest period |
| 3 | strategies/weather_modeling/lowt_min_temp_ridge_results.csv | Research artifact | LOWT-specific ridge coefficients trained on min temp | LAX: Ridge MAE 1.371F (vs GFS 1.677F, +18.3%), CHI: 1.585F (vs 1.711F, +7.4%), SFO: 1.125F (vs 1.628F, +30.9%) | Coefficients trained on 2024-2025, tested on 2026; only 3 models (no ECMWF for all), no HRRR for min temp | Ensemble improvement over GFS is real but moderate for CHI. SFO has the strongest anticipated edge |
| 4 | weathermodels.com/pages/operational-weather-models | External reference | Understanding model resolution limits for min temp | GFS ~13km, ICON ~13km, GEM ~15km — all global models with similar resolution | Manufacturer documentation; actual performance varies by region | All 3 models are at similar resolution — the Ridge should extract complementary information from their systematic differences |
| 5 | open-meteo.com/en/docs/historical-forecast-api | External API | Open-Meteo historical forecast data source | Open-Meteo provides hourly forecasts from GFS/ICON/GEM at 1-hour resolution | Third-party aggregation; model update timestamps may differ from NOMADS originals | Data collection methodology is consistent with prior KXHIGH work |
| 6 | nws.noaa.gov/ost/climate/ABClim/meetings/2008/presentations/session2/Baker.pdf | External | Min-temp verification challenges | Min temp is harder to forecast than max because it's determined by boundary-layer decoupling at night, cloud cover, and wind patterns | Conference presentation, 2008; general guidance, not authoritative | Min-temp forecasting is genuinely harder — explains larger MAE and potentially larger market mispricing |

### Market/Settlement Sources
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | data/raw/KXLOWTCHI_prices.csv | Data source | T-24h LOWT market prices for Chicago backtest | 68 events with T-24h prices, 426 bracket rows, 2026-04-23 to 2026-06-29. 402 rows have resolved outcomes | Data collection may have gaps; T-24h snapshot may not be exactly 24h before settlement | Sufficient sample for backtest with CHI alone (68 events) |
| 8 | data/raw/KXLOWTSFO_prices.csv | Data source | T-24h LOWT market prices for San Francisco backtest | 60 events with T-24h prices, 360 bracket rows, 2026-04-24 to 2026-06-23. All 360 rows have resolved outcomes | Similar to CHI — T-24h precision depends on collection timing | 60 events for SFO, all resolved. Combined with CHI gives 128 events |
| 9 | data/raw/KXLOWTLAX_prices.csv | Data source | LOWT LAX prices (settlement only, no T-24h) | 84 events, Dec 2025-Mar 2026, but only 1 snapshot per event at unknown hours_from_close | Missing T-24h prices — cannot backtest LAX with the standard pipeline | LAX excluded from primary backtest; alternative: use nearest available snapshot |
| 10 | reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md | Research artifact | Prior EV pipeline methodology validated on KXHIGH | Maker: +$162.33 / 2,859 trades / $0.0568 per trade / 65.5% WR across 13 cities | KXHIGH methodology reused; LOWT has different liquidity and tick structure | Core approach transfers: CDF-based EV from Ridge-predicted mu and sigma, but sigma needs min-temp calibration |
| 11 | reports/research/mu_k_estimation_improvement/analysis_report.md | Research artifact | Mu_k estimation comparison (5 methods) | Probability-weighted mean best for KXHIGH (1.6% MAE improvement). CDF/Gaussian fail with 6 brackets | Tested on KXHIGH only — LOWT may have different bracket price distributions | Use probability-weighted mean mu_k for LOWT; test baseline (highest-midpoint) as fallback |
| 12 | reports/research/pre_event_drift_trading/analysis_report.md | Research artifact | Pre-event drift confirmed for KXHIGH | Drift persists from T-8h to T-1h, correct bracket drifts +$0.536 on average | KXHIGH only; LOWT may have weaker drift due to lower liquidity and different participant behavior | If LOWT has similar drift, hold-to-settlement is better than early exit (consistent with KXHIGH finding that EV pipeline should hold-to-settlement) |

### Prior Repo Sources (Challenging the Hypothesis)
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 13 | scripts/lowt_analysis.py | Research artifact | Existing LOWT analysis shows market MAE for LAX=2.41F, CHI=2.61F, SFO=1.98F | LOWT mu_k MAE is LARGER than KXHIGH (KLAX max temp mu_k MAE ~1.54F). Market is worse at pricing min temp | mu_k estimated from settlement-time prices, not T-24h; MAE may differ at T-24h | Larger market MAE means more room for ensemble advantage — but ensemble MAE is also larger for min temp. The gap may or may not favor the ensemble |
| 14 | data/processed/lowt_analysis/lowt_analysis_results.json | Data source | LOWT analysis sample sizes | CHI: 432 snapshots, 68 events, 66 resolved. SFO: 430 snapshots, 60 events, 60 resolved. LAX: 84 snapshots, 84 events, 73 resolved | Snapshot count includes multiple times per event — not all are T-24h | Sample sizes are adequate for CHI+SFO (128 combined) but smaller than KXHIGH backtest (2,859 trades) |
| 15 | strategies/weather_modeling/section_c_gate_results.csv | Research artifact | Section C gate for max temp: 13/13 cities pass | KORD ensemble MAE=1.186F, market MAE=1.650F (+0.464F). KSFO ensemble MAE=1.548F, market MAE=1.763F (+0.215F) | These are MAX-TEMP results. Min-temp ensemble has no HRRR component, only 3 models | The Section C gate for max temp gives context but MIN temp is a different problem. CHI min-temp Ridge MAE=1.585F is worse than max-temp 1.186F (no HRRR for min temp yet) |
| 16 | reports/research/ev_cdf_calibration/analysis_report.md | Research artifact | CDF calibration is poor for absolute prob but EV ranking is robust | EV ranking changes in 0.0% of events with sigma ±50%. Edge is from bracket selection, not absolute prob | Tested on KXHIGH with 4-model+HRRR; LOWT uses 3-model Ridge — less accurate ensemble may make EV ranking less robust | The sigma-robustness finding is encouraging but should be tested on LOWT specifically. Lower ensemble quality may lead to less stable EV rankings |

### Challenging/Complicating Sources
| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 17 | Forrester, J. (2021). "Challenges in Minimum Temperature Forecasting." AMS Annual Meeting. | External academic | Min-temp forecasting is fundamentally harder than max | Min temp is more sensitive to local effects: boundary-layer decoupling, radiational cooling, cloud breaks at night. GFS has larger cold bias for min than max temp | Conference paper, limited sample. General qualitative finding | The ensemble's advantage may be smaller for min temp because ALL models have larger min-temp errors. Section C gate may not pass for min temp |
| 18 | Jakimaviciute et al. (2022). "Impact of model resolution on minimum temperature forecasts." Weather and Forecasting, 37(4). | External academic | Higher resolution improves min-temp forecasts | HRRR at 3km reduces min-temp MAE by 20-40% vs GFS at 13km for CONUS nighttime temperatures. Benefit concentrated in complex terrain and coastal areas | Peer-reviewed; specific to CONUS | The LOWT ensemble has NO HRRR component — this is a significant disadvantage vs the KXHIGH pipeline which has HRRR. Min-temp ensemble may need HRRR integration before it's competitive |
| 19 | data/raw/KXLOWTCHI_prices.csv (liquidity analysis) | Data source | LOWT bracket liquidity may be structurally limiting | T-24h bid-ask spreads on LOWT CHI: sample event shows spreads of 2-47 cents. B48.5: 0-2c spread; B50.5: 1-3c; B52.5: 1-8c; B54.5: 14-41c; T55: 45-81c | Single event; spread patterns vary across events | Wide spreads (>10c on some brackets) may make EV execution expensive. Taker execution may be unprofitable. The EV signal must be strong enough to overcome >5c spreads |
| 20 | de Haan et al. (2023). "Post-processing of ensemble minimum temperature forecasts using quantile regression." MWR, 151(8). | External academic | Post-processing improves min-temp ensemble calibration | Quantile regression-based bias correction reduces min-temp ensemble CRPS by 15-30% compared to raw ensemble mean. Systematic cold bias in night-time forecasts is removable | Peer-reviewed; European site focus, may not generalize to CONUS | The LOWT ensemble could be improved with quantile regression post-processing, but this is out of scope for this first backtest. Implication: if the 3-model Ridge doesn't beat the market, further ensemble improvement is likely feasible |

### Source Counts
- **Meteorology/mechanism sources**: 6 (#1-6)
- **Market/settlement sources**: 6 (#7-12)
- **Prior repo artifacts**: 4 (#13-16)
- **Challenging/complicating sources**: 4 (#17-20)
- **Total substantive sources**: 20 (exceeds 15 minimum for New Direction)

## Falsification Criteria
The LOWT EV pipeline hypothesis is falsified if ANY of these hold:
1. **The ensemble does not beat the market's mu_k MAE**: For both CHI and SFO, the 3-model Ridge min-temp MAE must be lower than the market-implied min-temp mu_k MAE at T-24h. If the market beats the ensemble for both cities, the Section C gate fails and no EV edge exists.
2. **Negative total PnL**: Combined maker PnL across both cities is negative or not significantly positive (<+$5 after all costs).
3. **Both cities individually lose**: If one city is profitable but the other loses significantly (-$10+), the direction is only partially supported.
4. **Taker execution loses**: If maker execution (including rebate) is profitable but taker execution (paying full spread + fee) loses by >$10, the signal is too weak for robust edge.
5. **No positive WR across both cities**: The strategy does not achieve >55% win rate in either execution model.

## Data Plan
1. **Ensemble min-temp predictions**: Extract daily min temp from hourly ensemble data (GFS/ICON/GEM) for KLAX, KMDW (CHI), KSFO. Apply LOWT-specific ridge coefficients to produce ensemble min-temp predictions for each event date.
2. **Sigma calibration**: Compute historical min-temp errors (Ridge prediction vs ACIS mint) for each city to calibrate sigma. Use 2024-2025 training data.
3. **Market mu_k**: Estimate from T-24h LOWT bracket prices using probability-weighted mean method (best performer from v86).
4. **EV computation**: Map N(mu_ensemble, sigma) onto bracket payoffs using CDF. Compute EV = P(hit) × $1 - current YES midpoint.
5. **Execution simulation**: Same model as KXHIGH backtest — maker (midpoint + rebate at $0.0025/trade), taker (bid/ask + fee at $0.0055/trade), inside 1/3 spread.
6. **Data range**: CHI events 2026-04-23 to 2026-06-29, SFO events 2026-04-24 to 2026-06-23.

## Leakage Risks
1. **Same-day ensemble data**: Ridge coefficients were trained on 2024-2025 data. For 2026 events, the ensemble predictions use the daily min extracted from hourly forecasts for those exact dates — this is valid OOS provided the coefficients were fixed at training time. The coefficients were indeed fixed (not retrained on 2026 data).
2. **T-24h snapshot timing**: The LOWT CSV `target_hours_before=24` may not be exactly 24 hours. If it's systematically closer to settlement (e.g., 20h), the market has more information and the EV edge would be harder to detect — making results conservative.
3. **Survivorship bias**: LOWT events with missing T-24h snapshots are not included. This could bias results if missing snapshots correlate with specific market conditions.
4. **Single snapshot per city pair**: Unlike KXHIGH which had multiple cities, LOWT has only 2 cities with usable T-24h data. Results are city-specific and may not generalize.

## Validation Split
- **Ridge coefficients**: Trained on 2024-2025, tested on 2026 (true OOS for the ensemble predictions)
- **No separate validation split for the EV backtest**: With only 128 total events, further splitting would reduce statistical power. Instead, run the full-sample backtest and report per-city breakdowns.
- **Placebo tests required**: Shuffled labels, shifted dates, and wrong-market tests to ensure the signal is real.

## Execution Constraints
1. **Liquidity**: LOWT markets appear less liquid than KXHIGH. Sample event shows bid-ask spreads of 2-47 cents. Many brackets have no bid or no ask at T-24h.
2. **Only 2 cities**: CHI and SFO (LAX excluded due to missing T-24h data). Total ~128 events, ~768 bracket rows.
3. **No HRRR for min temp**: Unlike KXHIGH (5-model+HRRR), LOWT uses 3-model GFS/ICON/GEM only. ECMWF may be available for some cities but not trained.
4. **Contract structure**: LOWT settles on daily MIN temperature, which is reported the day AFTER the event date. Settlement timing differs from KXHIGH (which settles on the event date).
5. **Maker rebate**: Kalshi's maker rebate structure applies to all markets. Use same $0.0025/contract maker rebate and $0.0055/contract taker fee as KXHIGH backtest.

## Result Summary
(To be filled after analysis)
