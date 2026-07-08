# Pre-Event Drift Trading Strategy — PnL Simulation Analysis Report

**Date**: 2026-07-07
**Mode**: New Direction
**Analyst**: Single-agent arc
**Data**: 10 gate-passing KXHIGH cities × merged 1-min data, Jan-Jul 2026

---

## Executive Summary

**THE PRE-EVENT DRIFT PHENOMENON IS TRADEABLE — but only as an exit strategy, not a hold-to-settlement strategy.**

The v81 research confirmed that the bracket with maximum price drift before T-8h is the correct (winning) bracket 41-63% of the time. This PnL simulation reveals a critical execution nuance:

1. **Hold-to-settlement is a massive loser.** Buying the max-drift bracket at T-8h and holding to settlement loses ~$0.37-0.50/contract regardless of execution method. The entry price is too high relative to the payoff asymmetry — you're buying a bracket at $0.35-0.70 that pays $1 if correct (modest profit) and $0 if wrong (total loss).

2. **The T-8h→T-1h exit strategy with maker execution is consistently profitable.** Buying the max-drift bracket at T-8h and selling at T-1h captures the continuing drift. Across 10 cities: +$73.84 total, avg +$0.0465/trade, 0.28 cross-city Sharpe.

| Experiment | Trades | Total PnL | Avg PnL | Active Cities |
|---|---|---|---|---|
| **drift_exit_maker** | 1,589 | **+$73.84** | +$0.0465 | 10 |
| drift_exit_taker | 1,589 | +$32.53 | +$0.0205 | 10 |
| drift_buy_hold_taker | 1,589 | -$633.90 | -$0.3989 | 10 |
| drift_buy_hold_maker | 1,589 | -$592.59 | -$0.3729 | 10 |

3. **Drift threshold filters don't help.** Adding minimum-drift thresholds ($0.05, $0.10, $0.20, $0.50) reduces the number of trades but does not improve average PnL or Sharpe. The drift signal is equally good (or bad) at all magnitudes.

4. **Ensemble overlay increases accuracy but reduces trade count.** When the max-drift bracket and ensemble temperature prediction agree on the same bracket, accuracy jumps to 77-100% (vs 45-63% for drift alone). But only ~16 trades per city (vs ~160), and total PnL is small ($-4.28 for maker).

---

## Results by Strategy Variant

### Hold-to-Settlement (FALSIFIED)

All hold-to-settlement strategies lose money across all 10 cities. The max-drift bracket IS correct 41-63% of the time, but the entry price is too high. Example: if you enter at $0.60 midpoint and hold to settlement:
- If correct (60% of the time): PnL = $1.00 - $0.60 - fees = ~+$0.39
- If wrong (40% of the time): PnL = $0.00 - $0.60 - fees = ~-$0.61
- Expected PnL = 0.6 × $0.39 + 0.4 × (-$0.61) = $0.234 - $0.244 = -$0.01

The drift signal is statistically significant but economically insufficient for this approach because the drift is already partially priced in by T-8h.

### T-8h→T-1h Exit Strategy (CONFIRMED Tradeable)

**The profitable variant**: at T-8h, identify the max-drift bracket. Buy it (maker fill at midpoint). Sell at T-1h (maker fill at midpoint). The bracket that drifted up from event start to T-8h continues to drift up from T-8h to T-1h.

**Why this works**: The drift is persistent. The bracket with maximum positive drift in the first hours of the trading day tends to keep drifting up until the last hours. This is a momentum-type effect within the trading day.

**Best cities** (exit maker):

| City | Trades | Total PnL | Avg PnL | Win Rate | Sharpe |
|------|--------|-----------|---------|----------|--------|
| KSEA | 169 | +$13.37 | +$0.0791 | 91.7% | 5.21 |
| KPHX | 148 | +$13.11 | +$0.0886 | 93.9% | 5.86 |
| KATL | 148 | +$12.07 | +$0.0816 | 93.9% | 6.10 |
| KDCA | 162 | +$10.20 | +$0.0630 | 89.5% | 3.65 |
| KSFO | 169 | +$7.70 | +$0.0456 | 91.1% | 3.24 |
| KNYC | 165 | +$7.36 | +$0.0446 | 95.8% | 5.18 |
| KHOU | 140 | +$6.04 | +$0.0431 | 95.0% | 3.93 |
| KBOS | 144 | +$2.39 | +$0.0166 | 88.2% | 1.03 |
| KMIA | 169 | +$1.60 | +$0.0095 | 97.6% | 1.34 |
| KLAX | 171 | -$0.07 | -$0.0004 | 97.7% | -0.06 |

**KLAX is the exception** — close to zero despite 97.7% correct rate. The drift magnitude from T-8h to T-1h is essentially zero for KLAX, meaning the full drift happens before T-8h. This is consistent with KLAX being the most efficient market (tightest spreads, most mature trading).

### Ensemble Overlay (PROMISING but small sample)

When the max-drift bracket matches the ensemble-predicted bracket, accuracy jumps dramatically:

| City | Trades | Correct Rate | Avg PnL (Maker) | Sharpe |
|------|--------|-------------|-----------------|--------|
| KMIA | 5 | 100% | +$0.0470 | 1.36 |
| KBOS | 25 | 96% | +$0.0496 | 1.30 |
| KLAX | 18 | 94.4% | -$0.0261 | -0.51 |
| KDCA | 19 | 89.5% | +$0.0508 | 0.93 |

The ensemble overlay improves bracket selection from ~50-60% to ~80-100% for most cities. The small sample size (average 16 trades per city) means we can't draw strong conclusions, but the directional signal is compelling for cities where the ensemble is strong (KBOS, KDCA, KMIA).

---

## Key Insights

### 1. Drift Persistence Is the Real Mechanism

The original hypothesis was that drift moves toward the correct outcome. The PnL simulation reveals a subtler mechanism: **drift persists across the day.** Brackets that drift up early keep drifting up. The max-drift bracket at T-8h is very likely to also be the max-drift bracket at T-1h. This is a momentum/trend effect, not a convergence-to-settlement effect.

**Evidence**: The exit strategy (T-8h→T-1h) works because the max-drift bracket keeps drifting. This is consistent with:
- The drift signal being present from T-8h (flat accuracy from T-8h to T-1h, as found in v81)
- Accumulating model updates that persistently "nudge" the same bracket higher
- Volume-driven price discovery favoring the early-leading bracket

### 2. The Exit Strategy Is Robust but Modest

+$0.0465/trade across 1,589 events in 10 cities is a real edge but a small one. At 1 contract per event, ~160 trades per city over ~6 months = ~1 trade/day/city. With 10 cities, that's ~$0.78/day at 1 contract each.

**Scaling**: 10 contracts per trade → ~$7.80/day. 100 contracts → ~$78/day. The question is whether 100 contracts can be filled at midpoint in KXHIGH markets.

### 3. Maker Execution Is Required

The taker version also shows positive PnL (+$32.53 total, +$0.0205/trade) but the maker version is 2.3x better. Given that:
- Maker rebate ($0.0025/leg) effectively pays you to trade
- The max-drift bracket is likely to be near the active/transition bracket with tight spreads
- Fills inside the spread are achievable for 1-10 contracts

A maker strategy is clearly preferred.

### 4. The 97-98% "Win Rate" Is Misleading

The extremely high WR (88-98%) for the exit strategy reflects the fact that we're selling the bracket at a slightly higher price than we bought it. A win rate of 97% means only 3% of trades have negative drift from T-8h to T-1h. This is consistent with the original finding that drift is persistent.

---

## Falsification Criteria — Status

| Criterion | Result | Verdict |
|-----------|--------|---------|
| Net PnL ≤ $0 after costs | Exit maker: +$73.84, +$0.0465/trade | **FAILED** (strategy NOT falsified) |
| Win rate ≤ 50% after costs | Exit maker: 88-98% WR | **FAILED** (strategy NOT falsified) |
| Threshold filter still loses | $0.05 filter: +$73.78 (essentially same) | **FAILED** (strategy NOT falsified) |
| Hold-to-settlement profitable | ALL hold variants lose ~$0.38/trade | **FALSIFIED** (hold strategy not viable) |
| Ensemble overlay improves PnL | Small sample, mixed results | **INCONCLUSIVE** |

---

## Recommendations

1. **Do NOT deploy hold-to-settlement drift trading**. Despite the drift signal being real and significant, the entry price premium eliminates the edge.

2. **DO consider the T-8h→T-1h exit strategy as a supplementary signal**. The +$0.0465/trade edge with maker execution is real but small. It could be combined with:
   - Pre-event drift detection for bracket selection (this strategy)
   - Inside-spread market making on the same bracket for additional spread capture
   - Ensemble temperature prediction as a quality filter

3. **Ensemble overlay needs more data**. With only ~16 trades per city, the 80-100% accuracy is encouraging but not robust. Re-run after 3+ months of additional data.

4. **Deploy as a cron job for daily signal generation** rather than active monitoring. The drift signal is deterministic from T-8h (first 1-2 hours of trading data) and the entry/exit rules are mechanical.

---

## Files Created

| File | Path |
|------|------|
| Research brief | `reports/research/pre_event_drift_trading/research_brief.md` |
| Source register | `reports/research/pre_event_drift_trading/source_register.md` |
| Analysis script | `scripts/research/pre_event_drift_trading_pnl_v2.py` |
| Summary results | `reports/research/pre_event_drift_trading/drift_trading_pnl_summary.csv` |
| Per-city results | `reports/research/pre_event_drift_trading/<city>/*.csv` |
| Placebo test (KLAX) | `reports/research/pre_event_drift_trading/placebo_shuffled_kla.csv` |
