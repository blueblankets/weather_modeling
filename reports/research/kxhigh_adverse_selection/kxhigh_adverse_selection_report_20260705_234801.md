# KXHIGH Adverse Selection + Spread Analysis
Delay: 300s
Generated: 2026-07-05T23:48:01.160022

## 1. Fill Summary
- Total checks: 17
- Total fills: 9 (52.9%)

## 2. Adverse Selection Analysis
- Favorable fills: 3 (price moved UP after fill)
- Adverse fills: 3 (price moved DOWN after fill)
- Neutral fills: 3
- Favorable rate: 33.3% of non-neutral fills
- Adverse rate: 33.3%
- Net outcome: NEUTRAL

### Fill-by-fill detail:
   favorable | KXHIGHTBOS-26JUL06-B75.5                 entry=$0.28 ask 0.30→0.35 spread 300→300bps PnL_est=$+0.70
   favorable | KXHIGHTATL-26JUL06-B91.5                 entry=$0.29 ask 0.31→0.38 spread 300→700bps PnL_est=$+0.90
     adverse | KXHIGHTATL-26JUL06-B91.5                 entry=$0.32 ask 0.38→0.37 spread 700→300bps PnL_est=$+0.50
     neutral | KXHIGHTDC-26JUL06-B86.5                  entry=$0.15 ask 0.18→0.18 spread 400→300bps PnL_est=$+0.00
     adverse | KXHIGHTATL-26JUL06-T89                   entry=$0.36 ask 0.39→0.37 spread 400→100bps PnL_est=$+0.10
     neutral | KXHIGHTATL-26JUL06-B91.5                 entry=$0.35 ask 0.37→0.37 spread 300→200bps PnL_est=$+0.00
   favorable | KXHIGHTDC-26JUL06-B90.5                  entry=$0.20 ask 0.24→0.40 spread 500→300bps PnL_est=$+2.00
     neutral | KXHIGHTBOS-26JUL06-B75.5                 entry=$0.25 ask 0.30→0.30 spread 600→400bps PnL_est=$+0.00
     adverse | KXHIGHTDC-26JUL06-B90.5                  entry=$0.38 ask 0.40→0.39 spread 300→100bps PnL_est=$+0.10

### Best fill scenarios:
  +$+2.00 | KXHIGHTDC-26JUL06-B90.5 entry=$0.20
  +$+0.90 | KXHIGHTATL-26JUL06-B91.5 entry=$0.29
  +$+0.70 | KXHIGHTBOS-26JUL06-B75.5 entry=$0.28

### Worst fill scenarios:
  $+0.00 | KXHIGHTDC-26JUL06-B86.5 entry=$0.15
  $+0.00 | KXHIGHTATL-26JUL06-B91.5 entry=$0.35
  $+0.00 | KXHIGHTBOS-26JUL06-B75.5 entry=$0.25

## 3. Spread Forecasting
- Already wide (>100bps): 17 checks (50.0%)
- Widened from narrow: 0 (0.0%)
- Narrowed from wide: 0 (0.0%)
- Stayed narrow: 0 (0.0%)

### Fill rate by spread width:
- Wide (≥100bps): 17 checks, 9 fills (52.9%)
- Narrow (<100bps): 0 checks, 0 fills (0%)

### Fill rate by depth:
- Shallow depth (≤1148.0 contracts): 6 checks, 2 fills (33.3%)
- Deep depth (≥1630.0 contracts): 5 checks, 3 fills (60.0%)

### Viable brackets (ever >100bps spread):
**Viable (6 brackets):**
  KXHIGHTBOS-26JUL06-B75.5                 max_spread=600bps obs=5 fills=2
  KXHIGHTATL-26JUL06-B91.5                 max_spread=700bps obs=3 fills=3
  KXHIGHTATL-26JUL06-T89                   max_spread=600bps obs=2 fills=1
  KXHIGHTDC-26JUL06-B86.5                  max_spread=400bps obs=3 fills=1
  KXHIGHTDC-26JUL06-T91                    max_spread=500bps obs=2 fills=0
  KXHIGHTDC-26JUL06-B90.5                  max_spread=500bps obs=2 fills=2
**Never viable (0 brackets):**

## 4. Key Conclusions

➖ **No clear adverse selection signal** — equal favorable and adverse fills.
✅ **Spread barrier confirmed**: wider spreads (≥100bps) have higher fill rates (52.9% vs 0% for narrow). Trading only brackets with >100bps spread improves fill probability.
- 6/6 brackets (100%) are ever viable (>100bps spread at some point)

---
_Report saved to: E:\Projects\kalshi_weather_agent_loops\reports\research\kxhigh_adverse_selection\kxhigh_adverse_selection_report_20260705_234801.md_