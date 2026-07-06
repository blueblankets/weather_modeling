# User's Research Priorities

These are two high-level research directions the user wants pursued. They should be loaded at the start of any future work cycle.

---

## 1. Weather Modeling for Trading

The user wants research and work on **modeling the weather itself** rather than just modeling market behavior. Two concrete directions mentioned:

### A. Train an ensemble model to predict temperature

Use an ensemble of existing weather models (GFS, HRRR, ECMWF via Open-Meteo, ICON, etc.) to predict the daily high/low temperature. Start with a simple ensemble (mean/median/weighted), then progressively improve:

- Feature engineering from model outputs
- Bias correction per city, season, and weather regime
- Learn the systematic errors of each model component
- Test whether the ensemble prediction is better than any single model
- Eventually: is the ensemble good enough to trade against the market?

**Data available**: Open-Meteo multi-model data exists in `data/external/openmeteo_*_models.csv` for 13 cities (same cities as ACIS data).
**First step**: Read the Open-Meteo CSV files, understand the schema, build a simple ensemble.

### B. Kalshi implied temperature vs real temperature

Turn the bracket structure (prices of YES contracts across all brackets for an event) into an **implied temperature distribution** — extract the market's mu_k and sigma_k. Then find features that maximize the prediction error between the market's implied temperature and the actual temperature.

This is essentially what `delta_mu = actual - mu_k` captures, but the user wants to take this further:

- Better estimation of mu_k from bracket prices
- Features that predict when the market will be most wrong
- This aligns with the existing `weather_model_error_lax_t24h` strategy (which was abandoned because Tier C features didn't predict delta_mu — but the user wants to keep trying)

**Relevant existing work**: `delta_mu` prediction failed with Ridge/Lasso using Tier C features. The user wants a different approach — perhaps deeper features, different models (GBM, neural nets), or a different decomposition of the prediction problem.

### C. Bracket-level probability estimation → EV trading / market making

**Core idea**: If your ensemble predicts weather better than the market
prices it, you can compute expected value per bracket and trade or
quote on that edge. But this only works if your distribution is
demonstrably better than the market's — otherwise the "edge" is noise.

**Hard gate — the ensemble must beat the market before you can trade on EV:**

The ensemble's temperature MAE must beat the market's implied
temperature MAE in OOS testing for the specific city and season.
**Updated 2026-07-06**: The current ensemble beats the market in
4 cities (see section_c_gate_results.csv):

| City | Ensemble MAE | Market MAE | Advantage |
|------|-------------|-----------|-----------|---|
| KLAX | 0.988F | 1.539F | **+0.551F** |
| KATL | 1.398F | 1.760F | **+0.362F** |
| KMIA | 1.052F | 1.172F | **+0.120F** |
| KBOS | 1.710F | 1.969F | **+0.259F** |

Cities where market beats ensemble: KHOU, KPHX, KNYC, KPHL, KDCA,
KSFO, KORD, KSEA, KDEN. These need ensemble improvement before EV
trading is justified.

If the gate fails, the research direction is not dead — it means
the ensemble isn't good enough yet. The task is to **iteratively
improve the ensemble** (better features, more models, bias
correction, uncertainty calibration, different model architectures)
without overfitting, until it passes the gate for the target
cities. Each attempt must be properly OOS validated. Only proceed
to the EV pipeline once the gate passes.

If, after genuine attempts, the ensemble cannot beat the market's
MAE for any city, then the hypothesis is falsified and the approach
should be documented as rejected. But the default assumption is
that improvement is possible — the market uses no weather model
ensemble more sophisticated than what we've built.

**If the gate passes, the pipeline is:**
1. Estimate sigma around the ensemble point forecast, calibrated
   per city-season from historical errors.
2. Map N(mu, sigma) onto bracket payoffs using the CDF to get
   P(bracket hits).
3. Compute EV = P(hit) × $1 - current YES price for each bracket.
4. Trade where |EV| exceeds the bid-ask spread + fees + a safety
   margin. Size by Kelly fraction.
5. Market make by posting quotes around your EV — tighter than the
   market when your confidence is high, wider when it's not.

**If the gate fails:** the hypothesis is falsified for that city/season.
Document it clearly in the strategy folder — the ensemble does not
beat the market's temperature estimate here, so no EV edge exists.
Mark the approach as rejected for that scope and move to a different
research direction. Do not reuse the same approach under a different
name.

---

## 2. Market Making Strategies

The user wants research into **market making** on Kalshi weather markets. This is a fundamentally different strategy type from directional or volatility trades.

### What market making requires

- Real-time or near-real-time order book data (not just T-24h snapshots)
- Historical tick data or at least time-series of bid/ask/volume at higher frequency
- Understanding of:
  - Order book dynamics (depth, spread, order flow imbalance)
  - Adverse selection risk (who is hitting your quotes)
  - Inventory management (how to hedge or lay off risk)
  - Fee structures (maker rebates vs taker fees)
  - Competition from other market makers

### Data needed

The user explicitly said: **"ask me to get these datasets for you whenever you aren't busy with other things."** This means:

- Do not start market making research until the weather modeling work is complete or blocked
- When ready, ask the user for:
  1. Higher-frequency Kalshi data (tick-level or minutely snapshots)
  2. API access for live order book monitoring
  3. Any existing market making literature or notes they have

### Possible starter projects

Even without live data:
- Simulate a market making strategy using the T-24h snapshots (treat each day's snapshot as a price at which you could have quoted)
- Estimate spread dynamics: how does bid-ask spread vary by city, time-to-close, volume?
- Study the relationship between order book imbalance and subsequent price moves
- Backtest simple spread capture strategies (buy bid, sell ask, hold to settlement)

---

## Priority Order

1. **Weather modeling** first — this is the active research direction
2. **Market making** — ask the user for data when weather modeling is complete or blocked

## Where to Find Relevant Data

- `data/external/openmeteo_*_models.csv` — multi-model forecast data (13 cities)
- `data/external/acis_*_daily.csv` — actual temperature observations
- `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — market prices + ground truth
- `strategies/weather_model_error_lax_t24h/` — prior (failed) attempt at delta_mu prediction
- `strategies/model_spread_sigma_mispricing/` — prior work on model spread vs market pricing
- `data/raw/KXLOWT*_prices.csv` — LOWT (low temperature) contract data for LAX/CHI/SFO
- `scripts/lowt_csv_fix.py` — CSV normalization script
- `scripts/lowt_analysis.py` — LOWT market analysis + offline ensemble test

## Progress Status

### Weather Modeling
- [x] ECMWF backfill + 4-model ensemble (GFS/ICON/GEM/ECMWF IFS025)
- [x] Ridge coefficients for all 13 cities
- [x] Ensemble discrepancy signal live in paper scanner (Signal 3)
- [x] LOWT CSV parsing fixed for LAX/CHI/SFO (19-col unified schema)
- [x] LOWT mu_k estimation validated (LAX MAE=2.41F, CHI MAE=2.61F, SFO MAE=1.98F)
- [x] LOWT-specific ridge coefficients trained on daily MIN temp
- [x] Live LOWT ensemble signal integrated into scanner — live scan confirmed LOWT signals
- [x] LOWT signal performance analysis on resolved events (76% win rate, 1.48F Ridge MAE)
- [x] Fillability comparison: KXLOWT vs KXHIGH bracket liquidity (LOWT less liquid, tighter spreads)

### Market Making
- [x] Data collected: existing spread_capture and volume_liquidity strategies reviewed
- [x] Spread capture simulation with 1-min data completed (maker strategy viable on all brackets)
- [x] Data schema and minimum requirements documented
- [ ] Tick-level data needed for order book depth analysis
- [ ] Preliminary research folder created at reports/research/market_making/
