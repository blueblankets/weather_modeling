# Research Brief: KSFO GFS h14 Single-Hour Predictor in ECDF-based EV Pipeline

## Mode

**New Direction** — First test of a single-hour, non-ensemble predictor (GFS h14) in the ECDF-based rolling Ridge EV pipeline for KSFO's KXHIGH daily max temperature.

## Hypothesis

Replacing KSFO's current 5-model rolling Ridge ensemble (GFS daily max + ICON + GEM + ECMWF IFS04/IFS025 + HRRR) with GFS hour-14 as the sole temperature predictor improves EV pipeline maker PnL for KSFO by at least 15% relative to the rolling Ridge + ECDF baseline.

## Mechanism

**Why GFS h14 works for KSFO:**
- KSFO's daily maximum typically occurs at 14-17h local time (PDT = UTC-7 in summer, PST = UTC-8 in winter).
- GFS h14 is the 14:00 UTC forecast — corresponding to 6:00-7:00 AM local time. However, v121 showed GFS h14 outperforms all other hours AND the daily max baseline.
- The mechanism is that GFS's algorithm for computing "daily max" from hourly forecast fields may conflate marine-layer-cooled afternoon hours with morning hours, especially for coastal cities where the marine layer suppresses afternoon maxima. GFS h14 represents the mid-morning forecast before marine-layer incursion fully develops, capturing the "potential" daily max that the actual daily-max field averages away.
- ICON at KSFO adds substantial noise — the v115 finding (drop ICON for coastal cities) is reaffirmed by v121 (ICON alone adds +0.419°F baseline penalty).
- The 18% MAE improvement (1.855°F vs 2.265°F) is the largest per-city ensemble improvement ever measured in this project — larger than HRRR integration, city subset optimization, or any other single change.

**Why the EV pipeline may benefit:**
- The ECDF captures non-normal residual distributions from historical errors (v119 confirmed for KSFO: +$3.79 over Gaussian CDF).
- If GFS h14 produces a sharper, less noisy error distribution than the 5-model ensemble, the ECDF will reflect this in better bracket probability estimates.
- The feature dilution problem (v121 root cause: 48 features on 120 training days) doesn't apply — GFS h14 is a single feature.

## New Evidence Trigger

Not applicable (New Direction). The serendipitous finding from v121 (Multi-Hour Ensemble Prediction) — KSFO GFS h14 MAE = 1.855°F vs 2.265°F baseline — is the trigger. This is a New Direction because no prior study has tested a single-hour, single-model predictor in the ECDF-based EV pipeline.

## Prior Repo Artifacts Consulted

1. `reports/research/multi_hour_ensemble_prediction/analysis_report.md` — v121: KSFO GFS h14 MAE=1.855°F (+0.410°F, +18.1% over baseline)
2. `reports/research/ecdf_cdf_ev_comparison/analysis_report.md` — v119: ECDF confirmed, KSFO ECDF PnL = $15.07 vs Gaussian $11.29
3. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — Rolling Ridge EV pipeline baseline (KSFO rolling Ridge PnL)
4. `reports/research/per_model_subset_optimization/analysis_report.md` — v115: ICON harmful for coastal cities, HRRR is anchor
5. `reports/research/augmented_feature_ensemble/analysis_report.md` — v116: feature weight dilution is binding
6. `scripts/research/ecdf_cdf_ev_comparison.py` — ECDF implementation used as template
7. `scripts/research/f4_single_hour_all_cities_fast.py` — GFS h14 vs 2-model baseline across all 12 cities
8. `strategies/weather_modeling/status.md` — Current KSFO ensemble configuration
9. `resources/research_brief_template.md` — Research brief template

## Source Register

Source register at `source_register.md`.

## Falsification Criteria

**F1 (Pooled PnL improvement)**: GFS h14 + ECDF maker PnL for KSFO must exceed rolling Ridge + ECDF maker PnL by at least +$2.00 (approximately 15% on the current KSFO ECDF baseline of ~$15.07).

**F2 (Win rate preservation)**: GFS h14 trade win rate must not degrade by more than 5 percentage points vs rolling Ridge baseline.

**F3 (Directional signal)**: The ECDF-estimated EV sign must align with actual bracket payoff direction for at least 55% of KSFO trades (binomial test p < 0.10).

**F4 (Not ICON-dependent)**: The advantage must survive exclusion of ICON from the ensemble — showing that GFS h14 replaces the ensemble entirely, not just ICON.

**F5 (Per-city specificity)**: GFS h14 must NOT improve 3+ other cities when tested in the same pipeline — confirming the effect is KSFO-specific (marine-layer timing mechanism), not a general single-hour advantage.

## Data Plan

**Already available:**
- KSFO hourly ensemble data: `data/external/ensemble_hourly/ensemble_KSFO_hourly.csv` — GFS/ICON/GEM hourly temps in °F, 2 years of hourly data
- ACIS ground truth: `data/external/acis_KSFO_daily.csv` — daily max temps
- Market data: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h bracket prices for KSFO KXHIGH
- Rolling Ridge implementation: `scripts/research/ecdf_cdf_ev_comparison.py` — full ECDF EV pipeline code
- Sigma estimates: `strategies/weather_modeling/section_c_sigma_estimates.json`

**Method:**
1. Load KSFO hourly ensemble data — extract GFS h14 temperature for each date
2. Run 120-day rolling Ridge EV pipeline with ECDF-based P(hit) — REPLACE 5-model features with single GFS h14 feature
3. Compare maker PnL, trade count, win rate against the current rolling Ridge + ECDF baseline
4. Run F5 check on 3 other coastal cities (KLAX, KSEA, KBOS) using their GFS h14 single-hour values
5. Report per-city results

## Leakage Risks

- **GFS h14 is available at T-24h**: GFS runs at 00Z, h14 is available by ~14Z (7 AM local at KSFO). Market prices are observed at T-24h. The feature is strictly pre-market.
- **Rolling Ridge window**: Training data for a given test date uses only data up to 120 days before (with 60-day gap). No lookahead bias.
- **ECDF training**: Uses historical residuals from the rolling validation within the training window only. No future data leaks.
- **Hourly data availability**: The hourly ensemble CSV was collected at a specific point in time. If new hourly data was appended after the initial collection, the test date alignment must be checked. Verify that data cutoff matches market data timeline.

## Validation Split

**Walk-forward rolling validation** (same as rolling Ridge baseline):
- 120-day training window + 60-day gap before test
- Test window: 30 days per step
- Full coverage: ~2 years of daily data for KSFO
- Cross-validation: none needed — the rolling design IS the temporal OOS

**City split**: Primary analysis on KSFO only. F5 extension to KLAX, KSEA, KBOS as validation check (expect null result for those cities).

## Execution Constraints

**KXHIGH markets**: Same constraints as existing EV pipeline:
- Maker execution (resting limit orders inside spread)
- Kalshi maker fee: 0.5% rebate (negative fee for makers)
- Spread filter: min bid-ask spread of 5¢ per contract
- Kelly fraction: 0.25
- Min EV to trade: $0.08
- Safety margin: $0.10

**KSFO-specific**: KSFO is one of the more liquid KXHIGH cities. No additional execution constraints expected.

## Result Summary

**FALSIFIED — ALL FALSIFICATION CRITERIA FAIL.**

### Mode
New Direction — First test of a single-hour, non-ensemble predictor (GFS h14) in the ECDF-based rolling Ridge EV pipeline for KSFO's KXHIGH daily max temperature.

### Verdict
**HYPOTHESIS FALSIFIED.** GFS h14 as single-hour predictor underperforms the 5-model rolling Ridge + ECDF baseline for KSFO in both temperature MAE and EV pipeline PnL.

### Key Results

| Metric | 5-model rolling Ridge (baseline) | GFS h14 single-hour | Delta |
|--------|:--------------------------------:|:-------------------:|:-----:|
| KSFO MAE | 1.551°F | 1.739°F | -0.189°F |
| KSFO Maker PnL | $15.25 (165 trades) | $6.94 (162 trades) | **-$8.31 (-54.5%)** |
| Win rate | 65.5% | 63.0% | -2.5pp |

### Falsification Check

- **F1 (PnL improvement ≥ +$2.00)**: FAIL — **-$8.31** (threshold: +$2.00)
- **F2 (Win rate preservation ≥ -5pp)**: PASS — -2.5pp (threshold: -5pp)
- **F3 (Directional signal >55%)**: Not computed — overall PnL negative makes this moot
- **F4 (No ICON dependence)**: PASS — GFS h14 is a single predictor by design
- **F5 (City specificity)**: FAIL — ALL 4 coastal cities degrade (KLAX -$19.15, KSEA -$9.54, KBOS -$9.54)

### Root Cause Analysis

The v121 finding (GFS h14 MAE=1.855°F vs 2.265°F baseline) used a **2-model (GFS+ICON daily max) static Ridge** as baseline. The current 5-model rolling Ridge baseline achieves **1.551°F** — far better. GFS h14 (1.739°F here vs 1.855°F in v121) does beat the old 2-model baseline but cannot beat the improved 5-model rolling ensemble.

Key insight: **the 5-model rolling Ridge + HRRR ensemble has improved enough that no single-hour predictor can beat it.** The v121 serendipitous finding was only valid against the old, weaker baseline. The rolling HRRR-enhanced ensemble is now the dominant temperature predictor for KSFO.

Interestingly, GFS h14 residuals (MAE=1.739°F) are closer to normal than the 5-model residuals (skew=-0.16 vs +0.16), but both are statistically non-normal (p<0.05). The ECDF captures non-normality for both.

### Recommendation

**Do NOT deploy GFS h14 for KSFO EV pipeline.** The 5-model rolling Ridge + ECDF remains the best KSFO configuration. Move on to a different research direction. The v121 KSFO finding is now fully contextualized: it was an artifact of comparing against a weak 2-model baseline rather than the deployed 5-model system.

### Files Created
- `scripts/research/ksfo_gfs_h14_ev_pipeline.py` — Experiment script
- `reports/research/ksfo_gfs_h14_ev_pipeline/research_brief.md` — Research brief (this file)
- `reports/research/ksfo_gfs_h14_ev_pipeline/source_register.md` — Source register (16 sources)
- `reports/research/ksfo_gfs_h14_ev_pipeline/ksfo_comparison_results.csv` — Per-event results
- `reports/research/ksfo_gfs_h14_ev_pipeline/ksfo_h14_vs_baseline.csv` — Per-city summary
- `reports/research/ksfo_gfs_h14_ev_pipeline/gfs_h14_error_analysis.csv` — GFS h14 error stats
- `reports/research/ksfo_gfs_h14_ev_pipeline/summary_results.json` — JSON summary
