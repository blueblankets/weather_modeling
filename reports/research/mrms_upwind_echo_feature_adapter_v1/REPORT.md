# MRMS Upwind Echo Feature Adapter v1

Status: **source adapter implemented; no model evaluation performed**  
Branch: `codex/mrms-upwind-echo-feature-adapter-v1`  
Experiment ID: `mrms_upwind_echo_feature_adapter_v1`

## Scope

This branch implements only the frozen source-processing block from the task #28 follow-up proposal. It reads accepted MRMS `MergedReflectivityQC_02.00` objects and decision rows containing the existing causal HRRR supplemental 10 m wind components and lineage. It does not load labels, Kalshi data, model predictions, or scores.

For each decision, the adapter emits:

- near echo fraction within 10 km;
- echo fractions in the 10–50 km and 50–100 km sectors within 45 degrees of the as-of wind-from direction;
- valid-cell coverage for each region;
- change in the far-minus-near fraction between the selected scan and the latest eligible scan 10–20 minutes earlier.

Decision JSONL rows use `station`, `decision_time_utc`, and a nested `wind` object returned by `causal_wind_context_from_forecast_index`. That object includes the source model, u/v components, cycle, assumed availability time, valid time, and existing staleness cap. If the helper returns no wind, retain its `wind_missing_reason` in the row and the adapter carries that explicit reason forward.

The 20 dBZ threshold is fixed. The radii use non-overlapping boundaries: near `[0,10]` km, middle `(10,50]` km, and far `(50,100]` km. For the lag comparison, both scans use the same wind direction available at the current decision, keeping the spatial sector fixed while measuring echo change. Missing cells at `-99`, `-999`, and the GRIB missing-value code remain missing.

## Causal and lineage checks

The adapter selects only accepted objects whose filename product time, completed GET receipt, and parse completion are no later than the decision. The current scan must be no more than 10 minutes old. The lag scan must be 10–20 minutes older than the current product time and have completed receipt and parsing by the same decision. The collector's `LastModified` timestamp is not used. Missing, late, or unaccepted scans produce explicit gap fields; no scan is forward-filled.

Wind direction is calculated from existing HRRR supplemental `u_wind_10m` and `v_wind_10m`. The helper calls the existing causal panel's cycle selector, which applies its `assumed_available_at_utc` gate and model staleness cap, then takes matching u/v values valid by the decision. The adapter repeats the availability, valid-time, and age checks from the supplied lineage. If either component or its lineage is unavailable, directional features and growth remain missing; near features can still be emitted.

The production grid contract is fail-closed: `regular_ll`, 7,000 by 3,500 points, 0.01-degree increments, the accepted 2,000 m MSL product metadata, scanning mode 0, i-consecutive order, and the exact first/last cell centers. The nearest row-major cell index and coordinates are cross-checked against the collector's EcCodes nearest-point audit for all eight frozen airports. The exact compressed bytes are SHA-256 checked before decoding and bound to the output manifest.

## Validation

- Focused adapter/parser suite: **16 passed**.
- Ruff: **passed**.
- Live accepted-object parser smoke: key `CONUS/MergedReflectivityQC_02.00/20261030/MRMS_MergedReflectivityQC_02.00_20261030-134836.grib2.gz`, SHA-256 `6C23126240B5B9596F7252128F81FD2FF8AFF371DC78A43519DD261F88F615DE`. EcCodes decoded 24,500,000 values; the production grid metadata and nearest indices for all eight stations matched the collector audit.
- At `2026-10-30T14:33:51Z`, the live collector manifest had no accepted scan meeting the proposed 10-minute age cap; the latest accepted product time observed was `2026-10-30T13:48:36Z`. This is one in-progress collector snapshot, not a final source-coverage verdict. No feature values or coverage rate were claimed from that as-of check.

## Limits and next dependency

The live parser smoke validates one accepted object and the grid mapping. There was no fresh scan meeting the as-of age cap at the observation time, so the adapter has not produced an eligible live decision row. The event-driven producer must supply the existing causal wind context in the documented JSONL shape before any integration. A separate predeclared task, at least 365 consecutive prospective source days, the replayable C1+B producer, and the settlement/label gate remain prerequisites to scoring. This branch establishes no predictive or trading value.
