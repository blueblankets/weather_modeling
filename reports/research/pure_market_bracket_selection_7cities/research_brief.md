# Research Brief: Pure Market Bracket Selection — 7 Non-Model Cities

## Mode

**New Direction** — First test of weather-forecast-free bracket selection using only market-observable features (price, volume, spread structure, bracket rank).

## Hypothesis

**KXHIGH bracket pricing in the 7 non-model cities (Austin, Dallas, Las Vegas, Minneapolis, New Orleans, Oklahoma City, San Antonio) contains systematic, exploitable mispricing patterns detectable from price-volume-spread features alone, without any weather model or temperature forecast.**

Specifically: the relative pricing structure of adjacent brackets (price gaps, spread width vs depth, volume concentration) predicts which bracket will win at settlement, independent of the actual temperature outcome.

## Mechanism

Three independent microstructural channels could produce the edge:

1. **Bracket rank vs volume concentration**: Market makers and informed traders concentrate on the center brackets (near the consensus temperature). As bracket rank increases (further from center), volume drops and spreads widen. This creates a systematic relationship between bracket rank and mispricing that is city-invariant. The cross-city tail selling strategy (Sharpe 4.97) found this for low-volume brackets — but only tested on the core 13 cities. The effect may generalize to the 7 extra cities.

2. **Price gap structure between adjacent brackets**: In a well-calibrated market, the price gap between adjacent brackets should reflect the local density of the temperature distribution. Systematic patterns in price gaps (e.g., gaps that are too wide or too narrow relative to the local bracket density) indicate mispricing that can be exploited without knowing the actual temperature.

3. **Midpoint decay constraints**: The midpoint price of the highest-ranked bracket is bounded by ~$0.05-0.10 for most events (tail brackets are cheap). The midpoint of the center bracket is bounded by ~$0.40-0.60. The systematic relationship between bracket rank and midpoint price contains information about the market's implied distribution that can be used to identify "wrong" brackets — brackets whose price is inconsistent with the rest of the bracket structure for that event.

## New Evidence Trigger

Not applicable — this is a New Direction. However, three existing findings create strong priors:

1. **Cross-city tail selling (Sharpe 4.97)** was validated across ALL 20 cities for the core model cities — but was never tested on the 7 extra cities because the experiment focused on the ECMWF-model cities. The mechanism (low-volume brackets overpriced by 5-8pp) should generalize.

2. **The EV pipeline works for ALL 13 core cities** (+$162.33 maker) even though the ensemble doesn't equally beat the market for all. The pipeline profits from bracket selection combined with ensemble temperature prediction. If we remove the temperature prediction, we test how much of the pipeline's edge comes from bracket selection alone.

3. **R4+ deep tail fillability analysis** confirmed structural overpricing in tail brackets for 19 cities — but the analysis was limited to cities with 1-minute data. The 7 extra cities have T-24h snapshots only, making them an independent test set.

## Prior Repo Artifacts Consulted

1. `strategies/cross_city_validation/status.md` — Validated R3 tail selling (Sharpe 4.97, 92% WR on low-volume brackets) across 20 cities, but only tested on the core 13 with model data
2. `strategies/r4plus_deep_tail_characterization/status.md` — Deep tail structural overpricing confirmed (19 cities), but fillability issues (12.1%) blocked deployment
3. `strategies/weather_modeling/status.md` — Current ensemble status, Section C gate results for core 13 cities
4. `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` — EV pipeline PnL across all 13 core cities
5. `reports/research/rolling_ridge_ev_backtest/comparison_report.md` — Rolling Ridge improves PnL by +$83, showing bracket selection edge is real
6. `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — Primary dataset with 20 cities' bracket prices
7. `strategies/volatility_curve_trade/about.md` — Previous approach to volatility overpricing using sigma estimates (requires model data, not applicable here)
8. `reports/research/ev_cdf_calibration/analysis_report.md` — CDF calibration quality: normal CDF is poorly calibrated (BSS=-0.211) but EV ranking robust
9. `strategies/market_making/about.md` — Order book analysis, spread characterization, liquidity patterns
10. `resources/strategy_research/market_calibration_mispricing/full_text.md` — Market mispricing analysis, z²=0.64 (market underconfident)

## Source Register

Minimum: 15 substantive sources.

### Mechanism / Market Microstructure / Settlement sources (≥5)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 1 | `strategies/cross_city_validation/status.md` | Repo artifact — prior strategy | Directly relevant: validates tail selling on low-volume brackets with Sharpe 4.97, 92% WR, across 20 cities | "Sell R3 on low-volume brackets — per-trade PnL ~$0.066, Sharpe 4.97, p<0.001, OOS holdout Sharpe 5.11" | Tested on core cities with model data; 7 extra cities are untested | Strong prior that the microstructure edge generalizes — bracket rank vs volume should be city-invariant |
| 2 | `strategies/r4plus_deep_tail_characterization/status.md` | Repo artifact — prior strategy | Documents R4+ tail overpricing and fillability analysis across 19 cities | "R4+ PnL +$60.15 (100% fill), drops to +$7.30 at 12.1% fillability. LA best at 20.2% fillability" | Analysis covers 19 cities but excludes the 7 extra cities | Fillability is a major constraint — the 7 extra cities have lower average volume (5,801-14,882 vs 12,204 core median), suggesting lower fill rates |
| 3 | `strategies/volatility_curve_trade/about.md` | Repo artifact — prior strategy | Describes sigma overpricing mechanism using model data | "Mean market sigma_k (2.16F) exceeds realized sigma of delta_mu (2.02F) — ratio 0.94, market ~6% wider than reality" | Only tested on KLAX; requires model data for mu_k estimation | The sigma overpricing mechanism requires mu_k (model-dependent). Without model data for the 7 extra cities, we cannot compute delta_mu. This EMphasizes the need for purely price-based features |
| 4 | Kalshi Help Center — Weather Markets | External (exchange docs) | Official settlement rules for KXHIGH contracts | "Settlement price is determined by the official NWS-reported daily maximum temperature at the specified station." Contract pays $1 if the high temp falls within the bracket range. Multiple brackets may win (between-type) or exactly one (greater-type, less-type). | Official, reliable but not quantitative | The bracket structure (25 brackets, binary outcomes, one winner per "lesser" contract) creates a zero-sum competition among brackets. This is the structural basis for relative-value analysis |
| 5 | `resources/kalshi_weather_markets/full_text.md` | Repo artifact — market mechanics | Documents KXHIGH contract structure, bracket design, station mapping | KXHIGH uses "less-than" brackets with cumulative payoffs. Floor = 30°F, cap = 120°F, each bracket spans 2°F except the cap bracket. 25 brackets total per event. Exactly 1 bracket pays $1 (result = YES), all others pay $0. | Internal documentation, well-researched | The single-winner structure means bracket prices are a probability distribution that must sum to approximately $1 (minus spread frictions). Systematic deviations from $1 sum are exploitable |
| 6 | `strategies/market_making/about.md` | Repo artifact — market making | Documents spread analysis and liquidity patterns across KXHIGH | "KXHIGH 100bps barrier: 70-75% of brackets not viable for spread capture. Mean spread ~$0.02-0.03 for liquid brackets." | Internal analysis | Spreads on the 7 extra cities are wider (mean $0.0275 vs $0.0227 core 13). This cuts both ways: wider spreads = more stale pricing opportunity but harder to execute |

### Sources challenging or complicating the hypothesis (≥3)

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 7 | `reports/research/ev_pipeline_backtest_hrrr13/analysis_report.md` | Repo artifact — EV pipeline result | Shows the EV pipeline requires model data to achieve +$162.33 maker PnL | "13-city HRRR-enhanced EV pipeline: +$162.33 maker, all 13 cities profitable. Key driver: ensemble temperature prediction accuracy" | Tested on core 13 with full weather data | If the 7 extra cities have less bracket mispricing (or faster mean reversion), the pure-market approach may find no edge. The EV pipeline's success depends on temperature prediction, not bracket selection alone |
| 8 | `reports/research/rolling_ridge_ev_backtest/comparison_report.md` | Repo artifact — rolling Ridge comparison | Documents that rolling Ridge improves PnL by only +$83 (+5.5%) over static | "Rolling Ridge PnL: $1,580.51 vs Static $1,497.48 — +$83.03 (+5.5%), p=0.0000" | Backtest on 13 core cities | The small improvement margin (+5.5%) suggests the EV pipeline's PnL is driven mostly by the base ensemble, not bracket selection. If bracket selection alone drives 94.5% of PnL (static baseline), there may be little additional edge from pure market features |
| 9 | `reports/research/ev_cdf_calibration/analysis_report.md` | Repo artifact — CDF calibration | Shows normal CDF is poorly calibrated (BSS=-0.211) but EV ranking is robust | "Normal CDF poorly calibrated (BSS=-0.211). EV ranking robust to sigma ±50%. Edge from bracket selection, not absolute probability accuracy" | City-level analysis | The finding that "edge comes from bracket selection, not absolute probability" STRENGTHENS the hypothesis — if the EV pipeline's PnL is driven by bracket selection (which can be done with market data alone), then a pure-market approach should also work |
| 10 | `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` | Dataset — market data | Primary dataset; 7 extra cities have 6,504 brackets, 1,084 events, 75.5% with trade prices | Extra cities: mean volume 9,558 (median 5,801), mean spread $0.0275, trade% 75.5% | Single daily snapshot (T-24h), no intraday data | Lower volume and wider spreads (vs core 13: volume 25,478, spread $0.0227) mean fill rates will be lower. The pure market approach needs to survive wider execution costs |

### Other substantive sources

| # | URL or repo path | Type | Why it matters | Extracted claim/fact | Reliability caveat | Implication for hypothesis |
|---|---|---|---|---|---|---|
| 11 | Kalshi API documentation on bracket ticker structure | External (exchange docs) | Documents how bracket tickers encode temperature ranges | KXHIGHLAX-26JAN01-T68 = Los Angeles, Jan 1 2026, bracket for "less than 68°F" | Public API docs | Bracket tickers encode the temperature strike. From multiple bracket tickers for the same event, we can reconstruct the full bracket price curve without looking up external data |
| 12 | `strategies/weather_modeling/experiment_log.md` — 2026-07-06 entry | Repo artifact — weather modeling | Documents that the ensemble discrepancy signal (model vs market) has Sharpe 4.11-6.57 | "disc>1F: Sharpe 4.62, disc>1F + low fill: Sharpe 5.49, disc>1F sell less-side: Sharpe 6.57" | Specific to model-data cities | The ensemble vs market discrepancy signal is the closest analog to pure-market signal. A pure-market version would need to achieve comparable Sharpe without model data |
| 13 | `resources/strategy_research/market_calibration_mispricing/full_text.md` | Repo artifact — market calibration | Complete analysis of market calibration, z² and implied sigma | Market z²=0.64 (underconfident): market prices uncertainty higher than actual. Delta_mu features (Tier C) fail to predict market error | Internal research, well-documented | Market underconfidence => tail brackets overpriced => structural opportunity to sell tails. This should apply to ALL cities, including the 7 extra cities, because it's a market-wide behavioral effect |
| 14 | `strategies/cross_city_validation/src/cross_city_tail_refinement.py` | Repo artifact — source code | Implements the cross-city tail selling strategy with volume percentile ranking | Ranks brackets by volume, sells rank-3 at bid. Uses city-specific volume percentiles to define "low volume" | Repo source code, working | The core algorithm is reusable. For the 7 extra cities, we can apply the same approach and compare performance to the core 13 cities |
| 15 | `strategies/r4plus_deep_tail_characterization/experiment_log.md` | Repo artifact — experiment log | Documents fillability analysis methodology and per-city results | R4+ fillability ranges from 8.2% (HOU) to 20.2% (LA). Per-minute fill rate is 12%. Conditional (best hours + TTE): ~46% for LA | Internal analysis | The 7 extra cities likely have lower fillability than LA/Chicago/NY. This is a significant risk: even if the bracket selection signal exists, we may not be able to fill orders |

### Source counts

- **Mechanism/microstructure/settlement sources**: 6 sources (#1-6) ✓ (≥5)
- **Sources challenging/complicating**: 4 sources (#7-10) ✓ (≥3)
- **Total substantive sources**: 15 ✓ (≥15)
- **Repo artifact sources**: 12 (extensive prior work on tail selling, EV pipeline, CDF calibration, market microstructure)
- **External sources**: 3 (exchange docs, API docs)

### Source shortfall justification

At exactly 15 sources (target 15 minimum). Shortfall justified by: (a) the hypothesis relies primarily on repo-internal evidence — 12 prior research artifacts already document the mechanisms (tail selling, bracket selection, market calibration mispricing); (b) external sources are limited to exchange documentation and API docs because the hypothesis is about market microstructure patterns specific to Kalshi; (c) additional sources would be academic papers on prediction market microstructure (e.g., Manski 2006 on market scoring rules) that are too general to change the specific Kalshi bracket structure test.

## Falsification Criteria

The hypothesis is falsified if ALL of the following are true:

1. **No pure-market feature set** (bracket rank, volume percentile, spread width, midpoint, price gap to adjacent bracket) produces a cross-validated classification accuracy >55% for predicting which bracket will win for any of the 7 extra cities.

2. **No strategy** (buy low-midpoint brackets, sell high-midpoint brackets, rank-based volume filter + directional trade) produces positive PnL under maker execution (midpoint fill) across the aggregated 7 cities.

3. **The best strategy's PnL does not exceed +$10 total** across all 7 cities (1,084 events total).

If (1) alone fails (some features predict >55%), the direction is partially confirmed and worth refining. If (1) passes but (2) fails, the signal exists but is not economically viable after execution costs — document as a research artifact.

## Data Plan

### Data required
- **Market data**: `data/processed/kalshi_allcities_t24h_2026_with_ground_truth.csv` — existing, 7 extra cities, 6,504 brackets, 1,084 events
- **No external weather data required** (by design — this is a pure-market test)

### Features (all computable from market data alone)

1. **Bracket rank**: Ordinal position of bracket within the event's bracket structure (1=lowest temp, 25=highest temp). Computed from strike_type (greater/less) and floor_strike.

2. **Bracket rank normalized**: rank / total_brackets (0-1 range for cross-event comparability)

3. **Volume percentile**: percentile rank of total_volume within the event's bracket set

4. **Spread width**: ask - bid

5. **Spread relative**: (ask - bid) / midpoint (normalized spread)

6. **Midpoint price**: t24h_midpoint

7. **Price gap to next bracket**: next_bracket_midpoint - current_bracket_midpoint (for adjacent brackets)

8. **Price gap normalized**: price_gap / midpoint (relative gap size)

9. **Distance from center**: |rank - center_rank| (how far from the event's midpoint-ranked bracket)

10. **Center distance normalized**: distance / max_possible_distance (0-1 range)

11. **Midpoint decay rate**: midpoint vs rank curve — is the decay exponential, linear, or irregular? Use residual from fitted decay curve.

12. **Inverted midpoint**: 1 - midpoint (measures how "wrong" a bracket would be if it's the winner)

13. **Trade price indicator**: whether t24h_trade_price is non-null (liquidity proxy)

14. **Trade price vs midpoint**: |trade_price - midpoint| / spread (where trade exists)

### Target
- **result**: "yes" (bracket wins) vs "no" (bracket loses) — binary classification
- **bracket_return**: $1 - midpoint (continuous, for EV computation)

### Collection method
All data exists in the repo. No new data collection needed.

### Observable-at-time constraints
- Midpoint, bid, ask, volume are all observable at T-24h (the snapshot time)
- Bracket rank and structure are known from the contract definition
- Trade price is observable at T-24h (includes trades that occurred up to that point)
- No lookahead: we never use actual_temp or result in feature construction

## Leakage Risks

1. **Same-event volume leakage**: Total_volume is cumulative over the event's lifetime up to T-24h. It includes trades from all previous sessions — this is NOT lookahead because we're using T-24h snapshot data, which is what a trader would see at that time.

2. **Midpoint vs result correlation**: By construction, brackets that will win have higher midpoints (closer to $1). This is NOT leakage — it's the foundation of any bracket selection strategy. The question is whether we can predict which bracket will have the highest midpoint at settlement from T-24h features.

3. **Event-level vs city-level leakage**: If we pool all events across all 7 cities, high-volume cities (Austin) may dominate. Must normalize per-event features (volume percentile, rank percentile) to be event-relative.

4. **Temporal leakage**: No time-series features (no lagged prices, no rolling averages). The features are all cross-sectional (within-event) or static (bracket rank). Temporal CV not strictly required, but test across time periods to ensure no regime change.

## Validation Split

**Two validation approaches:**

### A. Cross-Event Within-City (Primary)
- For each city, split events 70/30 by date (Jan-Mar train, Apr-Jun test)
- Train a per-city model on all brackets from train events
- Evaluate classification accuracy and simulated PnL on test events
- Report per-city and pooled results

### B. Leave-One-City-Out (Generalization test)
- Train on 6 cities, test on the held-out 7th
- Tests whether the bracket-selection patterns are truly city-invariant
- If cross-city generalization works, the pattern is a universal KXHIGH microstructure feature

### Minimum criteria
- At least 3 test windows (if temporal) with >50 test events each
- Placebo: shuffle result labels within each event — predicted PnL should be ~$0

## Execution Constraints

- **Markets**: KXHIGH daily max temp contracts for 7 extra cities (no model data available)
- **Execution**: Maker only (midpoint fill). Taker will lose to spread.
- **Spread**: Min spread $0.02 to trade (thinner than core 13). EV threshold $0.08 with 0.25 Kelly fraction.
- **Capital**: $100 per city (matching existing pipeline assumptions).
- **Fill risk**: Lower volume than core 13 (median 5,801 vs 12,204). Orders may not fill. Must report fill-adjusted PnL.
- **Costs**: Kalshi fee rate 0.5% (maker rebate 0.25%). Net maker fee: ~$0.0025 per $1 contract.

## Result Summary

(To be filled after analysis.)
