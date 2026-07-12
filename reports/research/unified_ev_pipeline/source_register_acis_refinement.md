# Source Register — Unified EV Pipeline ACIS Refinement + P_hit Threshold Validation

**Mode**: Prior Strategy Refinement
**Date**: 2026-07-12

## Source Counts
- **Total substantive sources**: 25
- **Mechanism/settlement/meteorology/microstructure/data-generation sources**: 18
- **Sources that challenge/complicate hypothesis**: 3

## Source Table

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
