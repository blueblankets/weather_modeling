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

The user wants research into **market making** on Kalshi weather
markets. Recent work has identified LOWT inside-spread as the most
promising candidate: ~$0.425 mean PnL per round-trip, 82.3% win rate,
~20% fill rate per leg within 2 minutes.

### Current Best Hypothesis: LOWT Inside-Spread Market Making

**The strategy**: Post limit orders 1 tick inside the best bid/ask
on LOWT (daily min temp) brackets. Enter as maker, exit as taker
when the spread narrows. Hold both legs to completion.

**Estimated potential** (rough, needs validation):
- ~14 viable brackets per snapshot (3 cities × 6 brackets × ~80% viability)
- ~25% round-trip fill rate at 5-min patience (extrapolated from 19.9% at 2-min)
- ~$0.20-0.40 net per round-trip after fees
- ~$60-400/day estimated at realistic scale
- Competes on speed and patience, not capital

### What Needs to Be Validated Before Deployment

The estimates above are from 147 simulated trades and ~136 fill
checks across ~30 minutes of live data. That's far from sufficient.
The recursive research plan is:

#### Phase 1: Historical Validation (Days 1-3)
1. **Merge the existing 1-minute KXHIGH data** with the market-making
   order book snapshots already collected. Compute: for each bracket,
   how often would the inside-spread strategy have been viable?
2. **LOWT historical fill proxy**: Since we don't have historical
   LOWT 1-minute data, use the LIVE collection (GCP VM running
   `market_making_simulator.py --all --rounds 4000 --delay 30`) as
   the primary source. Let that run for 24-48 hours minimum.
3. **Adverse selection check**: After 100+ fills, compare the
   price 5/15/60 minutes after a fill vs at fill time. If prices
   systematically move against filled trades, informed traders are
   fading you.
4. **Spread forecasting model**: Can you predict which brackets
   will have >100bps spread (making them viable) and when?

#### Phase 2: Live Tiny (Day 4+)
1. Deploy the inside-spread strategy with hard limits:
   - Max 1 contract per leg
   - Max $10 total exposure
   - Max $5 daily loss
   - Only trade brackets that have shown inside-room (>100bps spread)
     in at least 3 prior snapshots
2. Run for minimum 30 resolved trades and 14 calendar days
3. Log every fill attempt (success or failure), every PnL event
4. The agent must verify every order was placed and track every fill.
   Any execution failure stops the system.

#### Phase 3: Scale and Automate (Day 14+)
1. Gradually increase size and scope based on live tiny PnL
2. Add more cities (KXHIGH cities with >100bps spread)
3. Integrate ensemble discrepancy signal as an overlay

### Good Practices for Testing

**Before live tiny, pass these checks:**
1. **Historical fill simulation**: Use the collected order book
   snapshots to simulate a full day of trading. The expected PnL
   should be positive after conservative fill rate assumptions
   (use the lower quartile, not the mean).
2. **Backtest on held-out data**: Reserve the last 20% of collected
   snapshots. Don't touch them until the strategy is defined.
3. **Placebo test**: Shift all timestamps by 24 hours and re-run.
   The strategy should not show positive PnL with wrong dates.
4. **Reversed signal test**: Do the opposite of every trade. If
   reverse also makes money, something is structurally wrong with
   the fill simulation.
5. **Fee sensitivity**: Vary the maker rebate and taker fee by ±20%.
   The strategy should remain profitable.

**During live tiny:**
1. Start with 1 contract, 1 city, 1 bracket. Prove it works before
   expanding.
2. Log everything — every API call, every fill attempt, every error.
3. If any critical bug occurs (wrong position, unconfirmed order,
   PnL desync), STOP. Fix the bug, replay-test the fix on
   historical data, then restart. Do not patch live.
4. After 30 resolved trades, do a full review before scaling.

### Data Sources
- Live Kalshi public API (no auth needed) — order book snapshots
- `data/market_making/` — existing snapshots and fill tracking
- GCP VM running `market_making_simulator.py` — continuous collection
- `data/processed/merged_1min/` — KXHIGH historical 1-minute data

---

## Priority Order

1. **Market making — LOWT inside-spread** — this is the active
   research direction. Strong preliminary signal, needs validation
   and live tiny deployment.
2. **Weather modeling (Section C)** — ensemble improvement and EV
   pipeline. Continue in parallel if workers are available, but
   market making takes priority.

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
- [x] Spread capture simulation with 1-min data completed
- [x] Full order book depth discovered in Kalshi API
- [x] Inside-spread strategy identified as best candidate (LOWT, ~$0.425/trade)
- [x] LOWT fill probability measured: ~20% per leg at 2min
- [x] KXHIGH 100bps barrier identified: 70-75% of brackets not viable
- [x] Carry-to-settlement confirmed NEVER profitable
- [x] Market making simulator built (`scripts/research/market_making_simulator.py`)
- [ ] Phase 1 validation: historical simulation + adverse selection check
- [ ] Phase 2 live tiny: deploy with hard limits on LOWT
- [ ] Phase 3 scale: add cities, integrate ensemble overlay
