# KXHIGH Adverse Selection + Spread Analysis
Delay: 120s
Generated: 2026-07-05T23:47:59.533477

## 1. Fill Summary
- Total checks: 43
- Total fills: 18 (41.9%)

## 2. Adverse Selection Analysis
- Favorable fills: 5 (price moved UP after fill)
- Adverse fills: 4 (price moved DOWN after fill)
- Neutral fills: 9
- Favorable rate: 27.8% of non-neutral fills
- Adverse rate: 22.2%
- Net outcome: FAVORABLE

### Fill-by-fill detail:
     neutral | KXHIGHTATL-26JUL06-T89                   entry=$0.41 ask 0.46→0.46 spread 600→100bps PnL_est=$+0.00
     neutral | KXHIGHLAX-26JUL06-B74.5                  entry=$0.58 ask 0.60→0.60 spread 300→100bps PnL_est=$+0.00
   favorable | KXHIGHTATL-26JUL06-B91.5                 entry=$0.21 ask 0.23→0.29 spread 300→400bps PnL_est=$+0.80
   favorable | KXHIGHTATL-26JUL06-B91.5                 entry=$0.26 ask 0.29→0.32 spread 400→500bps PnL_est=$+0.60
     neutral | KXHIGHLAX-26JUL06-B74.5                  entry=$0.58 ask 0.60→0.60 spread 300→200bps PnL_est=$+0.00
     adverse | KXHIGHTATL-26JUL06-B91.5                 entry=$0.28 ask 0.32→0.31 spread 500→300bps PnL_est=$+0.30
   favorable | KXHIGHTATL-26JUL06-B91.5                 entry=$0.29 ask 0.31→0.32 spread 300→300bps PnL_est=$+0.30
     neutral | KXHIGHTATL-26JUL06-B91.5                 entry=$0.30 ask 0.32→0.32 spread 300→100bps PnL_est=$+0.00
     adverse | KXHIGHTATL-26JUL06-T89                   entry=$0.36 ask 0.40→0.38 spread 500→200bps PnL_est=$+0.20
     neutral | KXHIGHTATL-26JUL06-B91.5                 entry=$0.33 ask 0.37→0.37 spread 500→400bps PnL_est=$+0.00
     neutral | KXHIGHTDC-26JUL06-B86.5                  entry=$0.15 ask 0.18→0.18 spread 400→100bps PnL_est=$+0.00
     adverse | KXHIGHTATL-26JUL06-B91.5                 entry=$0.34 ask 0.37→0.36 spread 400→100bps PnL_est=$+0.20
   favorable | KXHIGHTDC-26JUL06-B90.5                  entry=$0.20 ask 0.24→0.42 spread 500→700bps PnL_est=$+2.20
     adverse | KXHIGHTDC-26JUL06-B90.5                  entry=$0.36 ask 0.42→0.40 spread 700→300bps PnL_est=$+0.40
     neutral | KXHIGHTDC-26JUL06-B90.5                  entry=$0.38 ask 0.40→0.40 spread 300→100bps PnL_est=$+0.00
     neutral | KXHIGHTBOS-26JUL06-B75.5                 entry=$0.25 ask 0.30→0.30 spread 600→500bps PnL_est=$+0.00
   favorable | KXHIGHTATL-26JUL06-B89.5                 entry=$0.36 ask 0.38→0.40 spread 300→200bps PnL_est=$+0.40
     neutral | KXHIGHTBOS-26JUL06-B75.5                 entry=$0.26 ask 0.30→0.30 spread 500→400bps PnL_est=$+0.00

### Best fill scenarios:
  +$+2.20 | KXHIGHTDC-26JUL06-B90.5 entry=$0.20
  +$+0.80 | KXHIGHTATL-26JUL06-B91.5 entry=$0.21
  +$+0.60 | KXHIGHTATL-26JUL06-B91.5 entry=$0.26

### Worst fill scenarios:
  $+0.00 | KXHIGHTDC-26JUL06-B90.5 entry=$0.38
  $+0.00 | KXHIGHTBOS-26JUL06-B75.5 entry=$0.25
  $+0.00 | KXHIGHTBOS-26JUL06-B75.5 entry=$0.26

## 3. Spread Forecasting
- Already wide (>100bps): 43 checks (50.0%)
- Widened from narrow: 0 (0.0%)
- Narrowed from wide: 0 (0.0%)
- Stayed narrow: 0 (0.0%)

### Fill rate by spread width:
- Wide (≥100bps): 43 checks, 18 fills (41.9%)
- Narrow (<100bps): 0 checks, 0 fills (0%)

### Fill rate by depth:
- Shallow depth (≤1148.0 contracts): 13 checks, 3 fills (23.1%)
- Deep depth (≥1676.0 contracts): 11 checks, 5 fills (45.5%)

### Viable brackets (ever >100bps spread):
**Viable (9 brackets):**
  KXHIGHTATL-26JUL06-T89                   max_spread=600bps obs=3 fills=2
  KXHIGHTATL-26JUL06-B89.5                 max_spread=400bps obs=3 fills=1
  KXHIGHTATL-26JUL06-B91.5                 max_spread=700bps obs=10 fills=7
  KXHIGHLAX-26JUL06-B74.5                  max_spread=300bps obs=2 fills=2
  KXHIGHLAX-26JUL06-B76.5                  max_spread=300bps obs=1 fills=0
  KXHIGHTBOS-26JUL06-B75.5                 max_spread=700bps obs=9 fills=2
  KXHIGHTDC-26JUL06-B86.5                  max_spread=500bps obs=7 fills=1
  KXHIGHTDC-26JUL06-T91                    max_spread=500bps obs=4 fills=0
  KXHIGHTDC-26JUL06-B90.5                  max_spread=700bps obs=4 fills=3
**Never viable (0 brackets):**

## 4. Key Conclusions

✅ **No adverse selection detected** — filled brackets tend to move favorably (27.8% favorable vs 22.2% adverse). Maker fills don't predict a price turn against us.
✅ **Spread barrier confirmed**: wider spreads (≥100bps) have higher fill rates (41.9% vs 0% for narrow). Trading only brackets with >100bps spread improves fill probability.
- 9/9 brackets (100%) are ever viable (>100bps spread at some point)

---
_Report saved to: E:\Projects\kalshi_weather_agent_loops\reports\research\kxhigh_adverse_selection\kxhigh_adverse_selection_report_20260705_234759.md_