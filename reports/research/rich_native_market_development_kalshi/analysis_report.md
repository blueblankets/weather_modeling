# Rich NOAA-Native Market Development

Exploratory development only. All model families and thresholds were
compared on April-June 2026, so no p-value below is confirmatory.
Every selected NOAA trajectory was fully available at least 15 minutes
before its decision; the latest older complete run is the fallback.
Labels are final Kalshi expiration values with month-M eligibility delayed until M+2.
Residual calibration is frozen at each test month's first decision;
same-month realized temperatures never update its feature distribution.

## Weather Models

```
     weather_model  events    mae_f   rmse_f    bias_f
 native_equal_mean    1084 2.666724 3.606098 -1.528400
rich_extra_depth10    1084 2.221642 3.121213 -0.342552
 rich_extra_depth6    1084 2.381774 3.441406 -0.551755
   rich_gbr_depth1    1084 3.591423 5.444094 -2.120988
   rich_gbr_depth2    1084 2.534101 3.672947 -0.670573
    rich_ridge_010    1084 1.909710 2.613757 -0.067581
    rich_ridge_100    1084 1.981001 2.757102  0.036818
```

## Top Market Candidates

```
     weather_model         model  threshold    brier  log_loss  trades  event_dates   pnl  mean_pnl  minimum_month_pnl  positive_months  tested_months  p_value  ci_low  ci_high
 native_equal_mean logistic_c100       0.10 0.143535  0.442102     118           54 14.52  0.123051               6.79                2              2 0.001000 5.83000 23.11000
rich_extra_depth10 logistic_c100       0.10 0.142581  0.440207     106           54 14.34  0.135283               1.76                2              2 0.001450 5.40000 23.28000
rich_extra_depth10 logistic_c100       0.07 0.142581  0.440207     185           58 18.17  0.098216               2.18                2              2 0.001900 6.43000 29.71025
 native_equal_mean     blend_010       0.05 0.140577  0.431341      19           18  5.64  0.296842               0.84                3              3 0.002100 2.42000  8.43000
 native_equal_mean     blend_025       0.15 0.141614  0.433991      19           18  5.64  0.296842               0.84                3              3 0.002100 2.42000  8.43000
   rich_gbr_depth2 logistic_c100       0.10 0.145337  0.446745     152           56 16.87  0.110987              -0.19                1              2 0.002950 5.46000 28.48000
 rich_extra_depth6 logistic_c100       0.07 0.143855  0.442955     187           59 15.37  0.082193              -1.03                1              2 0.003750 4.73000 25.75000
   rich_gbr_depth2 logistic_c100       0.15 0.145337  0.446745      64           44  9.20  0.143750               1.93                2              2 0.005150 2.41000 15.58000
rich_extra_depth10 logistic_c100       0.01 0.142581  0.440207     390           61 22.37  0.057359               4.96                2              2 0.006950 5.01975 39.94000
   rich_gbr_depth2 logistic_c100       0.01 0.145337  0.446745     418           61 21.49  0.051411              -0.67                1              2 0.008300 4.25950 38.43050
 rich_extra_depth6 logistic_c100       0.10 0.143855  0.442955     121           55 12.64  0.104463              -1.62                1              2 0.008900 2.76975 22.49050
 rich_extra_depth6 logistic_c100       0.05 0.143855  0.442955     250           60 16.45  0.065800               0.05                2              2 0.011349 2.55950 29.89000
    rich_ridge_010     ridge_010       0.10 0.144406  0.452581      65           43  8.19  0.126000               2.09                2              2 0.012849 1.07975 14.60000
   rich_gbr_depth2 logistic_c100       0.03 0.145337  0.446745     352           61 18.27  0.051903              -0.93                1              2 0.013749 2.45950 34.10050
rich_extra_depth10 logistic_c100       0.05 0.142581  0.440207     243           59 14.41  0.059300               0.34                2              2 0.016349 1.54000 27.03025
   rich_gbr_depth1     ridge_010       0.03 0.143117  0.443550     211           58 12.93  0.061280               4.05                2              2 0.018199 1.17975 24.75000
rich_extra_depth10 logistic_c100       0.15 0.142581  0.440207      41           35  6.21  0.151463               0.61                2              2 0.020149 0.66000 11.66000
   rich_gbr_depth2 logistic_c100       0.07 0.145337  0.446745     228           57 15.18  0.066579              -2.32                1              2 0.021649 0.80000 29.49025
 native_equal_mean logistic_c100       0.05 0.143535  0.442102     258           61 12.64  0.048992               5.69                2              2 0.023849 0.69000 24.80025
 rich_extra_depth6 logistic_c100       0.01 0.143855  0.442955     388           61 17.20  0.044330               2.73                2              2 0.026549 0.09975 33.84000
```

## Selected Prospective Candidate

```json
{
  "month": "2026-04",
  "status": "not_evaluable_with_conservative_label_lag"
}
```

## Fully Frozen Quarter Simulation

Weather, residual calibration, and market correction are all fitted
once before April and receive no label updates through June.

```json
{
  "status": "not_evaluable_with_conservative_label_lag"
}
```
