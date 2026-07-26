# Locked Native T-24 Policy Evaluation

**Generated**: 2026-07-25 03:49 UTC

RESULT: see summary.json; this is taker-only executable-price backtest evidence, not a fill/capacity proof.

## Leakage Gates

- Candle must end no later than close-minus-24-hours and be at most one hour stale.
- Each model's full local-day extrema must have an actual NOAA S3 availability timestamp no later than that candle.
- Ridge training uses only prior event outcomes settled by the current decision time.
- Residual calibration is prior-only, pooled, 90-event ECDF; at most one between bracket per station/event.

## Summary

- n_trades: 722
- n_event_dates: 61
- total_pnl: 9.179000000000004
- mean_pnl_per_trade: 0.012713296398891972
- bootstrap_95pct_total_pnl: [-12.988562499999995, 31.790187499999984]
- one_sided_event_date_sign_flip_p: 0.2153392330383481
- policy: locked_t24_native_hrrr_gfs_v1
- warmup_start: 2025-09-01
- evaluation_start: 2026-05-01
- evaluation_end: 2026-06-30
- valid_candle_rows: 10353
- asof_feature_events: 3593
- predicted_events: 2141
- feature_dropped_events: 43
- invalid_candle_rows: 8084

The policy is deliberately HRRR+GFS only. It cannot certify the legacy five-model result; it tests the timestamp-certified two-model policy defined in configs/locked_t24_native_policy.json.
