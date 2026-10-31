# Source-only DSR/CSM overlap audit protocol

**Frozen:** 2026-10-31, before the prospective DSR run accepted any object.
**Scope:** receipt and scan coverage only; no weather labels, forecasts,
Kalshi prices, probabilities, model scores or trading outcomes.

## Inputs and identity checks

- DSR inputs are accepted receipts from the task #34 run directory. Require a
  valid receipt SHA-256, a matching `object_accepted` ledger event, GOES-18
  Full Disk DSR key, matching HEAD/listing size and ETag, successful HTTP 206
  range receipts, and parser/reference hashes matching `run_config.json`.
- CSM inputs are `accepted` events from the live task #26 capture ledger and
  its manifest. Require GOES-18 CONUS CSM product/key identity, HTTP 200,
  matching S3/response ETag and object size, a 64-character SHA-256, scan
  interval, first local listing time and completed local-retrieval time.
- Read both collectors' ledgers and manifests only. Do not edit either capture
  or claim a ledger's S3 `LastModified` value as first-public time.

## Matching rule and outputs

Treat a DSR and CSM scan as temporally aligned when their half-open scan
intervals have positive intersection:

`max(DSR_start, CSM_start) < min(DSR_end, CSM_end)`.

The audit reports DSR scans with any CSM overlap, CSM scans with any DSR
overlap, and the number and duration of unique overlapping pairs. It reports
first local listing and accepted-retrieval lags separately for each product;
those are local observation times, not NOAA publication times. Multiple CSM
scans may overlap one Full Disk DSR interval, so unique product-pair counts and
per-product scan counts are kept distinct.

For DSR, report each frozen station window's raw DQF=0 pixel fraction across
all accepted receipts and, separately, the subset with at least one CSM
interval overlap. This is a quality-flag coverage summary, not an irradiance
accuracy estimate. The #26 prospective stream is a CONUS CSM full-object
receipt stream with a KSEA geometry audit; this protocol makes no all-station
CSM pixel-quality claim.

If no valid post-start DSR receipt exists, the result is
`not_yet_estimable`; do not infer DSR absence, NOAA latency, or a model effect
from empty overlap. Any future feature/model/market evaluation needs its own
preregistration after the settlement and event-producer gates.
