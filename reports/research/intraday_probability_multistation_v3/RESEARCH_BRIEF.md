# Intraday Probability Model V3 — Untouched-Station Expansion Brief

Date: 2026-09-02

## Decision

Expand the already-frozen dense-distribution method from KLAX to three stations
that were not used to select the method: KATL, KAUS, and KSEA.  This is the
next falsification step before any Kalshi-price comparison.  It reuses the
completed V6 forecast table and recorded observation/label sources; it does
not rerun forecast collection or tune the model after seeing station results.

The three stations were chosen before opening their model scores:

- KATL: eastern-time airport, humid/subtropical core-market station.
- KAUS: central-time airport and geographic-holdout station.
- KSEA: Pacific-time airport with a marine climate distinct from KLAX.

Together they test time-zone handling, different climate regimes, and one
station from the earlier geographic holdout set.  They are not a claim of
universal performance across all 20 stations.

## Available evidence

### Forecasts

The completed V6 run contains checkpoint-selected, content-hashed shards for
all 20 stations through the 2026-06 partition.  The accepted checkpoint is
`f705931e22c4b44d8424d455821467722b5b89a373dd9c5fa2285822fb7321d9`.
Every station assembly must recheck that checkpoint's bundle and authorization
identities, then recheck every selected shard's byte length and SHA-256.

### Intraday observations

The NCEI DSI-6406 Page-2 terminal ledger contains `ok` objects for every month
from 2025-09 through 2026-06 for KATL, KAUS, and KSEA.  The existing parser
uses the official fixed-width temperature field, verifies station and UTC/local
standard clocks, rejects conflicts, and records the assumed 15-minute archive
availability delay.  Availability remains historical and uncertified.

### Daily labels

The recovered `acis_geographic_v2_daily_max` package contains 303 complete
daily maximum rows for each of 20 stations from 2025-09-01 through 2026-06-30.
Its manifest is SHA-256
`be81ee9b063f6bf587d5ad2a7fdb7b0303a0532e1591ceada6c3419ba72e620c`
and GCS generation `1785540850237274`.  The package has 6,060/6,060 expected
station-days, no missing or nonnumeric values, and a 20-record evidence ledger.
The generation receipt in this report directory binds each consumed station
CSV to its cloud generation and the manifest's content identity.

ACIS remains a NOAA-backed daily-max proxy, not yet proven byte-for-byte equal
to the first-published NWS CLI value used by every Kalshi contract.  Results
must therefore be described as weather-distribution validation, not trading
performance or settlement-exact accuracy.

## Frozen method and hypotheses

The conditional-width V3 method, features, walk-forward schedule, threshold
grid, and comparison rules remain those declared in the KLAX V3 protocol.
No station result may be used to change them during this experiment.

The source-only panel audit found fewer than 302 represented dates at each
station because whole decision groups with missing Page-2 observations are
excluded.  Before opening model results, the fold-count rule is therefore
made explicit: preserve the frozen 120 training dates, 30 calibration dates,
2-date embargo, and 30 test dates per fold, and run the maximum number of
complete sequential folds each station can support.  That yields 3 folds for
KATL (265 represented dates), 2 for KAUS (237), and 4 for KSEA (283).  This is
a coverage adaptation only; no feature, optimizer, calibration, threshold, or
selection rule changes by station.

Primary hypothesis: conditional uncertainty width has lower date-weighted CRPS
than the frozen fixed-width comparator when aggregated over the three untouched
stations.  Report the paired date-level difference and a station-stratified
uncertainty interval.

Required diagnostics:

- per-station and pooled CRPS for conditional width, fixed width, deterministic
  consensus, and date-weighted climatology;
- 50% and 90% interval coverage and mean width;
- early/mid/late decision-time bands;
- exact row/date coverage and all exclusions;
- monotonic dense threshold probabilities;
- a label/operator mismatch audit comparing max-so-far observations with ACIS.

Climatology remains a sanity reference, not the promotion gate.  Kalshi market
probabilities are a later benchmark after the weather model survives this
station test and exact contract/settlement mapping is frozen.

## Fail-closed acceptance gates

- Exact V6 checkpoint lineage and every consumed forecast shard pass.
- Exact NCEI terminal-ledger identity and every Page-2 object pass.
- Exact ACIS package manifest, evidence ledger, station entry, station CSV
  length, and SHA-256 pass.
- All three panels cover the declared common date surface or report exclusions
  explicitly; no silent station/month fallback is permitted.
- A repeated clean build is byte-identical.
- Focused parser, provenance, panel, and validation tests pass.
- No model or market claim is promoted if an identity or causal gate fails.

## Implementation order

1. Restore and verify the complete 20-station ACIS package and publish its
   generation receipt.
2. Strengthen daily-label normalization so it verifies the package manifest,
   evidence ledger, and per-station entry in addition to the CSV hash.
3. Materialize forecast, observation, and label layers for KATL, KAUS, KSEA.
4. Build and independently validate their causal panels.
5. Run the frozen V3 distribution method once, publish all station results,
   and decide whether broader 20-station scaling is justified.
