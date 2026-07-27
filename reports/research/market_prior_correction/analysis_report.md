# Market-Prior Weather Correction

This development run uses monthly walk-forward predictions only. July is
a sealed retrospective holdout and must not be loaded before the policy
in `locked_policy.json` is committed.

## Locked Development Candidate

- model: blend_025
- threshold: 0.05
- brier: 0.14089800266054794
- log_loss: 0.43196991055195133
- trades: 86
- event_dates: 55
- pnl: 5.8500000000000005
- mean_pnl: 0.06802325581395349
- minimum_month_pnl: 0.9800000000000002
- positive_months: 3
- tested_months: 3
- p_value: 0.09004549772511375
- ci_low: -2.82
- ci_high: 14.459999999999999

A development p-value is descriptive after model/threshold selection. Only
the locked July 1-25 date-block test can supply retrospective OOS evidence.
The test is one-sided with alpha 0.05; later dates cannot be appended to
rescue a failed result. A separately locked prospective window is stronger.
