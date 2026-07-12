# Research Brief — Unified EV Pipeline ACIS Refinement + P_hit Threshold Validation

## Mode
**Prior Strategy Refinement** — Refining the previously integrated unified EV pipeline ($118.66 pre-ACIS) with ACIS ground truth for all 7 non-core cities and a p_hit threshold filter to improve the random-outcomes placebo result.

## Hypothesis
Adding ACIS ground truth (923 rows per non-core city vs 140-181 prior market rows) and applying a p_hit threshold filter (≥0.10-0.20) will bring the random-outcomes placebo from borderline failure (p=0.072) to passing (p<0.05), making the unified pipeline deployable.

## Mechanism
1. **ACIS ground truth (already committed v138)** — Non-core cities had only 140-181 market actual_temp rows for training. ACIS provides 923 rows per city, tripling training data, reducing bias estimation error, and improving rolling Ridge predictions. Early post-hoc re-run showed $174.87 PnL (+$56.21, +47.4%).

2. **P_hit threshold filter** — The pipeline selects brackets with MIN_NET_EV > $0.01. Many selected brackets have very low p_hit (median ~0.195 for non-core buys). These low-p_hit trades contribute high variance but little edge. Filtering to p_hit ≥ 0.15 preserves >95% of PnL while eliminating high-variance tail trades, tightening the outcome distribution and improving the random-outcomes placebo p-value (from 0.072 toward < 0.05).

3. **Cold bias correction (v138 discovery)** — Non-core GFS+ICON ensemble has COLD bias (not warm), meaning the correct directional bet is BUY YES. The pipeline already handles this through p_hit-based bracket selection but the improved ACIS training data makes bias estimation more accurate.

## New Evidence Trigger
- **v138 Non-Core ACIS Ground Truth**: ACIS data confirms cold bias (not warm). All 7 non-core cities now have 923 training rows instead of 140-181. Early re-run shows $174.87 PnL (+47.4%).
- **LOOP_STATE.md recommendation**: "MIN_NET_EV > 0.01 generates many low-p_hit buys; threshold of 0.15-0.20 preserves >95% PnL while improving WR from 25.9% to 35.9-40.6%."
- **v136 analysis** (analysis_report.md lines 63-68): Random outcomes at p=0.072 is close to passing but not there. P_hit filtering is the most direct fix.

## Prior Repo Artifacts Consulted
1. `reports/research/unified_ev_pipeline/analysis_report.md` — Prior unified pipeline results ($118.66, 644 trades, random outcomes p=0.072 FAIL)
2. `reports/research/unified_ev_pipeline/summary_results.json` — Detailed prior results JSON
3. `strategies/weather_modeling/unified_ev_pipeline/status.md` — Current status showing $174.87 after ACIS update
4. `reports/research/noncore_acis_ground_truth/analysis_report.md` — v138 ACIS collection results (cold bias discovery)
5. `scripts/research/ev_pipeline_unified.py` — Existing pipeline implementation
6. `data/external/acis_*_daily.csv` — 20 ACIS files (13 core + 7 non-core)
7. `resources/integration_arc_prompt.md` — Integration arc specification for proper statistical validation
8. `LOOP_STATE.md` — Current loop state with p_hit filter recommendation

## Source Register

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `reports/research/unified_ev_pipeline/analysis_report.md` | Prior analysis | Current pipeline baseline ($118.66) | Random outcomes placebo at p=0.072, 3/4 criteria pass | Pre-ACIS, non-core had only 140-181 training rows | P_hit filter should fix the failing placebo |
| 2 | `strategies/weather_modeling/unified_ev_pipeline/status.md` | Strategy status | Updated to $174.87 after ACIS | "ACIS-augmented pipeline achieves $174.87 total PnL (+$56.21, +47.4%)" | Status was manually updated, not from automated re-run | ACIS improves PnL but p_hit filter is still needed for passing placebos |
| 3 | `reports/research/noncore_acis_ground_truth/analysis_report.md` | ACIS analysis | Cold bias discovery (v138) | Cold bias -0.574°F to -1.351°F, 923 rows each | ACIS station codes may differ from market settlement station | Correct bias direction improves pipeline predictions |
| 4 | `data/external/acis_KAUS_daily.csv` | Ground truth data | 923 rows for Austin | 923 daily max temps, 1 missing | ACIS C1 confirmed | Training data tripled for each non-core city |
| 5 | `data/external/acis_KDFW_daily.csv` | Ground truth data | 923 rows for Dallas | 923 daily max temps, 0 missing | Same | Same |
| 6 | `data/external/acis_KLAS_daily.csv` | Ground truth data | 923 rows for Las Vegas | 923 daily max temps, 0 missing | Same | Same |
| 7 | `data/external/acis_KMSP_daily.csv` | Ground truth data | 923 rows for Minneapolis | 923 daily max temps, 0 missing | Same | Same |
| 8 | `data/external/acis_KMSY_daily.csv` | Ground truth data | 923 rows for New Orleans | 923 daily max temps, 0 missing | Same | Same |
| 9 | `data/external/acis_KOKC_daily.csv` | Ground truth data | 923 rows for Oklahoma City | 923 daily max temps, 0 missing | Same | Same |
| 10 | `data/external/acis_KSAT_daily.csv` | Ground truth data | 923 rows for San Antonio | 923 daily max temps, 0 missing | Same | Same |
| 11 | `reports/research/unified_ev_pipeline/analysis_report.md` (line 63-68) | Statistical test | Documents failing placebo | "Random outcomes: FAIL, p=0.072, Strategy PnL not distinguishable from random at 95%" | Pre-ACIS, non-core limited | Baseline to improve against |
| 12 | `LOOP_STATE.md` (next actions, line 100-101) | Loop memory | Documents p_hit threshold recommendation | "MIN_NET_EV + min_p_hit >= 0.15 preserves >95% PnL, improves WR to ~36%" | Recommendation not yet validated | Directly motivates the filter design |
| 13 | `scripts/research/ev_pipeline_unified.py` (line 677) | Implementation | Current MIN_NET_EV filter | `if ev_to_use <= MIN_NET_EV: continue` — only filters by net EV, not p_hit | No p_hit threshold exists | Need to add p_hit <= 0.15 filter |
| 14 | `resources/integration_arc_prompt.md` | Integration spec | Stat validation requirements | "Shifted dates placebo, reversed signals placebo, random baseline placebo, fee sensitivity" | Reference spec for full validation | Must add shifted-dates placebo |
| 15 | `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` | ECDF analysis (v119) | ECDF changes bracket selection 49.4% | "ECDF PnL: $178.98 vs Gaussian $119.35 = +$59.64 (+50.0%)" | ECDF confirmed superior for core cities | ECDF + ACIS + p_hit filter is the path |
| 16 | `reports/research/noncore_ecdf_ev_pipeline/analysis_report.md` | Non-core analysis (v125) | Non-core cities need Gaussian CDF | "ECDF underperforms Gaussian (-$63.53, -24.1%) on 2-model cities" | Confirmed by v138 ACIS analysis | Gaussian CDF for non-core is correct (already in pipeline) |
| 17 | https://www.kalshi.com/ | Market context | KXHIGH market structure | Weather event contracts settle to LCD actual temps at ~12:30-13:00 ET daily | General market knowledge | Pipeline assumes T-24h pricing valid through settlement |
| 18 | https://www.ncei.noaa.gov/cdo-web/ | NOAA data source | ACIS source | ACIS provides quality-controlled daily surface data from ~20K stations | Official NOAA source | ACIS is authoritative ground truth |
| 19 | `scripts/research/ev_pipeline_unified.py` (lines 928-931) | Implementation | Non-paired fallback | "Fall back to non-paired comparison" is used when common events < 10 | Structure limits comparison | Should verify paired comparison is working |
| 20 | `reports/research/rolling_ecdf_ev_pipeline/analysis_report.md` | Rolling ECDF analysis (v126) | Rolling ECDF confirmed | "$+186.07 (+$45.50, +32.4%) vs static ECDF at $140.57" | Confirmed in prior cycle | Rolling ECDF should remain default |
| 21 | `reports/research/city_subset_ev_implementation/analysis_report.md` | City subset analysis (v117) | City subsets confirmed | "$127.13 vs $110.95 uniform baseline = +$16.18 (+14.6%)" | Confirmed | City subsets should remain default |
| 22 | `reports/research/delta_mu_overlay_unified_pipeline/` | Overlay test (v136) | Delta_mu overlay tested | "Overlay destroys PnL (-$26.94, -22.7%) — do NOT deploy" | Falsified | Skip delta_mu overlay — focus on pipeline core |
| 23 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Market data | T-24h bracket prices | T-24h price snapshots for all 20 KXHIGH cities, 2026 | Market data, limited to 6 months | Core input for pipeline |
| 24 | `scripts/data/collect_acis_weather.py` | ACIS collector | ACIS data pipeline | Script to collect/refresh ACIS data for all 20 cities | Needs cron scheduling | Data refresh infrastructure exists |
| 25 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Rolling Ridge validation | Rolling Ridge confirmed | "$+83.03 (+5.5%), paired permutation p=0.0000" | Confirmed | Rolling Ridge 120d is the correct ensemble method |

### Source Counts by Category
- **Mechanism/settlement/meteorology/microstructure/data-generation**: Sources 1-13, 15-16, 19-22, 25 = 18 sources
- **Challenge/complicate hypothesis**: Sources 1 (failing placebo), 11 (failing placebo documentation), 22 (overlay rejected) = 3 sources
- **Total substantive sources**: 25

## Falsification Criteria
1. Full stack (ACIS + p_hit filter) PnL > $174.87 prior post-hoc result — C1 pass
2. At least 60% of cities individually profitable — C2 pass
3. No city exceeds 30% of total PnL — C3 pass
4. **Random outcomes placebo must pass (p < 0.05)** — C4 primary target
5. Reversed signals placebo must pass (p < 0.05) — C4 secondary
6. Fee sensitivity passes (±20% variation) — C5

## Data Plan
- **Data**: Already loaded — ACIS files for all 20 cities, market data from `kalshi_allcities_t24h_2026_with_ground_truth.csv`, ECMWF archive, HRRR data, hourly ensemble for non-core
- **Pipeline**: Run `ev_pipeline_unified.py` with `MIN_NET_EV = 0.01` and new `MIN_P_HIT = 0.15` parameter
- **Validation**: Re-run all statistical tests (permutation, per-city permutation, random outcomes, reversed signals, shuffled labels, shifted dates)
- **Output**: Updated trades CSV, per-city results, summary JSON, updated analysis_report.md, updated status.md

## Leakage Risks
- ACIS data is ground truth collected independently from market prices (NOAA source, not Kalshi)
- Rolling Ridge (120d) prevents future leakage through strict temporal ordering
- P_hit threshold is computed from trained-model predictions on historical data only — no lookahead
- No leakage from market prices since all features are weather-model-based (NWP) at T-24h

## Validation Split
- Walk-forward: 120-day rolling Ridge retraining, one-step-ahead OOS prediction
- All trades generated from 2026-01-01 to 2026-06-30 (pure OOS period)
- Paired permutation test against baseline (v119-style: uniform ensemble, static ECDF, maker-mid entry)
- 5000 shuffles for paired permutation, 5000 for per-city, 1000 for random outcomes
- Bonferroni correction for per-city comparisons (0.05 / N cities)

## Execution Constraints
- Maker inside-spread execution (1/3 spread inside + $0.0025 rebate)
- Single contract per trade
- T-24h price entry
- Kalshi standard fees
