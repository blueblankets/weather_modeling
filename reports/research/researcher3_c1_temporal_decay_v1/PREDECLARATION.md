# Researcher 3 — C1 temporal-decay training weights

**Experiment:** researcher3_c1_temporal_decay_v1
**Board owner:** Researcher 3
**Branch/base:** codex/researcher3-c1-temporal-decay-v1 / da8372a2b9178ebbc42f810e33e912ba60542861
**Status:** registered before candidate scoring; one exposed historical development evaluation.

## Hypothesis and mechanism

A fixed one-year exponential half-life on full-history C1 training residuals will reduce held-out equal-station/event-date CRPS by at least 0.01°F versus uniform date weights, because recent forecast and observation behavior may better represent the current error regime. The candidate changes training weights only; it adds no predictors or data sources.

For training row i, start from the accepted equal-event-date weight and multiply by 2^(-age_i / 365), where age_i is elapsed days between that row's label_available_at_utc and the earliest calibration decision in the fold. Normalize weights to sum to the number of training event dates. Keep C1 features, location-floor rule, alpha grid, calibration score, logistic scale grid, threshold grid, stations, and exact test keys unchanged.

## Causal training and calibration boundaries

- Training candidates use the full Stage-1 eligible history strictly before the first calibration event date.
- A training row is retained only when its recorded label_available_at_utc is no later than the first calibration decision timestamp.
- Calibration rows use the original fold's calibration event dates, retaining only rows whose recorded label availability is no later than the first test decision timestamp.
- The test uses every original C1 +30-minute accepted, Stage-1 core-eligible test key. No test label is used for fitting or calibration.
- Both uniform and decayed arms use the exact same training, calibration, and test rows.

A pre-score label-availability audit of the existing baseline row contract found that its date-only full-history cutoff included 1,432 repeated training decision rows across the 28 folds whose labels became available after the first calibration decision. The new paired comparison excludes those rows from both arms and also applies the same exact label-availability cutoff to calibration rows. This corrected as-of comparator is not numerically interchangeable with the previously saved full-history result.

## Frozen population and scoring

- Data: frozen full-history Stage-1 C1 panel, 2018-07-01 through 2026-06-30; accepted +30-minute C1 features and fold identities; eight stations.
- Test: original 28 fold test partitions, with exact keys checked against the saved full-history C1 output (42,657 decisions).
- Target: existing ACIS weather-proxy daily-high label; not exact Kalshi settlement truth.
- Primary metric: decayed-minus-uniform full-distribution CRPS on integer thresholds 40–110°F; average repeated decisions within station/event date, dates equally within each station, then stations equally.
- Uncertainty: 10,000 station-stratified event-date bootstrap draws, seed 20261104.
- Advance only if the mean improvement is at least 0.01°F, the 95% interval is wholly below zero, at least six stations improve, and no station regresses by more than 0.02°F. Otherwise reject or record inconclusive.
- Report station, early/midday/late, central-90 coverage, calibration selection, and effective training dates. No market prices, bracket RPS, or trades are evaluated.

This is exposed retrospective development evidence. It cannot establish fresh confirmation, exact-settlement accuracy, a Kalshi edge, or executable profitability.

## Literature motivation

Prior operational work has used decaying-average bias calibration, and research on recalibration compares rolling training periods using out-of-sample evaluation. Those results motivate this controlled question; they do not predict the result here:

- Zhu et al., “Bias Correction for Global Ensemble Forecast,” *Weather and Forecasting* (2012), [DOI: 10.1175/WAF-D-11-00011.1](https://doi.org/10.1175/WAF-D-11-00011.1).
- Hamill et al., “Best Practices for Postprocessing Ensemble Climate Forecasts. Part I: Selecting Appropriate Recalibration Methods,” *Journal of Climate* (2017), [DOI: 10.1175/JCLI-D-15-0868.1](https://doi.org/10.1175/JCLI-D-15-0868.1).
