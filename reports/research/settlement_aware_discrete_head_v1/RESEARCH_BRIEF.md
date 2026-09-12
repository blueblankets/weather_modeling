# Settlement-aware discrete head V1 — research brief

## Question

Can a causal, station-specific, adaptive probability head improve on frozen C1
while preserving every C1 temperature center, fold, label, and eligible test
row?

## Scope

This is the first controlled model experiment after the root-cause audit. It
tests the distribution head only. It does not refit, shift, or otherwise change
C1 centers. It uses existing weather, observation, trajectory, forecast, LAV,
station, and regime state; it uses no market value as a feature or target.

## Required interpretation

The candidate is retained only if it improves both out-of-fold integer-grid
CRPS and corrected Kalshi-bracket RPS without concealing station regressions.
Oracle results are context only and are not candidate baselines.

