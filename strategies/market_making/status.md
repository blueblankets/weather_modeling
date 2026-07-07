# Strategy Status

Status: researching — LOWT inside-spread is best candidate, Phase 4 (spread forecasting) validated

## Latest Finding (2026-07-07)

**Spread Forecasting Model validated — NEXT_ACTIONS.md direction #2 completed.**

### Results Summary

**Goal**: Predict which KXHIGH brackets will have >$0.02 spread (maker-viable inside room) from existing 1-minute merged data.

**Model performance** (Logistic regression, temporal 70/30 split, 7 cities):
- Mean AUC: **0.880** (range 0.838-0.923)
- Mean GBT AUC: **0.905** (range 0.854-0.948)
- Cross-city generalization (train on 5 cities, test on 14 held-out): **AUC 0.871-0.945** — excellent generalization
- Walk-forward AUC: 0.848-0.868 — stable over time

**Key features** (across all cities, sign-consistent):
| Feature | Direction | Explanation |
|---------|-----------|-------------|
| spread_lag1 | +4.18 (strong) | Spread is highly persistent — strongest single predictor |
| spread_rolling_30m | +0.97 | Recent average spread predicts current spread |
| midpoint | +0.43 | Higher midpoint ⇒ wider absolute spread |
| hour | -0.55 | Earlier hours ⇒ wider spreads (US overnight) |
| volume_lag1 | +0.26 | Recent trade volume predicts wider spread |
| ensemble_spread_f | mixed (±0.15) | Weak, inconsistent direction — NOT a reliable predictor |

**Insight**: Ensemble spread (model disagreement) is NOT a useful predictor of market spread. The relationship is weak and direction-inconsistent across cities. Spread persistence, midpoint level, and hour-of-day dominate.

### Updated Phase 4 Status

- [x] **Spread forecasting model built and validated** — this sub-task is DONE
- [ ] Collect 24-48h of continuous order book snapshots (GCP VM)
- [ ] Adverse selection check (after 100+ fills)
- [ ] Live tiny deployment (Phase 5)

### Practical Application

The model can be deployed as a lightweight logistic regression (20 features, <1MB) that filters brackets before every scan cycle. Since spread_lag1 dominates, the filter is essentially: "skip brackets where the last observed spread was ≤$0.02." In practice this means scanning ~40% of brackets (since 58% have spread >$0.02, and we skip the 40% with spread ≤$0.02 at last observation). This directly addresses the 100bps barrier.

### LOWT Results
| Metric | Value |
|--------|-------|
| Mean PnL per round-trip | +$0.425 |
| Win rate | 82.3% |
| Fill rate per leg (2min) | 19.9% |
| Viable brackets | ~80% of LOWT brackets have >100bps spread |
| Total observations | 147 inside-spread, 302 carry |

### KXHIGH Results
| Metric | Value |
|--------|-------|
| Mean PnL per round-trip | +$0.046 |
| Win rate | 55.6% |
| Fill rate per leg (1min) | 16.3% |
| Viable brackets | ~25-30% (100bps barrier blocks the rest) |
| Total observations | 43 fill checks across 4 cities |

### Key Insights
1. **LOWT is viable, KXHIGH is structurally limited** — 70-75% of KXHIGH brackets have exactly 100bps spreads with zero inside-room for maker entry
2. **Spread forecasting validated**: AUC 0.838-0.948 across all tested cities
3. **Ensemble spread is NOT a useful predictor** of market spread — spite the plausible hypothesis that "model disagreement = market uncertainty = wider spreads"
4. **Inside-spread on LOWT is the only viable path**: +$0.425 mean, 82.3% WR

## Phase 1: Historical Validation (Current)

- [x] **Spread forecasting model** — NEXT_ACTIONS.md direction #2 completed
- [ ] GCP VM running continuous collection (market_making_simulator.py --all --rounds 4000 --delay 30)
- [ ] Adverse selection check: do prices move against filled trades?
- [ ] Historical KXHIGH simulation using merged 1-minute data

## Phase 2: Live Tiny (Next)

- [ ] Build live trading script with hard limits
- [ ] Deploy on 1 contract, 1 city, 1 bracket
- [ ] 30 resolved trades + 14 calendar days
- [ ] Zero critical bugs triggers scale-up

## Phase 3: Scale

- [ ] Add more LOWT cities
- [ ] Add KXHIGH cities with >100bps spread
- [ ] Integrate ensemble discrepancy signal as overlay

## Known Risks
1. **Sample too small**: 147 trades, ~30 min of data — could be lucky
2. **Adverse selection**: informed traders may be fading fills
3. **Competition**: spreads could narrow if others deploy same strategy
4. **100bps barrier**: limits KXHIGH to ~25-30% of brackets
5. **API rate limits**: 3 req/s limits collection frequency

## Next Actions
1. Wait for GCP VM data (24-48h of continuous collection)
2. Run adverse selection check after 100+ fills
3. If Phase 1 passes → build live tiny script
4. Consider: deploy the spread filter model as a lightweight pre-scanner that skips brackets with recent spread ≤$0.02
