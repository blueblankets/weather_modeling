# Full-history C1 vs expanded Kalshi v2

Status: COMPLETE. Informational probability benchmark; no execution claim.

Primary causal <=15 minute population: 30,127 decisions,
813 station-dates, all eight stations.

- C1 RPS: 0.0850157875
- normalized-midpoint market RPS: 0.0560409506
- paired C1 - market RPS: 0.0289748369
- 95% station-stratified station-date bootstrap CI:
  [0.0253832467,
   0.0326250203]
- C1 / market Brier: 0.1024923231 / 0.0725795042
- C1 / market log loss: 1.1893207811 / 0.8101766009
- C1 / market winning-bracket probability:
  0.3903294436 / 0.5476227539

| max quote age (min) | decisions | C1 RPS | market RPS | C1-market RPS |
|---:|---:|---:|---:|---:|
| 0 | 9,890 | 0.0835650262 | 0.0571008175 | 0.0264642087 |
| 5 | 21,320 | 0.0851432205 | 0.0571960597 | 0.0279471608 |
| 10 | 26,644 | 0.0852400040 | 0.0566761398 | 0.0285638642 |
| 15 | 30,127 | 0.0850157875 | 0.0560409506 | 0.0289748369 |
| 30 | 35,515 | 0.0838114545 | 0.0546439149 | 0.0291675396 |
| 60 | 39,769 | 0.0826692017 | 0.0534410701 | 0.0292281316 |

Quote states are independently reselected from expanded-v2 normalized station
parquets using only two-sided close quotes timestamped at or before the exact
decision. Settlement is loaded only after quote eligibility is fixed. Detailed
equal-station/date-weighted 10-bin calibration tables are in `METRICS.json`.
