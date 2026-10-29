# NDFD C1+B Prospective Collection Protocol

Protocol status: **FROZEN BEFORE LIVE COLLECTION**  
Experiment ID: `ndfd_edited_maxt_c1b_v1`  
Protocol version: 1  
Purpose: establish a local first-receipt record for a candidate forecast input.

## Frozen identity

- Source: public NOAA NDFD AWS bucket `noaa-ndfd-pds`, `us-east-1`.
- Object tree: `wmo/maxt/YYYY/MM/DD/`.
- Selected product: `YGUZ98_KWBN_` (Daytime Maximum Temperature).
- Targets: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Target coordinates originate in station graph commit `923eafc`, graph SHA-256
  `6453789bc0c06776e21e05cc638920b5690763b85675b9f70b9612e95e014686`.
- Frozen coordinate mapping SHA-256:
  `fe9fde09256a8e8761d3e8b03b454f92fae90196c5ec7e17344934b830fd701c`.
- Station time zones, collector behavior, and raw/ledger destinations are bound
  by `configs/ndfd_edited_maxt_c1b_v1.json`; the session ledger records its
  SHA-256 at start.

## Capture window and cadence

1. Capture 75 complete event-local dates, starting with the first date that is
   wholly observed after the collector's recorded session start across all
   eight station time zones. Stop only after the last target station's 75th
   date is complete.
2. Poll only the current UTC date prefix every 300 seconds. Do not backfill
   prior UTC dates as if they had been observed in real time. At UTC date close,
   list the prior prefix once to record any keys that were not captured locally.
3. Fetch sequentially, with a 0.25-second gap between ready downloads and up to
   five request attempts. Stop with an explicit terminal session state if the
   20,000,000,000-byte raw-data cap would be exceeded.
4. Use anonymous public S3 reads. Do not incur paid/cloud collection costs.

## Object acceptance and ledger

For each listed product key, record the listing key, size, ETag, and archive
`LastModified`; then require the GET ETag and byte count to agree with the
listing. Save the exact object bytes, calculate SHA-256, validate the NDFD file
size wrapper and `YGUZ98 KWBN` super-header, and require its key and WMO issue
time to agree. Decode GRIB MaxT fields, retain reference/valid times and native
grid identity, map the nearest native-grid cell for each target, and retain the
station values in the hash-chained JSONL ledger.

The **successful local GET response-receipt timestamp** is the local availability
evidence. Bucket `LastModified` is archival metadata and must not be substituted
for first availability. For each closed UTC date, retain the listed keys, keys
locally ready, and listed keys lacking a locally captured ready object. A missed
or delayed key is not backfilled into a past as-of decision.

Terminal object-validation failures and retryable retrieval failures are
recorded separately. Resumption is idempotent; stored object size and SHA-256
are rechecked, and damaged ready files are fetched again. The audit rechecks the
ledger hash chain and all ready-object hashes.

## Exclusions and downstream gate

This collection does not read labels, market prices, or payouts; create a model
prediction; or calculate weather or trading performance. It does not make an
NDFD daytime-maximum band the settlement-day label or a hard floor. Forecast
interval metadata must be aligned to the station's frozen fixed-LST event date
before model use.

No performance scoring begins until the collection window is complete, task
#12 has bound the station-specific settlement source/version and payout, and a
separate experiment has frozen the as-of feature mapping, row eligibility,
baseline, market price definition, and untouched evaluation holdout. Only then
may a weather distribution be compared with executable Kalshi prices.
