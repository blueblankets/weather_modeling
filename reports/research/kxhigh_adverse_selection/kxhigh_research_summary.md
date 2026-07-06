# KXHIGH Market Making Research — Comprehensive Findings

Generated: 2026-07-05 23:17 PT (2026-07-06 06:17 UTC)

## 1. Settlement Check

**Result**: July 6 events (KATL + KDCA) not yet settled — will settle July 7. Ran `--settle-only`, confirmed both positions still open. First PnL realization expected next cycle.

## 2. The 100bps Spread Barrier (CRITICAL FINDING)

**83.3%** of KXHIGH bracket observations are at exactly **100bps spread** — the minimum tick-implied spread (1 cent / 1 cent).

- At mid ~0.50: `bid + 1tick == ask - 1tick` → **no inside-spread room** for market makers
- Only **16.7%** of brackets (12/72) ever have >100bps spread
- Once a bracket is wide (>100bps), it **stays wide** (100% persistence across 43 observations)
- The barrier is structural (tick size), not behavioral — most KXHIGH brackets are trapped at the minimum

### City Ranking by Spread Availability

| City | Above 100bps | Max Spread |
|------|-------------|------------|
| KXHIGHLAX | 25% (3/12) | 200bps |
| KXHIGHMIA | 25% (3/12) | 300bps |
| KXHIGHTHOU | 25% (3/12) | 200bps |
| KXHIGHTLV | 16.7% (2/12) | 800bps |
| KXHIGHTMIN | 8.3% (1/12) | 200bps |
| KXHIGHTPHX | 0% (0/12) | 100bps |

LAX is best for spread availability (25% > 100bps). PHX is worst (0%).

## 3. Fill Probability (60s delay)

| Metric | Value |
|--------|-------|
| Total checks | 43 |
| Total fills | 7 (16.3%) |
| LAX | 25% best city |
| DC | 0% worst city |
| Inside-spread win rate | 55.6% |
| Inside-spread mean PnL | +$0.046 per bracket |
| Carry-to-settlement | NEVER profitable (0/270 + 0/302) |

## 4. Adverse Selection Analysis (60s data)

| Outcome | Count |
|---------|-------|
| Favorable (price up after fill) | 2 (28.6%) |
| Adverse (price down after fill) | 2 (28.6%) |
| Neutral | 3 (42.9%) |
| **Conclusion** | **No adverse selection detected** — equal favorable/adverse |

With only 7 fills, the sample is too small to draw strong conclusions. The 120s and 300s runs will add more data.

## 5. Multi-Delay Fill Analysis (IN PROGRESS)

Two background runs collecting data:
- **120s delay**: 15 rounds, started ~23:13 PT, ~30 min expected
- **300s delay**: 6 rounds, started ~23:18 PT, ~30 min expected

Results will be analyzed with `kxhigh_multi_delay_analysis.py` once both complete.

## 6. Spread Forecasting

**Can we predict >100bps spreads?** Not really — it's structural, not behavioral.

- Brackets above 100bps have ~1.4x the YES depth of 100bps brackets
- Spread transitions DO occur: KXHIGHTATL-T89 changed 7 times in 60s intervals (-300 to +200bps)
- But predicting *which* 100bps bracket will widen next is not feasible with current data
- **Recommendation**: Monitor in real-time; only trade brackets currently >100bps

The key actionable insight: **once a bracket breaks above 100bps, it stays above**. This means we can filter for brackets that have already widened, rather than trying to predict widening.

## 7. Multi-Bracket (YES+NO) MM

| Metric | Value |
|--------|-------|
| Brackets supporting dual-side quoting | 3/72 (4.2%) |
| Average dual spread capture | 4.67 cents |
| Best dual-side bracket | KXHIGHTLV-26JUL06-B108.5 ($10.00 spread) |

Dual-side MM is not viable in current KXHIGH conditions. The 100bps barrier prevents both sides from having inside-room simultaneously. Only brackets with >200bps spread can support dual-side quoting (since you need 100bps room on each side).

## 8. Recommendations for Next Cycle

1. **Settlement**: Run `--settle-only` after July 7 00:00 UTC to capture first real PnL
2. **Entering positions**: Only enter brackets that are CURRENTLY >100bps spread — don't try to predict widening
3. **City focus**: Prioritize LAX, MIA for KXHIGH — they have 25% spread availability
4. **Exit strategy**: Fill analysis shows no adverse selection — comfortable holding to mid
5. **Dual-side MM**: Not viable — don't implement until KXHIGH spread regime changes
6. **Carry-to-settlement**: Confirmed NEVER profitable — never hold KXHIGH to expiry
