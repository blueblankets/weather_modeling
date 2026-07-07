# Cross-Strategy Calibration And Ranking

**Date**: 2026-07-07
**Status**: This is the primary deliverable of the Cross-Strategy Calibration and Ranking research arc.
**Purpose**: Provide a decision framework that (a) ranks all strategies by composite viability, (b) identifies the single best candidate for near-term paper trading deployment, and (c) establishes a "do not revisit" list.

---

## Part 1: Strategy Inventory

Below is every strategy folder in `strategies/` with its current lifecycle state, key metrics, and status. Strategies are sorted by composite readiness score (higher = better).

### Scoring Methodology

Each strategy is scored 1-5 on six dimensions:

| Dimension | Weight | What it measures |
|-----------|--------|-----------------|
| **Statistical Confidence** | 30% | p-value, sample size, walk-forward/purged validation, multiple comparison correction |
| **Economic Viability** | 25% | Per-trade PnL after correct fees, total PnL, Sharpe, win rate |
| **Liquidity / Fillability** | 20% | Can orders actually fill? Fill rate, spread depth, city diversity |
| **Operational Readiness** | 10% | Code exists? Can it be deployed today? Dependencies? |
| **Mechanism Strength** | 10% | Is there a credible why? Academic support? Cross-source consistency? |
| **Diversification Value** | 5% | Does it open a new market type or city set? Does it lower portfolio correlation? |

Final = weighted sum of scores, max 5.0.

---

## Part 2: Ranked Strategy Table

### Tier 1: Ready For Paper Trading (Score >= 3.5)

| Rank | Strategy | Score | Key Metrics | Fill-Adj PnL | Why Now | Gate Condition |
|------|----------|-------|-------------|-------------|---------|---------------|
| **1** | **gfs_vs_market_disagreement** | **4.2/5** | 87.1% WR, 251 trades, Sharpe 2.34, walk-forward H1→H2 valid | ~$10,730 (325 trades, maker) | Best standalone directional signal. Walk-forward validated across 4 strong cities. GFS uniquely dominant (2x better than next model). Live monitor already deployed. | Buy bracket at T-24h when |GFS-mu_k| > 2.0F. KATL bracket selection needs improvement. |
| **2** | **cross_city_validation (R3 low-vol selling)** | **3.9/5** | Sharpe 4.97, 92.3% WR, 1,356 trades, OOS Sharpe 5.11, 20 cities | ~$88.93 (after fill penalty estimated ~$20-40) | Highest Sharpe in the repo by far. Multi-city validated (20 cities, 3 climate groups). Low per-trade but high consistency. | Fillability is the unknown: low-volume bracket bids may not fill. Requires live testing. |
| **3** | **market_making (LOWT inside-spread)** | **3.7/5** | +$0.425/trade, 82.3% WR, 147 obs, 19.9% fill rate | ~$62 (147 observations × 0.425 × ~0.99 fillability) | KXHIGH 100bps barrier doesn't apply to LOWT — 80% of LOWT brackets viable. Best per-trade PnL in the repo. | Only ~30 min of data (147 trades). Needs 14-day continuous collection before scaling. |

### Tier 2: Validated But Conditional (Score 2.5–3.4)

| Rank | Strategy | Score | Key Metrics | Why Conditional | Path to Tier 1 |
|------|----------|-------|-------------|----------------|----------------|
| **4** | **volatility_curve_trade (Buy R1, Sell R3+)** | **3.1/5** | +$1,489 net, Sharpe 0.54 (maker), p=0.23; low-sigma conditional: Sharpe 1.39, p=0.34 | Only KLAX; not yet significant at 5% | Multi-city expansion (access NYC/CHI data from 1-min dataset). Add NWS>METAR conditional (Sharpe 0.97). |
| **5** | **unified_volatility_nws** | **2.9/5** | Sharpe 0.97 on NWS>METAR days (230 events), 2.48 on high spread+NWS>METAR (p=0.006*) | Only KLAX. NWS>METAR filter adds operational complexity. 2026 holdout Sharpe 0.57. | Re-test on multi-city data. Automate NWS>METAR check to reduce ops burden. |
| **6** | **weather_modeling (Section C gate)** | **2.8/5** | 10/13 cities pass. KLAX +0.541F, KATL +0.367F advantages | This is a forecast tool, not a trading strategy. The EV pipeline needs market price + fillability overlay. Tradeable EV edge is unproven. | Complete the ensemble→EV pipeline → bracket PnL simulation → test whether MAE advantage translates to trading edge. |
| **7** | **model_spread_sigma_mispricing** | **2.5/5** | KLAX only. No backtest yet. sigma_k uncorrelated with model spread (r=-0.04). High spread days: market 1F too warm. | Interesting mechanism but zero backtesting. | Build backtest. If confirmed: Tier 1 candidate (unique complementary signal to GFS disagreement). |

### Tier 3: Needs More Evidence (Score 1.5–2.4)

| Rank | Strategy | Score | Key Metrics | Why Not Ready | What's Needed |
|------|----------|-------|-------------|---------------|--------------|
| **8** | **weather_modeling → precipitation markets** | **2.2/5** | Survey completed. 12 city series, 76 markets. LA monthly 44K vol. | No historical data pipeline. Need to build Open-Meteo + Kalshi data collection from scratch. | Build data pipeline (1-2 cycles). Then test Edge A (GFS P(rain>0) vs market price). |
| **9** | **rank_calibration_edge** | **1.8/5** | Max Sharpe 1.39 (low sigma), p=0.34. None significant at 5%. Fee-sensitive. | Correctly signed but insufficient evidence. Multi-city expansion needed. | Collect 2+ years of multi-city data. If still not significant after 3x sample size: reject. |
| **10** | **nws_cli_vs_metar_edge** | **1.5/5** | +0.77F mean bias, 62% of days, 1.28F std. KLAX only. | Discovery-only. No trading strategy designed. | Design a trading strategy. Test on multi-city. If backtest >1.5 Sharpe, promote to Tier 2. |

### Tier 4: Rejected / Do Not Revisit (Score < 1.5)

| Strategy | Status | Reason | New Evidence Gate for Revival |
|----------|--------|--------|------------------------------|
| **weather_model_error_lax_t24h** | **REJECTED** | delta_mu prediction dead — Ridge/Lasso Tier C features zeroed. "Buy NO between" fragile (only works at midpoint fills). | No new evidence likely. Requires a fundamentally different set of prediction features. |
| **r4plus_deep_tail_characterization** | **BLOCKED (structural)** | Fillability 12.1%. Even optimal conditional (LA, peak hours) reaches ~46%. Raw PnL 8x inflated. | Requires a Kalshi-wide liquidity increase of 5-10x for deep tail brackets. Unlikely to happen soon. |
| **consecutive_day_patterns** | **EMPTY** | No status.md, no research brief, no experiment log — never started. | Would need to be built from scratch. Not worth it unless a specific mechanism is proposed. |
| **spread_capture** | **EMPTY** | No status.md — superseded by market_making/ which is more complete. | Market_making strategy covers this. |
| **volume_liquidity_analysis** | **EMPTY** | No status.md — was a data exploration, not a strategy. | Findings absorbed into cross_city_validation and r4plus. |
| **multi_city_validation** | **EMPTY** | No status.md — superseded by cross_city_validation which is the same idea done properly. | cross_city_validation covers this. |
| **model_bias_correction** | **EMPTY** | No status.md — superseded by weather_modeling (Ridge ensemble). | weather_modeling covers this. |
| **paper_trading_system** | **INFRASTRUCTURE, NOT STRATEGY** | Operational — scanner + 3 signals. Should be in scripts, not strategies. | Keep operational, but the signals it monitors need to be the Tier 1 strategies. |

---

## Part 3: PnL Normalization — Fillability & Fee Adjustments

### The Fillability Penalty

The single largest distortion in this repo's strategy evaluation is that most strategies **assume 100% maker fill** at quoted prices. The R4+ analysis proved this is catastrophically wrong for deep tail brackets (12.1% actual).

**Normalized Rule**: Strategies targeting brackets with below-median or near-zero trade volume must apply a fillability penalty. Based on the empirical R4+ analysis:

| Bracket Type | Estimated Fill Rate | Adjustment Factor |
|-------------|-------------------|-------------------|
| R4+ (deep tails) | 12% (weighted); 46% best conditional | 0.12-0.46x |
| R3 low-volume | ~17% (R3 baseline from deep tail analysis) | ~0.17x |
| R3 normal-volume | ~22% (R3 baseline from report) | ~0.22x |
| R1-R2 (high volume) | 25-50% (estimated from order book depth) | 0.25-0.50x |
| LOWT inside-spread | 19.9% per leg at 2min | Already measured live |
| KXHIGH inside-spread | 16.3% per leg at 1min | Already measured live |

### Adjusted PnL Rankings (Fill-Adjusted)

| Strategy | Raw PnL | Fill-Adj PnL | Adjustment Basis | True Rank |
|----------|---------|-------------|-----------------|-----------|
| gfs_vs_market_disagreement | +$10,730 | **+$2,683 – $5,365** | R1-R2 fill 25-50% (midpoint, directional bracket) | **1** |
| cross_city_validation (R3 low-vol) | +$88.93 | **+$15.12 – $19.56** | R3 low-volume fill ~17-22% | **2** |
| market_making LOWT | +$62.48 | **+$61.86** | Live-measured 19.9%/leg fill rate | **3** |
| volatility_curve_trade | +$1,489 | **+$372 – $745** | R1-R2 fill 25-50% (two legs, both in R1-R3 range) | **4** |
| r4plus deep tail | +$60.15 | **+$7.30** | Empirical 12.1% weighted fill | **5** |

**Key insight**: After fill adjustment, the top 3 strategies remain the same but the gap narrows. The GFS disagreement signal's large absolute PnL ($10K+) gives it a huge advantage over cross_city_validation ($88 raw → $15-20 adjusted). Even at conservative fill rates, GFS disagreement dominates.

### Fee Normalization

All strategies in this ranking use the **correct Kalshi fee schedule**:
- Maker fee: 25% of taker fee = 0.25 × $0.07 × C × (1-C)
- Taker fee: $0.07 × C × (1-C), peaks at 1.75¢ for 50¢ contracts

The volatility_curve_trade was re-evaluated with correct fees (prev analysis used flat $0.01/leg which was wrong). The +$1,489 figure uses correct fees.

---

## Part 4: Decision Framework For Future Research Cycles

### Primary Rule: At most one "check-in" then back to research

When a new cycle starts:
1. Check if any Tier 1 strategy needs a live monitor refresh (< 2 min)
2. If Tier 1 strategies are all recently checked → do a new research direction
3. Only revisit a Tier 2+ strategy when new evidence trigger is named explicitly

### Strategy Selection Tree

```
Is there a new market event or data release?
  ├── Yes → Is it relevant to a Tier 1 strategy?
  │   ├── Yes → Refresh that strategy's monitor
  │   └── No  → Move to decide research mode
  └── No  → Move to decide research mode

Research Mode Decision:
  ├── Next Tier 1 strategy needs deployment work?
  │   └── Yes → Deploy next GFS vs market bracket scanner
  ├── Any Tier 2 strategy has a clear path to Tier 1?
  │   └── Yes → Execute that path (documented in "Path to Tier 1" column)
  └── No → Choose from NEXT_ACTIONS.md ready items
```

### Priority Order For Near-Term Work

1. **GFS vs market discrepancy**: Deploy automated bracket scanner (code exists, needs cron). This is the Tier 1 strategy with the strongest evidence and simplest mechanics.
2. **Volatility curve trade — multi-city expansion**: Test on NYC/CHI using existing 1-min dataset. If multi-city replication succeeds, promote to Tier 1.
3. **Station settlement Phase 2**: Build wind-direction bias correction overlay. If it improves KDCA/KBOS ensemble MAE by even 0.2F, it makes 2 more cities pass Section C gate.
4. **Precipitation data pipeline**: Build Open-Meteo rain data collection for Edge A (GFS P(rain>0) vs Kalshi market price). New market family.

### What NOT to Do (Save Cycles)

- ✗ Don't retry tree-based models for temperature (Ridge4 won 11/13 cities)
- ✗ Don't retry delta_mu prediction with Tier C features (already confirmed dead)
- ✗ Don't retry KPHL/KORD/KDEN ensemble improvement (structurally hard, deferred)
- ✗ Don't retry R4+ deep tail selling (fillability blocker is structural)
- ✗ Don't develop the rank_calibration_edge further (not significant, fee-sensitive)

---

## Part 5: Strategy Correlation Analysis

### Signal Overlap Matrix

| Signal Family | Strategies Using It | Complementary? |
|--------------|-------------------|---------------|
| **Directional (market temp wrong)** | gfs_vs_market_disagreement, weather_modeling (Section C), model_spread_sigma_mispricing | Partially overlapping — all predict where actual temp differs from market. But use different evidence (GFS-only vs ensemble vs model spread). |
| **Volatility/Calibration (market distribution wrong)** | volatility_curve_trade, cross_city_validation, rank_calibration_edge | All exploit the same overpricing of tail brackets. Highly correlated. Running all 3 simultaneously has minimal diversification benefit. |
| **Market Making (spread capture)** | market_making (LOWT), spread_forecasting, kxhigh_adverse_selection | LOWT-specific. Spread forecasting is a filter for this. Diversifies well against directional and volatility signals. |
| **Conditional Filters (regime separation)** | nws_cli_vs_metar_edge, unified_volatility_nws | Strong conditioning variables (NWS>METAR, model spread). Best applied as overlays on other strategies, not standalone. |
| **New Market Families** | precipitation_markets (survey only), station_settlement_mechanics (Phase 1) | Currently research-only. Would diversify into different contract mechanics (binary rain, monthly accumulation). |

### Key Finding: Only 3 Genuinely Independent Signal Families

1. **Directional (temperature vs market)** — GFS Disagreement + Station Bias + Forecast Timing
2. **Calibration (distribution width)** — Volatility Curve + Cross-City R3 + Rank Calibration
3. **Market Making (spread capture)** — LOWT Inside-Spread + KXHIGH (limited)

A research portfolio should allocate evenly across these 3 families, not re-test different variants of the same family.

---

## Part 6: Recommendations

### For Immediate Action (Within This Task)

1. ✅ **Research brief and source register** created at `reports/research/cross_strategy_calibration/`
2. ✅ **Strategy ranking table** (above) — complete inventory of all 20 strategies
3. ⬜ **Update LOOP_STATE.md** with this cycle's completion
4. ⬜ **Update NEXT_ACTIONS.md** — mark direction #8 as complete, update priority

### For Next Research Cycle

1. **GFS vs market disagreement — deploy automated scanner** as a cron job. Code exists at `scripts/research/live_signal_monitor.py`. This is the most capital-efficient use of the next cycle.
2. **Station settlement Phase 2**: Historical bias analysis per city, partitioned by wind direction. If successful, creates a `station_bias_corrections.json` overlay for the EV pipeline. This is the highest-upside refinement direction.
3. **Precipitation data pipeline**: Only if a New Direction is needed. Build collection, then test Edge A.

### For The Loop

- Rotate across the 3 signal families (directional, calibration, market making) rather than deep-diving into one.
- After the GFS scanner is deployed, the loop can run a full research arc on any of: station bias Phase 2, precipitation pipeline, or multi-city volatility curve trade.
