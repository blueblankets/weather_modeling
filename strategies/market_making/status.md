# Strategy Status

Status: researching — LOWT inside-spread is best candidate, needs Phase 1 validation

## Latest Finding (2026-07-06)

The inside-spread maker strategy on LOWT (daily min temp) brackets is the most promising candidate identified so far.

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
2. **Carry-to-settlement is NEVER profitable**: 0/270 KXHIGH + 0/302 LOWT observations
3. **Inside-spread on LOWT is the only viable path**: +$0.425 mean, 82.3% WR, but sample is small (147 trades)
4. **Estimated daily potential**: $60-400/day at realistic scale, needs validation

## Phase 1: Historical Validation (Current)

The estimates above come from ~30 minutes of live data — not enough. Phase 1 validates with more data:

- [ ] GCP VM running continuous collection (market_making_simulator.py --all --rounds 4000 --delay 30)
- [ ] Adverse selection check: do prices move against filled trades?
- [ ] Spread forecasting: can we predict >100bps spread windows?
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
3. Build spread forecasting model
4. If Phase 1 passes → build live tiny script
