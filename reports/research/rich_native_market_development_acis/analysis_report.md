# Rich NOAA-Native Market Development

Exploratory development only. All model families and thresholds were
compared on April-June 2026, so no p-value below is confirmatory.
Every selected NOAA trajectory was fully available at least 15 minutes
before its decision; the latest older complete run is the fallback.
Labels are ACIS final values with the upstream conservative 48-hour delay.
Residual calibration is frozen at each test month's first decision;
same-month realized temperatures never update its feature distribution.

## Weather Models

```
     weather_model  events    mae_f   rmse_f    bias_f
 native_equal_mean    1085 2.667882 3.606402 -1.530607
rich_extra_depth10    1085 1.842456 2.541288 -0.079218
 rich_extra_depth6    1085 1.959235 2.690633 -0.171403
   rich_gbr_depth1    1085 3.189104 4.844240 -1.505847
   rich_gbr_depth2    1085 2.227945 3.050632 -0.353724
    rich_ridge_010    1085 1.813179 2.479413  0.075625
    rich_ridge_100    1085 1.861279 2.578945  0.284683
```

## Top Market Candidates

```
     weather_model         model  threshold    brier  log_loss  trades  event_dates   pnl  mean_pnl  minimum_month_pnl  positive_months  tested_months  p_value   ci_low  ci_high
 native_equal_mean     blend_025       0.10 0.141436  0.433425      30           27  6.72  0.224000               1.10                3              3 0.003300  2.34000 10.57000
 native_equal_mean     blend_010       0.03 0.140638  0.431446      23           21  5.30  0.230435               0.74                3              3 0.003900  1.94000  8.38000
    rich_ridge_100     ridge_010       0.03 0.140160  0.428715     361           90 22.05  0.061080               4.74                3              3 0.004200  6.33000 37.76025
   rich_gbr_depth2 logistic_c100       0.07 0.141411  0.431740      40           35  6.46  0.161500               0.02                3              3 0.005800  1.62000 10.82000
    rich_ridge_100 logistic_c100       0.07 0.140940  0.430712     176           77 14.99  0.085170               1.48                3              3 0.008700  2.64975 27.25000
    rich_ridge_100 logistic_c100       0.10 0.140940  0.430712      83           51  9.77  0.117711               0.47                3              3 0.009350  1.95000 17.59000
   rich_gbr_depth2     blend_010       0.01 0.141035  0.432056      89           56  9.53  0.107079               0.75                3              3 0.012349  1.57975 17.40000
 rich_extra_depth6     ridge_010       0.03 0.140335  0.430122     268           86 12.60  0.047015               3.29                3              3 0.015349  1.03000 23.57000
    rich_ridge_100     ridge_010       0.07 0.140160  0.428715      86           56  8.11  0.094302               0.82                3              3 0.016349  0.79975 15.37000
   rich_gbr_depth2     ridge_010       0.05 0.140868  0.431299      75           55  5.46  0.072800              -1.11                2              3 0.020499  0.24000 10.17025
 native_equal_mean     blend_025       0.07 0.141436  0.433425      78           50  8.63  0.110641               1.78                3              3 0.020549  0.38000 16.50000
    rich_ridge_010     ridge_010       0.01 0.140136  0.428737     501           90 15.04  0.030020               1.10                3              3 0.027999 -0.43075 29.99025
    rich_ridge_100     ridge_010       0.05 0.140160  0.428715     221           81 12.56  0.056833               2.67                3              3 0.030448 -0.18050 25.20000
   rich_gbr_depth2     blend_025       0.07 0.142510  0.435106      80           50  8.20  0.102500               0.31                3              3 0.030598 -0.19000 16.51000
 native_equal_mean     blend_050       0.15 0.145589  0.445320      84           54  7.96  0.094762               1.56                3              3 0.030698 -0.01025 15.73000
rich_extra_depth10     blend_025       0.10 0.141360  0.432521      23           21  4.10  0.178261              -0.40                2              3 0.031898 -0.26000  7.72000
rich_extra_depth10     ridge_010       0.05 0.140413  0.430847      77           53  5.58  0.072468               1.72                3              3 0.033948 -0.40025 11.09000
rich_extra_depth10     ridge_010       0.03 0.140413  0.430847     240           84  9.11  0.037958               1.68                3              3 0.037498 -0.94025 18.52000
   rich_gbr_depth2     ridge_010       0.03 0.140868  0.431299     207           81  9.01  0.043527              -0.19                2              3 0.041148 -1.63025 18.71000
rich_extra_depth10     blend_010       0.03 0.140664  0.431258      17           16  3.21  0.188824               0.66                2              2 0.042898 -0.41000  6.14000
```

## Selected Prospective Candidate

```json
{
  "date_bootstrap_95pct_total_pnl": [
    6.440000000000001,
    37.730000000000004
  ],
  "date_sign_flip_p": 0.0038399616003839962,
  "event_dates": 90,
  "market_model": "ridge_010",
  "mean_pnl": 0.0610803324099723,
  "minimum_expected_ev": 0.03,
  "monthly_pnl": {
    "2026-04": 7.2,
    "2026-05": 10.11,
    "2026-06": 4.74
  },
  "side_pnl": {
    "no": 16.51,
    "yes": 5.54
  },
  "station_pnl": {
    "KATL": 1.8900000000000001,
    "KBOS": -0.18000000000000008,
    "KDCA": 0.35,
    "KDEN": 3.81,
    "KHOU": 1.0899999999999996,
    "KLAX": 2.91,
    "KMIA": 3.73,
    "KNYC": 2.1500000000000004,
    "KPHL": 2.5600000000000005,
    "KPHX": 2.8099999999999996,
    "KSEA": 0.4800000000000001,
    "KSFO": 0.44999999999999996
  },
  "three_day_moving_block_p": 0.0036399636003639963,
  "total_net_pnl": 22.05,
  "trades": 361,
  "weather_model": "rich_ridge_100"
}
```

## Fully Frozen Quarter Simulation

Weather, residual calibration, and market correction are all fitted
once before April and receive no label updates through June.

```json
{
  "date_bootstrap_95pct_total_pnl": [
    -16.580000000000002,
    20.839999999999996
  ],
  "date_sign_flip_p": 0.41716582834171656,
  "event_dates": 91,
  "freeze_time": "2026-04-01 04:59:00+00:00",
  "market_train_events": 740,
  "mean_pnl": 0.0037407407407407385,
  "minimum_expected_ev": 0.03,
  "monthly_pnl": {
    "2026-04": 6.57,
    "2026-05": 0.35999999999999954,
    "2026-06": -4.909999999999999
  },
  "seven_day_moving_block_p": 0.4293057069429306,
  "side_pnl": {
    "no": 0.2200000000000002,
    "yes": 1.7999999999999998
  },
  "station_pnl": {
    "KATL": -2.23,
    "KBOS": 1.23,
    "KDCA": -2.8099999999999996,
    "KDEN": 6.09,
    "KHOU": -3.7,
    "KLAX": -2.24,
    "KMIA": 2.92,
    "KNYC": 2.3200000000000003,
    "KPHL": -1.5199999999999998,
    "KPHX": -1.7500000000000004,
    "KSEA": 3.92,
    "KSFO": -0.21000000000000008
  },
  "total_net_pnl": 2.0199999999999987,
  "trades": 540,
  "weather_train_events": 2499
}
```
