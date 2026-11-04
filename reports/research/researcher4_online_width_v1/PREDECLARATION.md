# Researcher 4 — online hierarchical uncertainty calibration

Task #45, branch `codex/researcher4-online-width-v1`.

The accepted C1+B model represents its daily-high distribution as a logistic
survival function around the 29-feature ridge center with a **constant scale
per station/fold**. This candidate freezes that center, target, numerical grid,
all 28 folds, 42,657 decision keys, and the baseline probabilities, and only
adjusts the scale. We test a strictly chronological *online* alternative to
the older V5 training-residual conditional-width model: estimate a few
station/time-band scale factors from **earlier OOF predictions**, never from
the historical calibration fold's in-sample model residuals.

At every fold boundary use outcomes of **prior** station-date OOF rows with
event date strictly before `first_test_date - 7 days`. A full seven-day gap
allows publication of completed daily outcomes; no same-date labels are
available to the candidate. Historical C1+B predictions themselves remain
source-assumption-qualified. Model updates are locked until the next fold.

There are three fixed civil-local time-of-day bands, and nine positive scale
multipliers. For each band, minimize historical date-balanced grid CRPS,
combining station-specific scores with equal-station historical scores using
the fixed `n/(n+30)` shrinkage weight. Each candidate multiplier receives
`0.025 * log(multiplier)^2` penalty so insufficient evidence defaults toward
the accepted B width. No global training until 40 prior station-dates (at least
5 from each participating station); no local variation until 10 prior
station-dates. These and all frozen gates are machine-readable in the registry.

The hypothesis is motivated by the prior V5 conditional-width retrospective
engineering improvement (-0.01620 F CRPS), and by ensemble postprocessing
work on the relationship of forecast spread, calibration and CRPS (Gneiting,
Raftery, Westveld & Goldman, *Monthly Weather Review*, 2005,
DOI:10.1175/MWR2904.1). This is a new C1+B chronological OOF-only method,
different from Researcher 5's nonlinear mean model, Researcher 6's mixture
stacking, and the previously rejected conditional discrete PMF heads.

The primary metric remains equal station / equal event-date weather CRPS; fixed
gate requires improvement by at least 0.01 F, upper 95% date-bootstrap bound
below zero, >=6 station improvements, no station significant worsening, p99
CRPS degradation <=0.25 F, and no station 90%-interval coverage degradation
over 0.03. Inspect every station and temporal band, with no post-score station
selection. This panel has ACIS proxy outcomes and historical availability
assumptions, so no result represents new independent confirmation, settlement
accuracy, or executable trading profit.

### Post-score metric implementation correction

The initial output used `log(9)` as the two-sided logistic interval radius
while labeling the resulting safety diagnostic as **central 90% coverage**.
`log(9)` is actually the central **80%** interval radius; the preregistered
central 90% gate requires `log(19)` (5th/95th percentiles). This is a coding
error in an auxiliary safety metric, not a permitted post-hoc new evaluation
gate or model modification. Correct the metric to `log(19)` and rerun the
**original unchanged 0.03 station coverage threshold**, then regenerate all
hash-bound metrics and decisions. Retain disclosure of the previous wrong
diagnostic; the candidate's model, selected multipliers, paired CRPS,
station/date folds, and primary gate are not changed.
