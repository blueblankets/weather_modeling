# Locked Native T-24 Policy Evaluation

**Generated**: 2026-07-26 23:57 UTC

RESULT: see summary.json; this is taker-only executable-price backtest evidence, not a fill/capacity proof.

## Leakage Gates

- Candle must end no later than close-minus-24-hours and be at most one hour stale.
- Each model's full local-day extrema must have an actual NOAA S3 availability timestamp no later than that candle.
- Ridge training uses only prior event outcomes settled by the current decision time.
- Residual calibration is prior-only, pooled, 90-event ECDF; at most one between bracket per station/event.

## Summary

- n_trades: 1047
- n_event_dates: 91
- total_pnl: 4.791500000000003
- mean_pnl_per_trade: 0.0045764087870105085
- bootstrap_95pct_total_pnl: [-23.303550000000005, 32.760412499999966]
- one_sided_event_date_sign_flip_p: 0.375831208439578
- policy: locked_t24_native_hrrr_gfs_v1
- warmup_start: 2025-06-01
- evaluation_start: 2026-01-01
- evaluation_end: 2026-06-30
- valid_candle_rows: 10353
- asof_feature_events: 3593
- predicted_events: 2141
- feature_dropped_events: 1147
- invalid_candle_rows: 8084

The policy is deliberately HRRR+GFS only. It cannot certify the legacy five-model result; it tests the timestamp-certified two-model policy defined in configs/locked_t24_native_policy.json.
