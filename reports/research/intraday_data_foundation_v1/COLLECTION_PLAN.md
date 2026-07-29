# Intraday Data Foundation V1 Collection Plan

## Objective

Build a point-in-time, leakage-resistant data foundation for an intraday Kalshi
temperature strategy. Raw evidence is retained once, identified by source
metadata and SHA-256, and transformed only in separately versioned layers.

The first historical window is January 2018 through June 2026 for observations.
Market validation remains limited to dates where exact Kalshi history exists.

## Locked Identity

- Collection ID: `intraday_data_foundation_v1`
- Settlement stations: `KATL, KAUS, KBOS, KDCA, KDEN, KDFW, KHOU, KLAS,
  KLAX, KMDW, KMIA, KMSP, KMSY, KNYC, KOKC, KPHL, KPHX, KSAT, KSEA, KSFO`
- Chicago is `KMDW`, not `KORD`.
- Houston is `KHOU`, not `KIAH`.
- A station may not be substituted silently.

## Missingness Contract

- Raw source codes are preserved exactly in bronze files.
- Canonical nullable fields use an empty value, never a text placeholder.
- Every absent source, failed request, invalid identity, invalid payload, parse
  failure, or excluded row has a machine-readable reason code.
- Zero is a measurement only; it is never a missing-value substitute.
- A failed record remains retryable. Only a terminal `ok` record completes a
  station/product/month key.

## Phase 0: Preserve Existing Collections

1. Let geographic HRRR/GFS v2 finish without changing its policy, bundle, or
   checkpoint namespace.
2. Retry its transient NOAA gaps from the unchanged checkpoint.
3. Require complete coverage and source-identity recheck before evaluation.
4. Restart the stopped NBM VM from its existing checkpoint. The payload is
   complete; only the fail-closed source recheck and evaluation remain.

Acceptance:

- No duplicate or conflicting model-cycle/forecast-hour keys.
- All model rows have exact run, valid, archive Last-Modified, and collection
  times.
- Source identity recheck is complete with zero conflicts and zero unresolved
  request failures.

## Phase 1: NCEI ASOS Bronze

Collect direct NCEI station-month objects for Page 1, Page 2, and five-minute
ASOS data from January 2018 through June 2026.

Expected keys: `20 stations x 102 months x 3 products = 6,120`.

Each successful record requires:

- Exact source URL and object name.
- HTTP 200 HEAD and GET.
- Strong ETag, Last-Modified, and positive Content-Length.
- Matching ETag and Last-Modified between HEAD and GET.
- Exact downloaded byte length and SHA-256.
- Requested station and month identifiers in the raw payload.
- Deterministic gzip output with its own byte length and SHA-256.

The VM uploads a recursive checkpoint every 15 minutes. A restart skips only
verified `ok` keys and retries all failures.

## Phase 2: Intraday Forecast and Public Observation State

1. Extend NOAA-native HRRR collection to every hourly model cycle needed by
   decision times, not only the 00/06/12/18 cycles.
2. Preserve raw METAR/SPECI text, bulletin issue time, observation valid time,
   archive receipt time, revision identity, and parser version.
3. Build canonical weather state by an explicit as-of join:
   `available_time_utc <= decision_time_utc`.

Acceptance:

- A future valid time does not make a forecast unavailable; source publication
  time controls availability.
- A later METAR or CLI revision cannot enter an earlier decision row.
- Intraday rows are rejected when source availability is unknown.

## Phase 3: Settlement Labels and Station History

1. Archive NWS CLI and NOAA LCD evidence with revisions.
2. Collect NOAA HOMR station/equipment history.
3. Reconcile ACIS, LCD, and contract settlement values without overwriting
   disagreements.

Acceptance:

- Label value, issuing source, issue time, revision time, and contract mapping
  are separate fields.
- Disagreements are explicit audit records, not silently resolved.

## Phase 4: Spatial and Coastal Features

1. Freeze a versioned nearby-station graph before data collection.
2. Collect nearby ASOS/METAR observations for gradients and advection.
3. Add PORTS/NDBC coastal observations for LAX and other coastal markets.
4. Add cropped GOES source arrays and versioned cloud/burnoff features.
5. Retain Lake Michigan temperature only for contracts mapped to `KMDW`.

## Phase 5: Probabilistic and Execution Data

1. Add GEFS member-level forecasts after the compact deterministic baseline is
   frozen.
2. Run prospective Kalshi WebSocket collection for L2 snapshots, deltas,
   trades, sequence numbers, reconnects, and local receipt times.

Historical BBO candles can test quoted-price policies. They cannot certify
maker fills or queue position; that requires prospective L2 evidence.

## Gold-Layer Leakage Gates

The training/evaluation builder fails closed unless all gates pass:

1. Every row has station, event date, decision time, and source lineage.
2. Every feature has a known availability time no later than decision time.
3. Contract station mapping is exact and versioned.
4. Duplicate keys and conflicting source identities are absent.
5. Missing trajectories are excluded with reason codes.
6. Splits use complete event dates or weather regimes, never random intraday
   rows.
7. Hyperparameters and feature selection are fit inside each training fold.
8. Kalshi prices are excluded from weather-model training and used only in the
   locked trading-policy evaluation.
