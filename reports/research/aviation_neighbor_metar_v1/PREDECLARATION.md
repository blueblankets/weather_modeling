# Public Neighbor METAR Innovations vs Frozen C1+B

Experiment ID: `aviation_neighbor_metar_v1`  
Base commit: `392209f8e69b4a2e01093180af1d79dc76b13c3c`  
Predeclaration date: 2026-10-28  
Status: **FROZEN BEFORE CANDIDATE SCORING OR MARKET EVALUATION**

## Hypothesis

Recent surface observations at nearby stations, especially stations in the direction from which the target-site wind is arriving, contain information about an approaching air mass or coastal/front boundary. Three frozen spatial innovation summaries may improve the weather-only daily-high probability distribution beyond the frozen full-history C1+B model.

## Scope and comparator

The target stations are exactly the eight in `full_history_c1_b_shadow_v1/FROZEN_MODEL.json`: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA. Target, date, settlement, decision-time, and row eligibility follow the frozen C1+B parent contract. No station or timestamp is added or dropped to obtain more favorable coverage.

The parent is the unchanged frozen full-history C1+B model. The candidate appends exactly three features to the same 29 weather features. All candidate fitting uses weather inputs and weather settlement labels only. Kalshi prices, payouts, positions, and trade results are excluded from feature design, fitting, calibration, and weather scoring.

## Frozen station graph

Use the official AviationWeather.gov station-information endpoint. For each target, include METAR-capable stations at most 200 km away, excluding the target itself. Divide bearings from the target into eight 45-degree compass sectors and select the nearest station in each nonempty sector; ties use ascending ICAO identifier. Distance uses the Haversine formula and the source-provided station coordinates. The target and neighbor station set is immutable for this experiment; the graph artifact records the exact metadata and source response hashes.

## Frozen feature construction

At each candidate forecast decision, use only reports whose **local first-capture time** is no later than the decision time. A report is stale when its observation time is more than 90 minutes before the decision. For each usable neighbor, compute an upwind weight from the target METAR wind-from direction and the frozen graph:

`weight = exp(-distance_km / 100) * max(cos(neighbor_bearing - target_wind_from), 0)^2`.

Require target wind speed of at least 3 knots and a numeric wind direction. If the target wind or the needed source observations are unavailable, the affected feature is missing. Never substitute a downwind observation. Convert Celsius temperature differences to Fahrenheit by multiplying by 9/5.

The only candidate features are:

1. `metar_upwind_temp_delta_f`: weighted upwind-neighbor temperature minus target METAR temperature.
2. `metar_upwind_dewpoint_delta_f`: weighted upwind-neighbor dewpoint minus target METAR dewpoint.
3. `metar_upwind_temp_tendency_delta_1h_f`: weighted neighbor 1-hour temperature changes minus the target 1-hour temperature change. The earlier report must be 45–75 minutes before the current report and both reports must be available by the decision.

For each feature, a weighted mean is undefined when no eligible positive-weight neighbor exists and remains null. No additional features, sector combinations, radii, decay constants, stale-age limits, or station substitutions may be selected after candidate scoring begins.

## Availability, history, and data separation

The public AviationWeather.gov API is queried only for the frozen target and neighbor IDs. The bounded prospective collector stores immutable response snapshots, response hashes, source `receiptTime`, observation/report times, and local retrieval times. The local first-capture time is the conservative feature availability bound for confirmation; retrospective API responses do not establish what a consumer could have received at the historical decision time.

AviationWeather.gov describes a rolling 30-day history. Any archive data, or a separate long-history source such as NCEI Global Hourly/GHCNh, may support development and feature-coverage diagnostics only unless a separate audit proves point-in-time availability and source semantics. Retrospective results are not confirmation.

Before any candidate scoring, freeze the station graph, feature materializer, source manifests, and row-coverage preflight. The feature sidecar must have exact parent key parity. Missing candidate values remain null and are imputed using training-fold-only medians; missingness indicators and all other transforms are fit within the training fold. If exact key parity fails, stop at `NO_SCORE` rather than score a selected subset.

## Evaluation and gates

For retrospective development, retain the frozen date folds and score only the exact common parent keys. The primary metric is candidate-minus-parent CRPS, averaged within station-date and then equally across stations. The primary uncertainty interval is a 10,000-resample station-stratified event-date bootstrap with seed `20261028`.

A development result may advance only to fresh confirmation if pooled CRPS improvement is at least `0.010°F`, the primary 95% interval upper endpoint is below zero, at least six of eight station point estimates improve, and no station 95% interval is entirely worse. Preserve the C1+B tail guardrails: 95th-percentile absolute location error no more than 0.25°F above parent; >=5°F absolute-error rate no more than 1 percentage point above parent; and 99th-percentile per-decision CRPS no more than 0.25°F above parent.

Any confirmation sample begins on the first event-local date strictly after the candidate model is frozen. Use the first 75 complete dates across all eight stations, with a maximum 90 elapsed dates; otherwise report `INSUFFICIENT_COVERAGE`. Apply the same score and tail gates without alteration. No market-edge, execution, or production claim follows from a weather-only pass.

## Current status

No candidate feature score or market evaluation has been run. Initial public-source checks established API and neighborhood availability only. The next gates are to freeze the station graph from saved official station-information responses, implement the resumable collector, and establish historical development-data lineage before any scoring.
