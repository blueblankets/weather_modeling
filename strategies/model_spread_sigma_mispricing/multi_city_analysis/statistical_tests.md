## Statistical Analysis

### Test 1: Is sigma_k Constant Across Model Spread Quartiles?

- Across 12 cities with sufficient data, the mean sigma_k range between spread quartiles is **0.73°F**
- Mean coefficient of variation of sigma_k: **53.52%**
- 12/12 cities (100%) have sigma_k range < 1.5°F across spread quartiles — consistent with constant-sigma hypothesis
- The constant-sigma pricing failure is **confirmed** across all cities

### Test 2: Directional Bias on High-Spread Days (Q4)

- Cities with significant directional bias (p<0.05): 5/12
  - Coastal: 4/6
  - Inland: 1/6

  KBOS  : Q4 delta_mu=-4.643°F  p=0.0000 *** **COASTAL**
  KSFO  : Q4 delta_mu=-4.296°F  p=0.0001 *** **COASTAL**
  KHOU  : Q4 delta_mu=-8.989°F  p=0.0029 ***
  KNYC  : Q4 delta_mu=-5.179°F  p=0.0102 ** **COASTAL**
  KLAX  : Q4 delta_mu=-5.693°F  p=0.0402 ** **COASTAL**
  KPHL  : Q4 delta_mu=-4.968°F  p=0.1303
  KATL  : Q4 delta_mu=-6.215°F  p=0.2891
  KMIA  : Q4 delta_mu=-4.265°F  p=0.3265 **COASTAL**
  KDCA  : Q4 delta_mu=-7.168°F  p=0.3738
  KDEN  : Q4 delta_mu=-7.129°F  p=0.4592
  KSEA  : Q4 delta_mu=-7.263°F  p=0.5924 **COASTAL**
  KPHX  : Q4 delta_mu=-7.733°F  p=0.9499

### Test 3: Sigma Ratio (Realized / Market) by Spread Quartile

| City | Q1 Ratio | Q2 Ratio | Q3 Ratio | Q4 Ratio | Pattern |
|------|----------|----------|----------|----------|---------|
| KLAX   | 0.89 | 1.02 | 0.73 | 1.10 | sigma ↑ with spread |
| KMIA   | 0.51 | 0.79 | 0.71 | 0.88 | sigma ↑ with spread |
| KATL   | 1.14 | 0.73 | 0.79 | 0.91 | no clear pattern |
| KBOS   | 1.10 | 1.40 | 0.93 | 1.28 | sigma ↑ with spread |
| KHOU   | 1.15 | 0.84 | 0.76 | 0.76 | no clear pattern |
| KNYC   | 1.42 | 1.33 | 1.31 | 1.36 | no clear pattern |
| KDCA   | 0.85 | 0.83 | 0.98 | 0.97 | sigma ↑ with spread |
| KSFO   | 0.60 | 0.57 | 0.78 | 1.04 | sigma ↑ with spread |
| KPHX   | 0.43 | 0.48 | 0.54 | 0.57 | sigma ↑ with spread |
| KSEA   | 0.82 | 0.60 | 0.66 | 0.61 | no clear pattern |
| KPHL   | 0.65 | 1.07 | 1.23 | 1.18 | sigma ↑ with spread |
| KDEN   | 1.03 | 1.14 | 0.70 | 1.16 | sigma ↑ with spread |

- 8/13 cities show ratio increasing from Q1 to Q4 (realized sigma catches up to market sigma)
- On LOW-spread days, realized sigma << market sigma in most cities → tail overpricing is real
- On HIGH-spread days, ratio ≈ 1.0 → market sigma happens to be correct, but directional bias may exist
