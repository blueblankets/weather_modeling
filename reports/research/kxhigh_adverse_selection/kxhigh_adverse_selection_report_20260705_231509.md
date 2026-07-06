# KXHIGH Adverse Selection + Spread Analysis
Delay: 60s
Generated: 2026-07-05T23:15:09.072194

## 1. Fill Summary
- Total checks: 43
- Total fills: 7 (16.3%)

## 2. Adverse Selection Analysis
- Favorable fills: 2 (price moved UP after fill)
- Adverse fills: 2 (price moved DOWN after fill)
- Neutral fills: 3
- Favorable rate: 28.6% of non-neutral fills
- Adverse rate: 28.6%
- Net outcome: NEUTRAL

### Fill-by-fill detail:
     adverse | KXHIGHTATL-26JUL06-B89.5                 entry=$0.34 ask 0.37→0.36 spread 400→100bps PnL_est=$+0.20
     neutral | KXHIGHTBOS-26JUL06-B75.5                 entry=$0.25 ask 0.27→0.27 spread 300→200bps PnL_est=$+0.00
     neutral | KXHIGHTATL-26JUL06-T89                   entry=$0.41 ask 0.45→0.45 spread 500→400bps PnL_est=$+0.00
   favorable | KXHIGHTATL-26JUL06-T89                   entry=$0.42 ask 0.45→0.46 spread 400→200bps PnL_est=$+0.40
     adverse | KXHIGHTBOS-26JUL06-B75.5                 entry=$0.25 ask 0.29→0.26 spread 500→100bps PnL_est=$+0.10
   favorable | KXHIGHLAX-26JUL06-B74.5                  entry=$0.57 ask 0.59→0.61 spread 300→300bps PnL_est=$+0.40
     neutral | KXHIGHLAX-26JUL06-B76.5                  entry=$0.24 ask 0.26→0.26 spread 300→200bps PnL_est=$+0.00

### Best fill scenarios:
  +$+0.40 | KXHIGHTATL-26JUL06-T89 entry=$0.42
  +$+0.40 | KXHIGHLAX-26JUL06-B74.5 entry=$0.57
  +$+0.20 | KXHIGHTATL-26JUL06-B89.5 entry=$0.34

### Worst fill scenarios:
  $+0.00 | KXHIGHTBOS-26JUL06-B75.5 entry=$0.25
  $+0.00 | KXHIGHTATL-26JUL06-T89 entry=$0.41
  $+0.00 | KXHIGHLAX-26JUL06-B76.5 entry=$0.24

## 3. Spread Forecasting
- Already wide (>100bps): 43 checks (50.0%)
- Widened from narrow: 0 (0.0%)
- Narrowed from wide: 0 (0.0%)
- Stayed narrow: 0 (0.0%)

### Fill rate by spread width:
- Wide (≥100bps): 43 checks, 7 fills (16.3%)
- Narrow (<100bps): 0 checks, 0 fills (0%)

### Fill rate by depth:
- Shallow depth (≤1369.0 contracts): 11 checks, 2 fills (18.2%)
- Deep depth (≥1691.0 contracts): 11 checks, 2 fills (18.2%)

### Viable brackets (ever >100bps spread):
**Viable (8 brackets):**
  KXHIGHTATL-26JUL06-T89                   max_spread=600bps obs=10 fills=2
  KXHIGHTBOS-26JUL06-B75.5                 max_spread=700bps obs=9 fills=2
  KXHIGHTDC-26JUL06-B88.5                  max_spread=300bps obs=1 fills=0
  KXHIGHTATL-26JUL06-B89.5                 max_spread=500bps obs=10 fills=1
  KXHIGHLAX-26JUL06-B74.5                  max_spread=300bps obs=6 fills=1
  KXHIGHTDC-26JUL06-T91                    max_spread=300bps obs=4 fills=0
  KXHIGHTATL-26JUL06-B91.5                 max_spread=300bps obs=1 fills=0
  KXHIGHLAX-26JUL06-B76.5                  max_spread=300bps obs=2 fills=1
**Never viable (0 brackets):**

## 4. Key Conclusions

➖ **No clear adverse selection signal** — equal favorable and adverse fills.
✅ **Spread barrier confirmed**: wider spreads (≥100bps) have higher fill rates (16.3% vs 0% for narrow). Trading only brackets with >100bps spread improves fill probability.
- 8/8 brackets (100%) are ever viable (>100bps spread at some point)

---
_Report saved to: E:\Projects\kalshi_weather_agent_loops\reports\research\kxhigh_adverse_selection\kxhigh_adverse_selection_report_20260705_231509.md_