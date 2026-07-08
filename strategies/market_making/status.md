# Strategy Status

Status: researching — Phase 1 (adverse selection) COMPLETED, ready for Phase 2 (live tiny deployment planning)

## Latest Finding (2026-07-08) — KXHIGH Adverse Selection Analysis COMPLETED

### KXHIGH Historical Adverse Selection Analysis (New Direction) — HYPOTHESIS CONFIRMED

The adverse selection concern that blocked Phase 1 completion is now resolved. Using 1-minute merged OHLC data across all 13 gate-passing cities, we simulated 179,074 maker order attempts (81,214 fills) and measured post-fill midpoint movement.

**Critical finding**: Only 7.5% of fills show adverse midpoint movement >$0.005 against the fill direction. Net PnL: +$0.0419/trade, 92.7% positive. Buy/sell symmetric. Model update windows NOT more toxic. All 5 falsification criteria pass.

**Impact on market making strategy**: KXHIGH inside-spread market making is viable from an adverse selection perspective. The remaining constraint is the 100bps spread barrier (only 8.6-16% of brackets have >3¢ inside-room). The spread forecasting model (AUC 0.88) can select the viable brackets.

See `reports/research/kxhigh_adverse_selection_historical/analysis_report.md` for full details.

## Phase 1: Historical Validation (Complete)

- [x] Spread forecasting model — NEXT_ACTIONS.md direction #2 completed
- [x] **KXHIGH adverse selection analysis completed** — 179K simulated fills, 7.5% adverse rate, hypothesis confirmed
- [x] Historical KXHIGH simulation using merged 1-minute data (81K fills)
- [x] Adverse selection confirmed safe (5/5 falsification criteria pass)

## Phase 2: Live Tiny (Next — Ready to Start)

- [ ] Build live trading script with hard limits
- [ ] Deploy on 1 contract, 1 city, 1 bracket
- [ ] 30 resolved trades + 14 calendar days
- [ ] Zero critical bugs triggers scale-up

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
