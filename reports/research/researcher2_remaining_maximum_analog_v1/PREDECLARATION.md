# Predeclaration: remaining-maximum analog distribution

**Experiment ID:** `researcher2_remaining_maximum_analog_v1`  
**Board task:** #87  
**Owner:** Researcher 2  
**Branch:** `codex/researcher2-remaining-maximum-analog-v1`  
**Base commit:** `2d9def9597a9eebcecf7c918bd09693df52aab70`  
**Data rule:** existing local/committed data only. No collection, refresh, network access, or external dataset use.

## Hypothesis and proposed information

The realized increment from the maximum already observed to the final daily high has a conditional shape that changes with season, civil-local time, and current forecast remaining-high potential. Historical same-station, same-clock analogs may represent that shape better than a single logistic distribution. The candidate adds an empirical conditional residual distribution; it does not add a new weather source. The proposed causal inputs are the point-in-time `max_temp_so_far_f` and `consensus_remaining_max_f` already in the frozen Stage-1 panel.

## Baseline and fixed candidate

The baseline is the frozen R7 #53 composite distribution on exactly 42,657 keys. Its center is `prequential_location_f`, its width is `candidate_scale_f`, and its saved survival vector and composite CRPS are retained as the reproduction reference.

The visible development dates are 2026-02-03 through 2026-06-29. The five #53 outer fold IDs and their observed event-date spans are: fold 1, 2026-02-03–2026-05-02; fold 2, 2026-03-02–2026-06-04; fold 3, 2026-04-01–2026-06-15; fold 4, 2026-05-01–2026-06-22; fold 5, 2026-05-31–2026-06-29. Fold rows overlap in calendar time and remain grouped as station-fold pairs. Historical analog training records come only from the existing Stage-1 panel, whose committed coverage begins in 2018-07 and extends through 2026-06, subject to the event-date cutoff below.

For each target row, define the current feature gap as `consensus_remaining_max_f - max_temp_so_far_f`. Eligible training analog rows must:

1. be from the same station and the same civil-local 15-minute slot;
2. have event date strictly earlier than the target event date minus seven calendar days;
3. be within 45 circular calendar-day positions on a 366-day calendar; and
4. have finite current-maximum, consensus-maximum, and daily-high label values.

Use one row per historical station-date. If a daylight-saving transition gives a station-date two UTC records at the same local slot, retain the record closest in feature-gap distance to the target; break an exact distance tie using the later UTC record. Among distinct eligible station-dates, select the 50 smallest absolute feature-gap differences; exact selection ties go to the more recent event date. The candidate terminal-high samples are the target's current maximum plus the selected historical values of `label_max_temp_f - max_temp_so_far_f`. Retain negative residuals; the observed maximum is a soft distribution origin, with no hard floor.

If fewer than 50 eligible labeled station-dates exist, or either target feature is missing, use #53 exactly. No parameter grid, feature search, station-specific fit, calibration fit, market-price input, or post-score tuning is allowed.

## Evaluation and gates

Score the candidate on the same integer Fahrenheit thresholds from 40 through 110 and the same CRPS convention as #53. First require the baseline survival vectors to reproduce saved #53 composite CRPS within `1e-6`. The primary contrast is equal station-date scoring with stations equally weighted; uncertainty is a 4,000-replicate bootstrap that resamples station-dates within each station (seed `20261105`). Report station, 05–09/10–14/15–19 local-time, event-month, coverage, tail, analog-support, and fallback breakdowns.

Advance to **fresh confirmation only** if every gate passes:

- CRPS delta (candidate minus #53) is at most `-0.005°F`;
- paired station-date bootstrap 95% interval upper end is below zero;
- at least 6 of 8 station means improve;
- no station worsens by more than `0.02°F`;
- central-90 absolute coverage error worsens by no more than 1 percentage point; and
- row-level 99th-percentile CRPS worsens by no more than `0.25°F`.

If the practical point gate fails, reject. If it passes but the interval crosses zero, label inconclusive. No result on these exposed dates constitutes fresh confirmation, a Kalshi edge, settlement-exact performance, or production readiness.

## Exposure and causal limits

The 42,657 ACIS-proxy labels, event dates, and #53 predictions are exposed development evidence. Earlier event labels may train later-date analogs only under the frozen date cutoff. The source archive does not certify that each historical target label was available by that cutoff, nor does it establish exact station settlement operators. No market data enters this experiment, so this experiment alone cannot show that the candidate beats Kalshi prices. The candidate may only advance to a separately predeclared translation and evaluation using existing market evidence, subject to the project's exposure and audit rules.

## Scoring allowance

One locked scoring run is allowed. The candidate distribution file must be written and hashed before the scorer opens the #53 test-label and saved-CRPS columns. The run consumes the allowance before outcome loading; failures after that point are recorded and do not permit retuning on these dates.
