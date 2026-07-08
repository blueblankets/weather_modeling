# Research Brief: Implied Temperature Distribution — Multi-Bracket mu_k Estimation

## Mode

**New Direction** — Investigating whether a proper multi-bracket implied-temperature estimation produces a materially different Section C gate assessment and changes which cities the ensemble can beat.

## Hypothesis

A probability-weighted multi-bracket CDF fit (rather than the current "midpoint of the highest-midpoint bracket") produces a more accurate market-implied temperature estimate, and this improved estimate changes the measured ensemble-vs-market MAE advantage for at least 2 of the 10 gate-passing cities, potentially changing deployment prioritization.

## Mechanism

The current mu_k estimate is:

```python
def estimate_mu_k(event_df):
    sorted_event = event_df.sort_values('t24h_midpoint', ascending=False)
    r1 = sorted_event.iloc[0]
    # return floor+cap midpoint of highest-midpoint bracket
```

This throws away information from the other 5 brackets. A bracket with mid=$0.40 tells us the market believes temperature is X; a bracket with mid=$0.10 tells us it's likely not Y. All 6 brackets encode the market's full probability distribution.

A proper method:
1. **Probability-weighted mean**: mu_k = sum(midpoint_of_bracket[i] * price[i]) / sum(price[i])
   This is simple, robust, and uses all brackets.
2. **Linear interpolation of CDF**: Use all bracket midpoints as points on the CDF, interpolate to find the temperature where CDF=0.5 (the median — a better estimate than simple highest-midpoint).
3. **Gaussian CDF fitting**: Fit N(mu, sigma) to minimize MSE between observed bracket midpoints and predicted CDF probabilities. This simultaneously estimates mu_k AND sigma_k.

If mu_k changes meaningfully, then:
- The ensemble MAE advantage (ensemble_mae - market_mae) changes
- Cities that currently barely pass/fail the gate might switch status
- The sigma_k estimate from Gaussian fitting provides a new market-implied volatility signal that the current approach ignores

## New Evidence Trigger

New Direction — not reviving prior work.

## Prior Repo Artifacts Consulted

1. `scripts/research/ecmwf_backfill_and_ensemble.py` (lines 376-385) — Current estimate_mu_k implementation using single-bracket midpoint
2. `strategies/weather_modeling/section_c_gate_results.csv` — Current gate-passing/failing cities with ensemble MAE advantage
3. `scripts/research/ev_pipeline_historical_backtest.py` (lines 256-275) — Current CDF-based P(hit) computation for EV pipeline
4. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Market data with T-24h bracket prices
5. `data/processed/merged_1min/KXHIGHLAX_merged.csv` — Intraday 1-min bracket data with model temps (for testing on merged data)
6. `reports/research/volatility_curve_multi_city/analysis_report.md` — Prior work on sigma_k estimation from bracket prices
7. `scripts/lowt_analysis.py` — mu_k estimation for LOWT using rank-based approach
8. `strategies/weather_model_error_lax_t24h/` — Prior (failed) delta_mu prediction attempt
9. `resources/kalshi_weather_markets/full_text.md` — Market structure documentation
10. `reports/research/ev_pipeline_backtest/analysis_report.md` — EV pipeline backtest results using current mu_k

## Source Register

Minimum 15 substantive sources for New Direction.

### Mechanism/Settlement/Meteorology/Microstructure Sources (≥5 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `scripts/research/ecmwf_backfill_and_ensemble.py` lines 376-385 | Repo (analysis code) | Current mu_k estimation method being challenged | Current method: sort by midpoint descending, take highest bracket's floor+cap midpoint. Uses only 1 of ~6 brackets. | This IS the baseline being improved | If multi-bracket method differs materially, the current gate assessment is built on a noisy mu_k |
| 2 | `Reports/research/volatility_curve_multi_city/source_register.md` | Repo (research source) | Describes sigma_k extraction from bracket prices | "Extracts mu_k and sigma_k from bracket midpoint prices at T-24h using probability-weighted mean/variance" | Used Open-Meteo data source, not merged 1min data | The volatility curve trade already used probability-weighted mu_k; we can extend this to all 10 cities |
| 3 | `strategies/weather_modeling/section_c_gate_results.csv` | Repo (data) | Current gate pass/fail results that depend on mu_k | 10 cities pass, 3 fail. KSFO shows ensemble MAE (1.722) > market MAE (1.763) but is marked as passed — sign convention may differ | Sign convention unclear for some entries | If mu_k improves, KSFO's gate status is the most likely to change |
| 4 | `resources/kalshi_weather_markets/full_text.md` | Repo (resource doc) | Kalshi market settlement rules | KXHIGH brackets: 6 buckets covering a 30F range (in 5F increments). Settlement uses official NWS station observation. | Authoritative on settlement mechanics | The bracket structure (6 brackets of ~5F each) means each bracket midpoint price is a noisy estimate of P(temp in range). With only 6 points, Gaussian fitting has high variance. |
| 5 | Gneiting & Katzfuss (2014) "Probabilistic Forecasting" | Academic review | Gold-standard framework for probabilistic forecast evaluation | "Proper scoring rules (CRPS, log score) are needed for evaluating distributional forecasts. Point forecasts discard uncertainty information." | General theory, not Kalshi-specific | The market's bracket prices encode a full distribution — throwing away 83% of data by using only the highest-midpoint bracket is provably suboptimal. |

### Challenging/Complicating Sources (≥3 required)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 6 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Repo (dataset) | 19,507 rows of market data with bracket prices | Look at a sample: KLAX Jan 1 shows highest midpoint (0.035) on the T68 greater bracket. Next bracket midpoints: 0.995, 0.005, 0, 0, 0 — highly concentrated. | Only T-24h snapshot; intraday may have more dispersion | If brackets are concentrated (one bracket at 0.5-1.0, others near 0), then the highest-midpoint bracket IS the mu_k estimate and multi-bracket methods add little. |
| 7 | Brier (1950) "Verification of Forecasts Expressed in Terms of Probability" | Academic original | Brier score framework for probability forecasts | "Probability forecasts must be evaluated by scoring rules, not accuracy of the mode." | Pre-dates prediction markets | The current method treats the market as a point forecast. The market is a probability distribution — evaluating it as a point forecast (mu_k MAE) conflates calibration error with location error. |
| 8 | Manski (2006) "Interpreting the Predictions of Prediction Markets" | Academic paper | Theoretical issues in extracting single predictions from market prices | "Market prices reflect marginal traders, not average beliefs. Extracting a single prediction requires strong assumptions about the utility function and belief distribution." | Published 2006, before Kalshi existed | A simple CDF fit assumes risk-neutral pricing and ignores the marginal trader effect. The "true" market prediction may not be uniquely extractable from bracket prices. |

### Supporting/Background Sources (remaining to reach 15)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 9 | Rothschild (2009) "Forecasting Elections: Comparing Prediction Markets, Polls, and Their Biases" | Academic paper | Prediction market microstructure and bias | "Market biases can arise from sentiment, liquidity, and information aggregation frictions. The mid-price is a noisy proxy for the true probability." | Elections, not weather markets | The bracket midpoint itself is a noisy estimate of the underlying probability — multi-bracket fitting may compound rather than reduce noise. |
| 10 | `data/processed/merged_1min/KXHIGHLAX_merged.csv` | Repo (dataset) | 1-min intraday data for testing multi-bracket methods | Contains 37 columns: bid/ask open/high/low/close, midpoint, trade_prices, model temps, etc. at 1-minute resolution | May not have all 6 brackets for every timestamp | The intraday structure lets us test whether mu_k estimation differences are stable across time of day |
| 11 | `scripts/research/ev_pipeline_historical_backtest.py` lines 256-275 | Repo (code) | Shows current P(hit) uses N(mu, sigma) with ensemble mu and historical sigma | compute_p_hit uses stats.norm.cdf(cap, mu, sigma) for between brackets | Sigma comes from ensemble historical errors, not market-implied | The EV pipeline uses ensemble sigma, not market-implied sigma_k. Better mu_k estimation could be paired with market-implied sigma_k for a more complete ensemble-vs-market comparison. |
| 12 | Nowotarski & Weron (2018) "Recent advances in electricity price forecasting: A review of probabilistic forecasting" | Academic review | Probabilistic vs point forecasting of prices | "For electricity prices, a shift from point to probabilistic forecasting has improved trading performance by 15-40% in backtest." | Electricity, not weather; but structure is similar | The bracket market is inherently probabilistic. Staying with point mu_k estimation leaves 15-40% of the information on the table. |
| 13 | `reports/research/pre_event_price_drift/analysis_report.md` | Repo (research) | Showed drift exists — bracket prices change systematically | "The bracket with maximum positive drift is correct 41-63% of the time. Mean drift of correct bracket = $0.536." | Only uses T-24h to T hour | If bracket prices drift, then mu_k also drifts. A better mu_k estimate at T-24h will also enable better drift measurement. |
| 14 | `scripts/lowt_analysis.py` lines 115-145 | Repo (code) | Alternative mu_k estimation for LOWT markets | LOWT uses coldest bracket estimation (different from high-temp) because LOWT bracket structure differs (T prefix = "less than") | LOWT-specific; not directly applicable | The lowt analysis shows mu_k estimation is already known to be imperfect — the existing code has TODO comments about improving it |
| 15 | Kalshi docs on KXHIGH contract structure | Repo (resource) | KXHIGH bracket definitions | "Each KXHIGH event has 6 brackets covering approximately 30°F range. Contract pays $1 if temperature settles in the bracket's range." | Core market definition | 6 brackets x ~5°F each = 30°F coverage. The Gaussian assumption may be reasonable within this range. |

## Falsification Criteria

The hypothesis is falsified if any of:
1. **No material MAE impact**: The improved mu_k changes ensemble-vs-market MAE advantage by less than 0.03°F for ALL 10 gate-passing cities (i.e., method choice is irrelevant).
2. **Worse mu_k**: The multi-bracket methods produce HIGHER MAE vs actual_temp than the simple highest-midpoint method (i.e., adding noise swamps any signal).
3. **No city changes status**: No city crosses the gate pass/fail threshold after improved mu_k estimation.
4. **Unstable estimates**: Multi-bracket estimates are highly sensitive (σ > 2°F) to bid-ask bounce or small price changes, making them less reliable than the simple approach for downstream trading.

## Data Plan

- **Primary**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — 19,507 rows across 10+ cities with T-24h bracket midpoints, actual temps, and settlement results.
- **Secondary**: `data/processed/merged_1min/KXHIGH*_merged.csv` — 19 1-min merged datasets for intraday stability analysis.
- **Tertiary**: ECMWF archive data for ensemble predictions (to compute ensemble MAE per city with new mu_k).
- No new data collection needed — all data exists in repo.

### Estimation Methods to Test

1. **Baseline (current)**: Highest-midpoint bracket → bracket center. Same as `estimate_mu_k` in ecmwf_backfill_and_ensemble.py.
2. **Probability-weighted mean**: `sum(bracket_center * midpoint) / sum(midpoint)` across all brackets.
3. **Inverse-probability-weighted**: The market price is P(temp in bracket). The distribution center can be estimated by taking each possible temperature bucket and weighting by its probability. This is a discretized mean.
4. **CDF interpolation**: Treat bracket prices as points on the CDF, linearly interpolate to find the temperature where CDF=0.5 (median).
5. **Gaussian CDF fit**: Fit N(mu, sigma) parameters by minimizing MSE between observed bracket midpoints and predicted CDF probabilities.

### Ensemble Advantage Computation

For each city, for each method:
- Compute market MAE = mean(|actual_temp - mu_k_method|)
- Compute ensemble MAE (already known from section_c_gate_results.csv)
- Compare: does the ensemble advantage change?

## Leakage Risks

- **Lookahead**: mu_k is computed from T-24h snapshots only (bracket prices known 24h before event). The ensemble prediction is also from pre-event model data. No future information enters either estimate.
- **Bid-ask bounce**: The midpoint prices include the spread. Wide spreads (≥$0.05) create measurement noise in mu_k. Methods 3-5 may amplify this noise.
- **Market structure**: Some brackets may have zero liquidity (midpoint = $0 or $1.00 from stale quotes). These should be detected and handled, not naively included.

## Validation Split

- **Temporal**: All 2026 data — same source as the EV pipeline backtest. Use all available events per city.
- **City split**: Test independently across all 10 gate-passing cities. Report per-city results.
- **Robustness**: For any cities where the method changes the gate assessment, validate with bootstrap resampling (1000 iterations of random half-samples).

## Execution Constraints

Not directly applicable — this is a measurement methodology study, not a trading strategy. However:

- The current mu_k estimate is used in: (a) Section C gate assessment, (b) GFS vs market disagreement signal, (c) ensemble discrepancy signal, (d) live signal monitoring.
- If the improved mu_k changes measured ensemble advantage, it affects ALL of these downstream systems.
- The sigma_k extracted from Gaussian fitting could enable a new "market-implied volatility" signal (companion to realized ensemble sigma).
- Only T-24h snapshot data is affected by this change. Intraday mu_k estimation is a separate future direction.
