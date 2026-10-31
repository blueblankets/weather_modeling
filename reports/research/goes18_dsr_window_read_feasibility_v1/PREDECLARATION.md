# GOES-18 DSR Windowed Range Read Feasibility

**Experiment:** goes18_dsr_window_read_feasibility_v1
**Researcher:** Researcher 2
**Task:** #33
**Status:** Frozen before the corrected station-window comparison; no model score.

## Question and hypothesis

Can the fixed GOES-18 Enterprise DSR product be read for airport-centered windows with HTTP byte ranges at a transfer cost low enough to make prospective, receipt-timed collection practical? The scientific hypothesis is that a causally accepted DSR measurement may add direct surface-irradiance information to frozen C1+B during large daytime center misses. This task tests source access only. It does not test that hypothesis against labels or market prices.

## Fixed source and comparison

- NOAA public S3 object: ABI-L2-DSRF/2026/303/18/OR_ABI-L2-DSRF-M6_G18_s20263031800211_e20263031809520_c20263031815439.nc
- Expected object size: 36,702,988 bytes; ETag: f689e53901c63f15da25ef878552e0a0; prior full-payload SHA-256: a02fd0bc4c0c9ee26b600d94a10516888efaaf236fed944e0903db92108227a3.
- Eight airport locations and the same 5x5 station windows used by task #32. Pixel coordinates must independently match the #32 receipt.
- Compare unscaled raw DSR and DQF windows from the HTTP-range parser against a temporary, full-object parse of the same byte-hash-verified object. The full GET is for parity only and is excluded from the range efficiency numerator.
- HDF5 metadata preflight observed packed integer x/y coordinate axes; both scale factor and offset must be applied before projecting stations. The first exploratory probe omitted that coordinate decoding and is explicitly discarded.

## Frozen pass gate

Pass only if all conditions hold:

1. All eight station rows/columns equal the task #32 receipt.
2. Every raw DSR and DQF value in every 5x5 window equals the full-object reference exactly.
3. Each range GET returns HTTP 206, an exact requested Content-Range, and the same ETag as HEAD. The single full-reference GET returns HTTP 200 and matches the fixed object size and SHA-256.
4. The sum of unique range-response bytes is at most 25% of the object: 9,175,747 bytes. The validation full GET is reported separately.
5. No silent full-object fallback, missing pixel, parser ambiguity, or unrecorded retry occurs.

Any failed condition is a range-read NO-GO. Results apply only to this object and these windows.

## Bounds and forbidden conclusions

Use one object; at most one full GET for reference plus range requests capped at the threshold above. Store the full object only in a temporary directory and remove it after hashing and comparison. Preserve request status, range, returned byte count, ETag, and payload hashes in the receipt. Do not start a prospective or bulk collector in this task. Do not read outcome labels, probabilities, market prices, or compute weather/market scores. This historical object does not establish first-public availability. Any future model experiment needs separate source-receipt capture, an experiment registration, and the exact settlement and event-producer gates.
## Reference artifact

The fixed station rows, columns, station config receipts, and aggregate summaries are stored in source_receipts/task32_full_object_reference.json (SHA-256 8f529efea2f73a05360033f6925d7845dc28a46f6727e61b5a589ec9decbaaf2). It is derived from the task #32 source receipt at commit 6e85f64; the parent receipt SHA-256 is 134dfea69aac4f904279f8855989b0b2922142da351a7ed94b0349d43a8450b3. The full payload itself is not included. The current task will retrieve it once for raw-window equality and verify the predeclared payload hash.
