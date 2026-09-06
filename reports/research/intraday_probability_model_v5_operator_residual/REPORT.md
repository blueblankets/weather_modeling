# V5 Operator-Residual Retrospective Result

## Decision

`PASS_V5_RETROSPECTIVE_ENGINEERING_GATE`

V5 fixes the structural mistake in V4: it begins with the strong causal
operator-aware location
`max(max_temp_so_far_f, consensus_remaining_max_f)` and learns only a
weather-feature residual around it. On 44,367 held-out decisions across 840
station-dates, V5 improves equal-station, equal-date CRPS by 0.33897°F versus
that operator-aware probabilistic baseline. The station-stratified date-
bootstrap 95% interval for `V5 - baseline` is
`[-0.37300, -0.30571]`°F.

All eight station point estimates improve, exceeding the predeclared six-of-
eight requirement. No station is clearly degraded. Seven station intervals
are wholly favorable; KMSY improves by 0.06198°F but its interval
`[-0.18658, 0.06168]` crosses zero.

| Station | Baseline CRPS | V5 CRPS | V5 − baseline | Relative reduction |
|---|---:|---:|---:|---:|
| KATL | 1.5465 | 1.1239 | -0.4227 | 27.3% |
| KAUS | 1.3498 | 1.0180 | -0.3318 | 24.6% |
| KBOS | 1.5297 | 1.2638 | -0.2659 | 17.4% |
| KDEN | 1.2095 | 1.0179 | -0.1916 | 15.8% |
| KLAX | 1.2557 | 0.9263 | -0.3294 | 26.2% |
| KMSY | 0.8845 | 0.8225 | -0.0620 | 7.0% |
| KPHX | 1.7148 | 0.6775 | -1.0373 | 60.5% |
| KSEA | 1.1151 | 1.0439 | -0.0711 | 6.4% |

Values in the table are equal-date means. Negative differences favor V5.

## What changed relative to the benchmark

The baseline already knows the hottest temperature observed and the consensus
maximum still forecast. V5 adds causal information about individual model
departures from that base, ensemble spread, recent temperature trajectory,
dewpoint depression, wind, cloud, model disagreement, solar position, local
time, and source missingness. It fits a date-weighted ridge residual separately
per station and never predicts a final maximum below the maximum already
observed.

The experiment deliberately keeps one calibration-selected logistic width per
station/fold. Conditional uncertainty width remains a separate follow-up, so
the current improvement isolates the value of correcting the predicted center.

## Independent validation

Independent reconstruction is `PASS`. It verifies:

- all eight input identities and producer/validator verdicts;
- 28 chronological, disjoint walk-forward folds;
- exact coverage of all 44,367 held-out prediction keys;
- the operator-aware base formula and absorbing maximum floor;
- bounded monotone survival vectors and the logistic probability formula;
- all daily, station, pooled, bootstrap, and gate calculations; and
- that the market payout layer was not used for fitting or tuning.

A second complete training run reproduced the prediction, fold, metric, and
model-manifest hashes byte for byte.

Prediction artifact: 11,116,426 bytes, SHA-256
`a2d2a9ab5fc3f9cea681508225f21270d857a640d265a592f642b72f710d6f95`.

## Limits and next gate

This is not a market-edge or profitability result. It uses the non-
authoritative ACIS weather proxy, and the dates/stations were seen during prior
research. Therefore the pass advances V5 as the compact engineering candidate,
not as a deployable model.

Next, open the already frozen dual-target layer only for a post-freeze label-
sensitivity diagnostic on exact captured Kalshi payouts. Then test the
predeclared conditional-width extension. Promotion still requires later-date
or locked full-history confirmation.
