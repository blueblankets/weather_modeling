# LAV native feature integration v1 — predeclaration

Status: **FROZEN BEFORE CANDIDATE OUTCOMES WERE SCORED**
Frozen: **2026-09-09**

## Question and scope

Does point-in-time NOAA GFS LAMP/LAV station temperature guidance add useful
information to the corrected fixed-LST V5 operator-residual weather model? This
is a retrospective screen on the exact existing eight-station V5 surface: 57
civil-local decisions from 05:00 through 19:00, with the original station
eligibility, dates, folds, labels, weights, regularization grid, scale grid and
evaluation logic unchanged. The dates are already exposed. No result from this
screen alone can authorize production use or a global feature adoption.

## Comparator and candidate

- **C0:** byte-identified corrected fixed-LST V5 location model artifacts under
  `intraday_settlement_window_alignment_v1/v5_location/`.
- **C1:** C0's station-specific, date-weighted ridge with exactly four appended
  LAV fields: remaining-day maximum minus C0 operator-base location, first
  remaining valid-hour temperature minus current observed temperature, forecast
  age in minutes, and an explicit family-missing indicator.

No station-specific adoption rule or post-score transformation is permitted.
C0 already fits stations separately, so no new station interactions are added.
All numeric imputation, centering and scaling remain training-fold-only.

## Availability contract

Historical receipts are **not certified**. NOAA/MDL documents standard hourly
LAMP nominal cycles at `HH:30Z`. An official MDL paper describes operational
LAMP as available about 40 minutes after the top of the hour. The retained 2026
live smoke observed the `00:30Z` product with a `00:40:37Z` Last-Modified value,
but archive mtimes are not historical first-publication receipts.

The frozen primary research assumption is availability 30 minutes after the
parsed `HH:30Z` initialization. Sensitivities are 45 and 60 minutes. For each
decision, select the latest *expected* hourly run satisfying
`initialization + lag <= decision`. If that run is absent, duplicated,
conflicting, anomalous on a required horizon, or incomplete, the LAV family is
missing. There is no fallback to an older run. Archive Last-Modified and current
capture times never participate in selection.

## Forecast operator

Required remaining-day valid times are hourly UTC timestamps from the ceiling of
the decision time through the next fixed-LST midnight, start-inclusive and
end-exclusive. No interpolation is allowed. Every required valid time must be
present and numeric. Parser nulls and anomalies remain explicit. The numeric
value `99` is valid Fahrenheit guidance, not a missing sentinel.

The settlement boundary uses the versioned fixed-offset rules; civil IANA time
continues to define the decision grid. A value outside the fixed-LST day cannot
set the maximum.

## Evaluation and frozen gate

Primary score is paired C1-minus-C0 CRPS, averaged within station-date and then
equally across eight stations. Uncertainty is a 10,000-draw station-stratified
date bootstrap with seed 20260909.

`ADVANCE` requires all of the following:

- pooled CRPS difference at or below **−0.010°F**;
- pooled 95% interval upper endpoint below zero;
- at least six of eight station point estimates improve;
- no station interval lies wholly above zero;
- the point gain does not reverse at either stricter availability lag;
- primary complete LAV coverage is at least **95%**;
- equal-station mean absolute survival bias worsens by no more than **0.005**;
- all lineage/leakage checks pass.

`ADVANCE` means retain the fixed family for genuinely fresh confirmation; it
does not mean global adoption. Failure of the practical gate or material
degradation is `REJECT`. Coverage, lineage, availability, or statistical
uncertainty that prevents the comparison is `INCONCLUSIVE`.

Secondary diagnostics are center MAE, calibration, station, decision-time,
forecast-age, month, coverage/missingness, lag sensitivity, redundancy with C0,
row-eligibility equality, leave-one-station-out influence and the last C0 test
fold per station. That last-fold view is only the least-exposed available slice;
it is not untouched. No Kalshi prices or payouts may be used.
