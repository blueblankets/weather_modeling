# Geographic Rich NOAA-Native Transfer Lock

## Status

This document freezes one geographic out-of-sample replication before the
paired NOAA-native trajectory and exact T-24/+60 quote panel is collected for
the eight holdout stations.

- Policy: `configs/geographic_rich_native_transfer_v1.json`
- Canonical JSON SHA-256:
  `3bd10b3b4e98362edfdb1f42098cdbf3144549b4856fd5ac24ab507a73edfdd0`
- Normalized-file SHA-256:
  `3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c`
- Fixed test window: 2026-04-01 through 2026-06-30
- Policy count: 1
- Optional stopping: prohibited

This is a researcher-sealed **replication**, not pristine prospective
confirmation. Older repository research touched these cities, but it did not
construct or score this paired NOAA-native rich-trajectory/exact-execution
panel.

## Frozen Strategy

- Weather model: Ridge alpha 100 on the complete 24-hour HRRR/GFS trajectory,
  revisions, run age, availability age, extrema timing, heating/cooling,
  disagreement, station, and season features.
- NOAA cutoff: every selected run must have been fully available at least 15
  minutes before the exact Kalshi decision.
- Weather refit: first decision of each calendar month, using only outcomes
  available before that decision.
- Market correction: Ridge alpha 10 predicts the bracket result residual from
  the exact signal-time Kalshi midpoint.
- Market training: only the original 12 core cities. Holdout-city market
  outcomes are never training rows.
- Residual calibration: 90 observations, at least 10, frozen within month.
- Entry: highest-EV between bracket per station-date, EV at least $0.03.
- Execution: exact one-minute BBO candle ending 60 seconds after decision.
- Economics: one contract, taker pricing, general Kalshi quadratic fee, then
  non-direct whole-cent balance rounding.

The model and threshold were selected on the 12 core cities in April-June:
361 trades, +$22.05, all three months positive, exploratory date sign-flip
`p=0.00384`, and three-day block `p=0.00364`. Those values are development
evidence only.

## Holdout Stations

Settlement locations were verified from Kalshi rules and NOAA Aviation Weather
metadata:

- `KAUS`: Austin Bergstrom, `KXHIGHAUS`
- `KMDW`: Chicago Midway, `KXHIGHCHI`
- `KDFW`: Dallas/Fort Worth, `KXHIGHTDAL`
- `KLAS`: Las Vegas Harry Reid, `KXHIGHTLV`
- `KMSP`: Minneapolis-St Paul, `KXHIGHTMIN`
- `KMSY`: New Orleans Louis Armstrong, `KXHIGHTNOLA`
- `KOKC`: Oklahoma City Will Rogers, `KXHIGHTOKC`
- `KSAT`: San Antonio International, `KXHIGHTSATX`

Chicago is deliberately `KMDW`, not `KORD`. Dallas is deliberately `KDFW`,
not `KDAL`. Austin is Bergstrom/`KAUS`, not Camp Mabry.

## Success Rule

All conditions are required:

1. Net one-contract taker PnL is positive.
2. One-sided event-date sign-flip `p < 0.05`.
3. One-sided centered seven-day circular moving-block `p < 0.05`.
4. Every timestamp, provenance, training-isolation, and coverage gate passes.
5. At least five of eight holdout stations are profitable.
6. Every leave-one-station-out portfolio is profitable.
7. No positive station contributes more than 45% of total PnL.

Both tests include all 91 calendar dates, including zero-trade dates, with
1,000,000 fixed-seed draws. Cities, dates, models, features, threshold, fees,
execution convention, and tests cannot be changed after collection to rescue
the result.
