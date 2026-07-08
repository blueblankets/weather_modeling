# Strategy Status — Weather Modeling (KXHIGH / KXLOWT)

**Status**: validated — KXHIGH EV pipeline backtested, historical PnL confirmed (+$162.33 maker with 13-city HRRR-enhanced). KXLOWT EV pipeline tested (New Direction) — PARTIALLY CONFIRMED but Section C gate fails without HRRR.

## Latest Result (2026-07-08) — KXLOWT EV Pipeline Backtest (New Direction)

**Mode**: New Direction — First-ever EV pipeline test on KXLOWT (min temp) markets.

**Result**: **PARTIALLY CONFIRMED with critical caveat.** The EV pipeline is profitable on LOWT (+$36.60 maker, 81.0% WR, both cities positive) BUT the Section C gate fails for both cities (ensemble min-temp MAE > market mu_k MAE). The edge comes from bracket selection (selling overpriced brackets collects $0.45 avg premium) rather than accurate absolute probability estimation.

### Key Finding: Section C Gate Fails for LOWT Min Temp

| City | Ensemble MAE | Market MAE | Advantage | Gate |
|------|-------------|-----------|-----------|------|
| Chicago (KMDW/KORD) | 1.697F | 1.551F | +0.146F (worse) | FAIL |
| San Francisco (KSFO) | 1.093F | 1.036F | +0.057F (worse) | FAIL |

**Root cause**: The LOWT ensemble has NO HRRR component (3-model only). Min-temp forecasting is harder than max-temp. The Section C gate passes for MAX temp (13/13, HRRR-enhanced) but fails for MIN temp (0/2, no HRRR).

### Despite Gate Failure: EV Pipeline Profitable

| Execution | Total PnL | Avg/Trade | Win Rate |
|-----------|-----------|-----------|----------|
| Maker | **+$36.60** | $0.2905 | 81.0% |
| Taker | **+$25.37** | $0.2013 | 81.0% |
| Inside | **+$40.01** | $0.3176 | 81.0% |

Both cities profitable: KMDW +$18.23 (66 trades), KSFO +$18.38 (60 trades).

### Recommendation
- **Do NOT deploy** LOWT EV pipeline as standalone — permutation test fails (p=0.996)
- **HRRR integration for min temp** is the #1 improvement to close Section C gate
- LOWT can be used as **conditional overlay** on main KXHIGH pipeline given high $0.29/trade profitability
- LAX T-24h data collection needed (LAX is the most active LOWT city but has no T-24h price snapshots)

See `reports/research/lowt_ev_pipeline_backtest/analysis_report.md` for full details.

## Gate-Passing Cities — KXHIGH MAX TEMP (HRRR-enhanced, 13/13)

All 13 cities pass Section C gate for KXHIGH max-temp ensemble. See earlier status entries.

## KXLOWT MIN TEMP — Current Status

- [x] LOWT ridge coefficients trained (GFS/ICON/GEM, LAX +18.3%, CHI +7.4%, SFO +30.9%)
- [x] LOWT mu_k estimation validated (pw_mean MAE: CHI 1.55F, SFO 1.04F)
- [x] LOWT T-24h price data collected (CHI 68 events, SFO 60 events; LAX missing T-24h)
- [x] Section C gate assessment for min temp (FAILS without HRRR)
- [x] EV pipeline backtest (marginally profitable, 81% WR, but structural concerns)
- [ ] HRRR integration for min-temp ensemble (NOT STARTED — would likely close gate)
- [ ] LAX T-24h data collection (NOT STARTED)
