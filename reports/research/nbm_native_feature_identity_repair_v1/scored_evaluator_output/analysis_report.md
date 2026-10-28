# NBM Timestamp-Native Feature Evaluation

- Decisive rolling-Ridge pass: **False**
- Complete dates: 115 / 120
- Walk-forward prediction dates: 75

## Decisive causal rolling-Ridge screen

- Delta MAE: 0.0744 F
- Relative MAE improvement: 3.675%
- Centered seven-date block p: 0.013700

## Diagnostic fixed-weight screen

- Diagnostic pass: False
- Delta MAE: -0.0316 F
- Centered seven-date block p: 0.758632

This is a weather-only feature screen. It is not a trading result.

## Decisive rolling-Ridge gates

- all_lineage_and_no_market_gates_passed: False
- minimum_114_complete_source_dates: True
- minimum_74_walk_forward_prediction_dates: True
- minimum_222_walk_forward_station_dates: True
- common_baseline_candidate_rows: True
- strictly_earlier_training_targets: True
- minimum_24h_outcome_availability_lag: True
- positive_delta_mae: True
- practical_improvement: True
- bootstrap_p_below_0_05: True
- bootstrap_lower_bound_above_zero: True
- at_least_two_stations_improve: False
- no_station_degraded_over_0_10f: True
- all_passed: False

## Diagnostic fixed-weight gates

- all_lineage_and_no_market_gates_passed: False
- minimum_114_complete_dates: True
- minimum_342_complete_station_dates: True
- positive_delta_mae: False
- practical_improvement: False
- bootstrap_p_below_0_05: False
- bootstrap_lower_bound_above_zero: False
- at_least_two_stations_improve: True
- no_station_degraded_over_0_10f: False
- all_passed: False

## Audit

```json
{
  "complete_case_date_mask_applied": true,
  "complete_dates": 115,
  "complete_station_dates": 345,
  "excluded_dates": 5,
  "excluded_station_dates": 15,
  "exclusion_reason_counts": {
    "gfs_025:grib_url_mismatch": 5,
    "gfs_025:idx_url_mismatch": 5,
    "gfs_025:invalid_source_certificate:Invalid isoformat string: 'nan'": 5,
    "hrrr_conus:grib_url_mismatch": 3,
    "hrrr_conus:idx_url_mismatch": 3,
    "hrrr_conus:invalid_source_certificate:Invalid isoformat string: 'nan'": 3,
    "incomplete_date_mask": 8
  },
  "forecast_ingestion_issues": [],
  "market_fields_read": false,
  "rolling_ridge": {
    "all_training_outcomes_meet_minimum_lag": true,
    "all_training_target_dates_strictly_earlier": true,
    "alpha": 1.0,
    "alpha_tuned": false,
    "common_baseline_candidate_rows": true,
    "fit_scope": "separate_per_station",
    "minimum_history_observations": 40,
    "minimum_observed_training_outcome_lag_hours": 24.0,
    "minimum_outcome_availability_lag_hours": 24.0,
    "outcome_availability_derived_from_station_timezone": true,
    "prediction_dates": 75,
    "prediction_station_dates": 225,
    "prediction_target_read_after_both_fits": true,
    "standardized_from_training_window_only": true,
    "total_too_recent_prior_outcomes_excluded": 0,
    "training_window_observations": 60,
    "warmup_station_dates": 120
  },
  "scheduled_dates": 120,
  "scheduled_station_dates": 360
}
```
