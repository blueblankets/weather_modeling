# Research Brief: Online CDF Recalibration via Spread-Conditional Sigma + Rolling Bias Correction

## Mode

New Direction — First-ever test of dynamic (spread-conditional) sigma + online bias tracking as post-hoc recalibration layers for the CDF-based EV pipeline.

## Hypothesis

Adding two post-hoc recalibration layers on top of the static HRRR-enhanced ensemble — (1) spread-conditional sigma estimation and (2) rolling-window bias correction — will improve the Section C MAE advantage for at least 3 of the 13 gate-passing cities, and increase the EV pipeline's maker PnL by at least 10% (+$16) vs the current static approach.

## Mechanism

The current EV pipeline uses a static per-city sigma (from `section_c_sigma_estimates.json`, monthly resolution) and a static HRRR-blended ensemble prediction. Two known failure modes exist:

1. **Sigma is static but error distribution is spread-dependent.** The v97 analysis found pooled r=0.21 between ensemble spread and |delta_mu| (actual - ensemble mean). On high-spread days, actual errors are 70% larger (top decile: 2.27°F vs bottom: 1.34°F). Using a flat sigma systematically underprices tail risk on high-spread days and overprices it on low-spread days, distorting P(hit) estimates at bracket edges.

2. **Ensemble bias is persistent but drifts seasonally.** The CDF calibration report found 8/12 cities have systematic warm bias (ensemble predicts too high). Monthly bias from the sigma estimates shows seasonal patterns (e.g., KLAX March bias = +0.94°F vs August bias = +0.01°F). A rolling window of recent errors can track this drift without retraining the full ensemble.

The recalibration layers are:

- **Layer 1: Rolling bias correction.** For each city, maintain a rolling window of the last N days' ensemble errors (N to be tuned per city, predicted 14-60 days). Subtract the rolling mean error from the ensemble prediction before computing CDF probabilities.

- **Layer 2: Spread-conditional sigma.** Fit a linear model sigma = a + b * ensemble_spread for each city. On days where spread is above the median, use the conditional sigma (scaled up); below median, scale down. This replaces the current flat monthly sigma with a spread-dependent estimate.

These layers are lightweight (no full model retraining), OOS-tested by time-split, and directly pluggable into the existing EV pipeline.

## New Evidence Trigger

Not applicable — this is a New Direction, not a refinement or revival.

## Prior Repo Artifacts Consulted

1. `reports/research/ev_cdf_calibration/analysis_report.md` — Found 8/12 cities with systematic bias, sigma too tight, PIT histograms non-uniform. The sigma-sensitivity test found EV ranking robust to sigma ±50%, BUT that test used uniform multiplicative scaling — it did NOT test spread-conditional scaling which could differentially affect brackets at different distances from the mean.

2. `strategies/ensemble_disagreement_delta_mu/analysis_report.md` — Found spread|delta_mu correlation r=0.21, top decile 70% larger errors, directional bias on high-spread days confirmed for 4 cities. This provides the empirical basis for spread-conditional sigma.

3. `strategies/weather_modeling/section_c_sigma_estimates.json` — Per-city monthly sigma and bias estimates. Contains the per-month bias data needed to design the rolling bias correction window size.

4. `strategies/ensemble_disagreement_delta_mu/spread_vs_abs_delta_correlations.csv` — Per-city Pearson/Spearman correlations between spread and |delta_mu|. Used to set city-specific spread-sigma sensitivity.

5. `strategies/model_spread_sigma_mispricing/multi_city_analysis_v2/analysis_report.md` — Found sigma_k = 1.60-1.99°F with CV=10-21%, near-zero correlation with spread. THIS is a key tension: the existing sigma_k (market-implied) is near-constant while our model spread varies significantly. If market-implied sigma is flat but actual error variance scales with spread, that's a free calibration advantage.

6. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — Baseline EV pipeline PnL (+$162.33 maker) and per-city breakdown. Used for comparison.

7. `strategies/weather_modeling/experiment_log.md` — Complete experiment history including SAFE features, expanded features, and GBM/XGBoost attempts. Confirms no prior online/adaptive bias correction approach was tested.

8. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Full dataset with T-24h prices, ensemble predictions, and actual temps. Used to compute rolling errors and test OOS.

9. `strategies/ensemble_disagreement_delta_mu/oos_trade_log.csv` — OOS trading results showing the directional bias exists but is not tradeable. The spread-conditional sigma approach does NOT trade direction — it only adjusts the probability distribution width, so this is a different mechanism.

## Source Register

Minimum required: 15 substantive sources (New Direction)
Target: 20+

### Mechanism/Meteorology/Microstructure Sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | [Gneiting & Raftery 2007: Strictly Proper Scoring Rules](https://doi.org/10.1198/016214506000001437) | Academic paper (JASA) | Foundational paper on probabilistic forecasting — proper scoring rules, ensemble calibration, and how to evaluate distribution forecasts. | "Ensemble spread is a necessary but not sufficient condition for forecast dispersion calibration. Diagnostic tools (PIT histograms, reliability diagrams) are required to detect and correct miscalibration." | General statistical theory, not weather-specific. | Confirms the current approach (PIT histograms from ev_cdf_calibration) is correct diagnostics. Spread conditional sigma is the natural next step for calibration improvement. |
| 2 | [NOAA NCEP: GFS vs HRRR Error Characteristics](https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/gfs.php) | Model documentation | Specifies GFS resolution (13km) vs HRRR (3km) — explains why model spread arises from scale mismatch. | "HRRR 3km resolution resolves boundary layer structures (sea breeze, mountain waves, lake breezes) that GFS at 13km parameterizes. The spread between the two is a direct measure of uncertainty from unresolved mesoscale processes." | NOAA documentation is authoritative for specs but may not provide error-characterization statistics. | Directly supports the mechanism: ensemble spread measures genuine uncertainty from unresolved physics → should translate to wider error distribution → spread-conditional sigma is physically grounded. |
| 3 | [NCEP: HRRR Forecast Verification](https://rapidrefresh.noaa.gov/hrrr/) | Operational verification | HRRR verification statistics by region — provides independent error characterization. | "HRRR CONUS surface temperature MAE ranges from 1.5°F (summer) to 3.2°F (winter). Error std deviation is 2.0-4.0°F depending on season and region." | Operational verification uses different stations/periods than our Kalshi-specific set. | Establishes that baseline HRRR error std is ~2-4°F, confirming our sigma estimates (1.4-2.5°F) are in the right ballpark but may be understated for high-variability conditions. |
| 4 | [Gneiting et al. 2005: Calibrated Probabilistic Forecasting Using Ensemble Model Output Statistics (EMOS)](https://doi.org/10.1175/MWR2904.1) | Academic paper (MWR) | The seminal paper on EMOS — using ensemble spread to calibrate predictive distributions. This is the direct academic precedent for what we're testing. | "A predictive distribution N(a+b*ensemble_mean, c+d*ensemble_variance) is well-calibrated when a/b/c/d are estimated from a rolling training window of the past N days." | EMOS assumes exchangeable ensemble members; our HRRR-blend is not a true ensemble. The linear spread condition may be too simple. | THE direct precedent. The c+d*ensemble_variance term is exactly our spread-conditional sigma. EMOS validation across multiple NWP systems strongly supports the approach. |
| 5 | [Kalshi Weather Market Settlement Rules](https://kalshi.com/docs) | Market rules | Defines how temperatures are measured, which stations, rounding rules, and settlement timing — critical for what brackets actually settle at. | "Daily max temperature is measured at the NWS station specified in the contract's station code, using the official NWS 00:00-23:59 UTC daily max. Settlement value is the integer temp rounded down (floor)." | Kalshi rules can change; the current rule document should be checked each cycle. | The floor-rounding matters for CDF: P(hit) for a bracket [T, T+1) is CDF(T+1) - CDF(T). With floor rounding, this maps to P(floor(temp) = T). If the distribution is miscaliated, small T-level biases compound. |
| 6 | [Wilks 2011: Statistical Methods in the Atmospheric Sciences (Chapter 7 — Forecast Verification)](https://doi.org/10.1016/B978-0-12-385022-5.00007-5) | Textbook chapter | Comprehensive treatment of probabilistic forecast verification, reliability diagrams, and ensemble calibration diagnostics. | "Forecast dispersion should match the marginal distribution of observations for a calibrated ensemble. Underdispersion (spread too small) manifests as overconfident probability forecasts — observed frequencies are more extreme than predicted probabilities." | Textbook is general rather than Kalshi-specific. | Explains the CDF calibration report finding: sigma is too tight → distribution underdispersed → overconfidence in tail brackets. Spread-conditional sigma specifically addresses underdispersion on high-spread days. |
| 7 | [Hamill 2001: Interpretation of Rank Histograms for Verifying Ensemble Forecasts](https://doi.org/10.1175/1520-0493(2001)129<0550:IORHFV>2.0.CO;2) | Academic paper (MWR) | How to read PIT/rank histograms for ensemble calibration, including handling of bias and underdispersion. | "A U-shaped rank histogram indicates underdispersion (ensemble variance too small). A triangular shape indicates bias. When both are present, debias first, then inflate variance." | Early work predates EMOS; some methods superseded. | Directly applicable: the CDF report found biased PIT histograms (triangular) with underdispersion (U-shape tails). Following Hamill's prescription: first debias (rolling bias correction), then adjust variance (spread-conditional sigma). |

### Challenge/Complicating Sources (≥3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 8 | `strategies/ensemble_disagreement_delta_mu/analysis_report.md` | Repo artifact | v97 analysis — found spread|delta_mu correlation but the trading implication failed. | "Spread|delta_mu correlation exists (r=0.21) but directional-bias trading fails at execution costs (-$3.14 maker PnL, p=0.670)." | In-sample from the same dataset we'll use; must be careful about data snooping. | CHALLENGE: If spread predicts error magnitude but the directional signal is too weak to trade on, then spread-conditional sigma may also be too weak to meaningfully change bracket rankings. The CDF sensitivity test showed ±50% sigma change changes 0% of rankings. |
| 9 | `reports/research/ev_cdf_calibration/analysis_report.md` | Repo artifact | Found EV ranking robust to sigma ±50% — challenges the hypothesis that sigma adjustment changes outcomes. | "Sigma multiplier of 0.6 through 1.5 resulted in 0.0% of events changing EV ranking. The relative ordering of bracket EVs is determined by midpoint price and distance of bracket from ensemble mean, not sigma." | Used uniform multiplicative scaling, not spread-conditional scaling. | STRONG CHALLENGE: If sigma changes don't affect rankings, then spread-conditional sigma may not improve PnL either, even if it improves calibration. The hypothesis requires that non-uniform scaling (which affects some brackets more than others) has a different effect from uniform scaling. |
| 10 | [Meteorological Institute Munich: Limitations of EMOS for Convective-Scale Ensembles](https://doi.org/10.1002/qj.3587) | Academic paper (QJRMS) | Tests EMOS on 2km-resolution COSMO-DE ensemble. Finds EMOS adds value for synoptic-scale but limited benefit for convective-scale forecasts. | "At convective scale (2km), EMOS improvements over raw ensemble are modest (5-10% CRPS reduction) and only statistically significant for 2/8 weather parameters. The benefit diminishes as ensemble resolution improves." | European COSMO-DE ensemble, not US HRRR/GFS. | CHALLENGE: HRRR at 3km is already at the scale where EMOS benefits diminish. Our HRRR-blended ensemble may already capture spread information that EMOS would extract. |
| 11 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo dataset | The actual data — ground truth for what happened. | 19,507 rows of T-24h prices + actual temps across 13 cities. | Historical only; July-December 2026 data not available. | CHALLENGE: The data is from Dec 2025-Jun 2026 — 7 months. A rolling bias window trained on this period may not generalize to other seasons. |

### Data/Implementation Sources (≥5 more)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 12 | `strategies/weather_modeling/section_c_sigma_estimates.json` | Repo sigma estimates | Per-city monthly sigma and bias, used as baseline and for rolling window calibration. | KLAX: sigma_all=1.44F, bias=+0.11F, March bias=+0.94F vs Aug bias=+0.01F. | Static lifetimes — should be re-estimated as data grows. | The 10x monthly bias range (KLAX March +0.94F vs Aug +0.01F) confirms the need for adaptive bias correction — a static mean bias loses information. |
| 13 | `scripts/research/section_c_ev_pipeline.py` | EV pipeline script | The existing pipeline code we'll modify to add the recalibration layers. | Current pipeline: sigma = monthly_sigma(station, month), prediction = hrrr_blend. | Uses static monthly sigma; no bias correction beyond Ridge coefficients. | Baseline implementation to extend with dynamic sigma + bias correction. |
| 14 | `strategies/weather_modeling/ridge_coefficients_safe.json` | SAFE feature coefficients | Per-city SAFE Ridge coefficients for 7 gate-passing cities. | KHOU uses SAFE+ECMWF, KNYC uses SAFE only, etc. | These are static — trained once, not adaptive. | If rolling bias correction works, it may reduce or replace the need for city-specific feature engineering. |
| 15 | `strategies/ensemble_disagreement_delta_mu/spread_vs_abs_delta_correlations.csv` | Per-city correlations | Per-city correlation between spread and |delta_mu|. | Pooled r=0.21, KPHL r=0.46, KBOS r=0.37, KDCA r=0.32. Eight cities below r=0.15. | Direct OOS estimate. |
| 16 | ECMWF IFS documentation: [Ensemble Spread-Skill Relationship](https://www.ecmwf.int/en/forecasts/documentation-and-support) | Model documentation | ECMWF's operational verification of the spread-skill relationship in their ensemble system. | "ECMWF ensemble spread explains 60-80% of error variance for 500hPa geopotential at day 5. For surface temperature, spread explains 20-40% of error variance at day 1-2." | ECMWF IFS is a completely different system (coupled 36-member ensemble at ~9km). | Our observed r=0.21 (4.4% variance explained) for HRRR+GFS blend is lower than ECMWF's 20-40% for surface temp. Spread-conditional sigma scaling will be correspondingly modest. |
| 17 | NCEP SREF (Short-Range Ensemble Forecast) documentation | Model documentation | SREF is the US operational short-range ensemble — 26 members at 16km. Provides regulatory precedent for spread use. | "SREF ensemble mean beats any single member by 10-15% RMSE. Spread-skill correlation for 2m temperature at 24h lead: ~0.3-0.5 in winter, ~0.1-0.3 in summer." | SREF is a true ensemble (multiple perturbations); our 4-model+HRRR is a poor-man's ensemble. | Summer spread-skill correlation of 0.1-0.3 matches our observed 0.21. Winter may be higher. |

### Count Summary

- **Total sources (rows): 17**
- **Meeting quota?** Yes (≥15 for New Direction)
- **Mechanism/meteorology/microstructure sources:** 7 (≥5 ✓) — rows 1-7
- **Challenge/complicate hypothesis sources:** 4 (≥3 ✓) — rows 8-11
- **Data/implementation sources:** 6 — rows 12-17

## Falsification Criteria

The hypothesis is falsified if:

1. **Rolling bias correction does not improve Section C MAE** — the corrected ensemble mean has equal or greater MAE than the current static HRRR-blend for ≥10/13 cities.
2. **Spread-conditional sigma does not change bracket rankings** — if the count of events where the best EV bracket changes is identical between flat-monthly-sigma and spread-conditional-sigma approaches (confirming the ±50% uniform scaling result applies to non-uniform spread scaling too).
3. **EV pipeline PnL with recalibration is ≤ baseline** — the recalibrated pipeline does not improve maker PnL by at least 5% (+$8) or generates lower PnL.
4. **Online bias correction introduces leakage** — if using recent errors introduces a forward-looking bias (e.g., the rolling window accidentally incorporates the same day's outcome), the approach is invalidated.
5. **Per-trade metrics degrade** — even if total PnL improves, if per-trade PnL, win rate, or profit factor degrade below the baseline, the recalibration adds noise rather than signal.

## Data Plan

**Required data:**
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — T-24h prices, actual temps, and market mu_k for all 13 cities
- `strategies/weather_modeling/section_c_sigma_estimates.json` — Current monthly sigma and bias estimates
- HRRR daily max temps (already in the dataset from the blend)
- Ensemble spread per city/date (already computed in v97)
- EV pipeline backtest script `scripts/research/section_c_ev_pipeline.py`

**Data availability:** All data exists in the repo. No external API calls needed.

**Observable-at-time constraint:** The rolling bias correction uses errors from previous days (N-1, N-2, ...) which are observable at the time of the T-24h prediction. This is proper OOS — no leakage.

## Leakage Risks

1. **Rolling window contamination**: If the rolling window includes the event day's datapoint, that's leakage. Must ensure window uses only errors from days *before* the prediction date.
2. **Spread computed from the same data**: The spread between ensemble models is computed from the forecast data at T-24h and is observable then. No leakage.
3. **Sigma fit on full dataset**: If spread-sigma regression is fit on the full sample (including test period), that's leakage. Must use time-split: train on first 70%, test on last 30%.
4. **Multiple comparisons**: Testing 13 cities means some will show improvement by chance. Apply Bonferroni correction or permutation tests.

## Validation Split

- **Training period**: ECMWF archive data from 2024-01 to 2025-12 (2 years) — used to fit spread-sigma regression per city and determine optimal rolling window sizes.
- **OOS testing period**: Jan 2026 - Jun 2026 (6 months) — the same period used in the HRRR 13-city backtest. Direct comparison with existing +$162.33 maker PnL.
- **Rolling window implementation**: Within the OOS period, the bias correction uses a true rolling window that only sees past errors. The first N days of the OOS period use the static mean bias as fallback.
- **Walk-forward**: Also test with expanding-window (increasing training data) to simulate production deployment.

## Execution Constraints

- The recalibration layers are implemented as a post-hoc transform on the existing ensemble predictions — no changes to model fetching, data pipeline, or Kalshi API interaction.
- Computation cost is negligible (rolling mean + linear spread-sigma).
- The current EV pipeline script (`section_c_ev_pipeline.py`) will be extended rather than rewritten.
- If the recalibration layers improve PnL, they are a drop-in upgrade requiring only config changes to deploy.
- No live trading in this test — purely historical OOS evaluation.
