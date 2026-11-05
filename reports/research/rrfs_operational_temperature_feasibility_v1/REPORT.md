# RRFSv1 Temperature Source Feasibility

Status: **FOUR POST-TRANSITION PRODUCTION CYCLE IDENTITIES, ONE-CYCLE TARGET COVERAGE, AND FOUR-FIELD OPERATIONAL S3/NOMADS PARITY PASS; ACCEPTED-INPUT TIMING AND VALUE OPEN**
Evaluation date: **2026-11-05**
Task: **#20**
Branch: codex/rrfs-operational-temperature-feasibility-v1
Base: 392209f8e69b4a2e01093180af1d79dc76b13c3c

## Question and scope

Can the NOAA/NCEP Rapid Refresh Forecast System (RRFS) supply a distinct,
causally available 2-m temperature forecast input for the frozen eight-station
C1+B daily-high model?

This phase verifies source identity, product/field, valid time, grid mapping,
payload decoding, and receipt evidence. It does not read labels, outcomes,
settlement records, market data, payouts, or score model predictions. It does
not change the C1+B comparator, run a long archive, or establish value.

A direct RRFS near-surface temperature forecast is a more direct candidate
mechanism than the HRRR planetary-boundary-layer-height feature under task #18.
However, C1+B already includes HRRR, GFS, GEFS, observation, and LAV terms, so
RRFS may be redundant. This source screen cannot resolve incremental skill.
The exact frozen schema, `full_history_c1_b_shadow_v1_model_space_input`
(SHA-256 `b856bd4b2471bc9a563bee04567d1cefb8b43a9d9204953a8791dc3812c4ec8c`),
has 29 ordered feature columns and no RRFS field. RRFS would be a new candidate
column, not an adopted model feature; source-family novelty alone does not prove
incremental information.

## Operational status and product identity

The controlling schedule is NWS Service Change Notice 26-48, updated
2026-10-15. It scheduled RRFS/REFS production for **2026-11-03** and says the
real-time parallel feed had been available since 2026-08-12 at
https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/para/. NCO's administrative
message on 2026-11-03 and the NOMADS update confirm RRFS/REFS entered operations
at 12Z that day. The NWS notice gives `/rrfs/prod/` as the post-implementation
root. A bounded NOMADS listing on 2026-11-04 found run-date directories directly
under that root, and the one production field documented below was retrieved
from that layout. The scheduled date was subject to deferral to 12Z on the next
eligible weekday if a Critical Weather Day, Enhanced Caution Event, or
significant weather required it; the NCO operational notice confirms the
transition occurred on the scheduled date.

The notice specifies hourly 3-km deterministic RRFS forecasts, with the
longer 84-hour runs at 00/06/12/18 UTC. Its deterministic 2-D CONUS filename
pattern is rrfs.tCCz.2dfld.3km.fFFF.conus.grib2; NCEP's product inventory
describes this listing as preliminary and warns that actual parameters can
differ. The captured .idx itself identifies the field, and the decoded GRIB
message binds its units and valid time.

NOAA technical documentation distinguishes RRFS's FV3 dynamics from HRRR's
WRF-ARW system. That makes RRFS a potentially distinct source family, not
evidence of incremental forecast skill.

Primary documentation:

- NWS SCN 26-48, updated October 15, 2026:
  https://www.weather.gov/media/notification/pdf_2026/scn26-048_Updated_RRFS_and_REFS_Implementation.aaf.pdf
  The current text version records the Nov 3 target, the 12Z next-eligible-weekday
  contingency, and the `/rrfs/prod/` post-implementation root:
  https://forecast.weather.gov/product.php?format=CI&glossary=1&issuedby=WSH&product=PNS&site=EWX&version=1
- NCEP/EMC RRFS product inventory (preliminary):
  https://www.nco.ncep.noaa.gov/pmb/products/rrfs/
- NOAA Technical Memorandum OAR GSL-76:
  https://repository.library.noaa.gov/view/noaa/72271
- NOAA Open Data registry entry for the public RRFS operations bucket:
  https://registry.opendata.aws/noaa-rrfs-ops/
- NCO administrative message confirming the 2026-11-03 12Z operational start:
  https://www.nco.ncep.noaa.gov/index.php
- NOMADS "What's New" operational update:
  https://nomads.ncep.noaa.gov/info.php?page=whatsnew

The registry identifies S3 bucket `noaa-rrfs-ops-pds` and its object-notification
topic, but its displayed scheduled date is still October 14. That date conflicts
with the later October 15 NWS notice above; use the current Service Change Notice
for the production date.

## Bounded real-source sample

One already completed 2026-10-29 00Z, f01 file was retrieved from the NOMADS
**parallel** feed:

- Index: https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/para/rrfs.20261029/00/rrfs.t00z.2dfld.3km.f001.conus.grib2.idx
- Data file: https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/para/rrfs.20261029/00/rrfs.t00z.2dfld.3km.f001.conus.grib2
- Index request started/completed: 06:12:25.444Z / 06:12:25.664Z
- Index size and SHA-256: 20,961 bytes; 0bee46a49a202910516deda152f6f98cfe23d6ae4d0a981a3e6f3d83c2660882
- Index line: 74:74894380:d=2026102900:TMP:2 m above ground:1 hour fcst:
- Field byte range: 74,894,380–76,576,468 inclusive (1,682,089 bytes)
- Range response: HTTP 206, completed at 06:12:25.963Z
- Range SHA-256: 6d21e2ab09e2c65fd680f1f7073c1770e4b38e853829023e554c9dbee39203ac
- Full object size from Content-Range: 341,604,115 bytes

The forecast is valid at 01:00Z; local retrieval was about five hours later. The
index object's Last-Modified value (01:55:19Z) is metadata only and is not
treated as first-public availability.

### Public S3 mirror check

The same 00Z/f01 CONUS object is available in the public bucket
`noaa-rrfs-ops-pds`. Its 22,034-byte index was received at 06:25:32.840Z
(SHA-256 `50c214e7fcb5cb6a4642e911a9dddbf468cc23a8bbc0299405da82c82cb988de`).
The index file is not byte-identical to NOMADS' 20,961-byte index, but both
identify the same field line and byte range. An S3 range request at
06:25:59.362838Z returned HTTP 206 for bytes 74,894,380–76,576,468, exactly
1,682,089 bytes, with the same SHA-256 as the NOMADS field payload. This
confirms byte parity for this one message, not a general mirror or archive
guarantee. The S3 object's 341,604,115-byte size and Last-Modified metadata
(`Thu, 29 Oct 2026 01:56:58 GMT`) do not establish first-public availability.

At 06:26:20.331541Z, a public S3 listing request for prefix
`rrfs.20261029/06/` returned HTTP 200 with zero keys. This is one point-in-time
absence observation; it does not establish when that cycle will appear. The
06Z/f01 receipt monitors later succeeded, but repeated 403/404 responses and
substantial polling gaps prevent a first-public-time or general absence claim; see
the receipt-time follow-up below.

One initial S3 range-check request used an invalid end offset because the index
record number was mistaken for the next byte offset. S3 returned HTTP 200 and
the whole 341,604,115-byte object; it was read once into memory, not saved.
After correcting the offset parser, the exact request returned HTTP 206 and the
1,682,089-byte indexed field. This anomaly is preserved in
S3_MIRROR_PARITY.json; no further full-object request is planned.

A metadata-only screen fetched the 00Z cycle's indexes for native `TMAX:2 m`
fields at leads f01–f18. All 18 returned HTTP 200 and contained the expected
consecutive one-hour maximum periods, from 0–1 through 17–18 hours. Their
indexed ranges total 30,229,642 bytes (28.83 MiB), with a median of 1,677,730.5
bytes (min 1,659,906; max 1,694,165). The initial f01 smoke fetched one payload;
the later full-cycle audit below fetched and decoded all 18. This sizes one
pre-implementation parallel-feed cycle and does not estimate a full event-driven
collector or the future production feed. Per-index identities and byte ranges
are in `TMAX_INDEX_COVERAGE.json`.

The full-cycle audit fetched every exact indexed TMAX range from both NOMADS and
public S3. Each endpoint returned 18 HTTP 206 payloads totaling 30,229,642 bytes;
all 18 cross-endpoint SHA-256 pairs matched, for 60,459,284 payload bytes total.
The unique messages decoded as consecutive one-hour maximum periods (0–1 through
17–18), valid at 01Z–18Z. For every lead, ecCodes verified the 2-m maximum-field
identity, 1,799 × 1,059 grid, 1,905,141 finite values, and all eight frozen C1+B
grid-map points. The manifest is
`TMAX_CYCLE_AUDIT_20261029T00Z_para.json` (SHA-256
`e34af4dd9b2e541b9418c9751eeed8c6cd04a7ab064d78f174da3d05db38fe65`). It records
per-request times, index and range headers, hashes, decoded windows, and station
values. Raw messages are ignored under
`data/external/rrfs_operational_temperature_feasibility_v1/raw/tmax_cycle_20261029T00Z_para/`.
The range-safe audit is `scripts/research/audit_rrfs_tmax_cycle_v1.py`. The
00Z `/para/` full-cycle manifest was generated by its version at SHA-256
`6e059d114e8dfdabc79502a9ce9e1d437ef5dbfb68b80fe90018d764cb4f0451`, with
seven focused tests passing at that checkpoint. The utility now also has a
single-endpoint mode for the production feed, with focused tests for that path
and for not inferring mirror parity from one endpoint. The initial
`/prod/rrfs/v1.0/rrfs.DATE/CC/` request returned HTTP 403. Metadata-only
listings then showed run-date directories directly under `/prod/rrfs/`, and the
audit URL builder was corrected to that observed layout. Fourteen focused tests
passed after the correction. The current script SHA-256 is
`282eceb80378437f31bbfb31f50b9c8babf34aed85f6e65992216acfc6a4df70`; manifests
record the script path and hash. One live production field is audited below.
Neither the earlier parallel samples nor this late production receipt
establishes historical first-public availability. No outcomes, labels, market
prices, prediction scores, or skill analysis are included.

### Extended 00Z TMAX window coverage through f032

The 2026-10-29 00Z `/para/` capture was extended to close the gap after f018.
The original f01-f18 manifest above, a new f19-f28 manifest, and a new f29-f32
manifest together cover every lead f01-f32 exactly once. All 32 messages decode
as the expected consecutive one-hour 2-m TMAX periods, all grid values are
finite, and all eight frozen C1+B station points match the existing grid map.
For every lead, the exact indexed NOMADS and public S3 payloads are byte
identical. The two new manifests report 16,643,892 bytes per endpoint for
f19-f28 and 6,601,397 bytes per endpoint for f29-f32. Across f01-f32, each
endpoint supplied 53,474,931 payload bytes (106,949,862 bytes combined).

This lead span also contains the complete fixed-local-standard-time date
window for the frozen station groups on 2026-10-29, using the offsets in
`configs/intraday_settlement_window_rules_v1.json`: KATL/KBOS use f006-f029,
KAUS/KMSY f007-f030, KDEN/KPHX f008-f031, and KLAX/KSEA f009-f032. These ranges
are 24 consecutive hourly maxima per group. This establishes bounded source
coverage for that one 00Z pre-implementation parallel cycle; it does not
establish that the fields were public before any eligible decision, that this
fixed-LST date is the canonical live decision schedule, or that the source
adds forecast skill.

The added manifests are:

- `TMAX_CYCLE_AUDIT_20261029T00Z_para_f019-f020-f021-f022-f023-f024-f025-f026-f027-f028.json`, SHA-256 `546410a209aaff409589cbeaf8e309e5bf9637d080638d6a25c901f824178484`.
- `TMAX_CYCLE_AUDIT_20261029T00Z_para_f029-f030-f031-f032.json`, SHA-256 `3f4284632658db28d6a958b47bd75267e0c327933eddca5ae9dc8895a729c9ba`.

The audit utility now accepts explicit lead lists and supports leads through
f084 for 00/06/12/18Z cycles, while retaining f01-f18 as its default and
preventing custom lead audits from overwriting that default manifest. The two
extended manifests were produced by script SHA-256
`abf62f6c0f0f8f28ddeb502e16dac8ada2d5c598a6cd69d2de1f9b270125b4f6`.

`SOURCE_SMOKE.json` and `S3_MIRROR_PARITY.json` record the original TMP request
and mirror check. `TMAX_FIELD_SMOKE.json` records the first TMAX payload smoke;
`TMAX_INDEX_COVERAGE.json` records the metadata screen; the new full-cycle
manifest binds every decoded TMAX lead to both endpoint payloads. The decode
audits bind these messages to the frozen eight-station C1+B schema and existing
HRRR grid map.

## Decode and station-grid check

ecCodes 2.50.0 decoded the original TMP message as 2-m instantaneous
`2t`, in K, with a one-hour forecast lead, valid at 01Z. All 1,905,141 values
were finite. At the eight C1+B stations, RRFS coordinates at the existing
indices matched the configured HRRR 3-km grid within 1e-5 degrees.
`DECODE_AUDIT.json` binds this sample; it is not a station-location or
settlement-source audit.

The native TMAX message decoded as `tmax` / Maximum temperature, in K, at 2 m
above ground, with `stepType=max`, `stepRange=0-1`, and validity at 01Z. This is
the 00–01Z one-hour maximum, not an instantaneous temperature. All 1,905,141
grid values were finite. ecCodes returned longitudes in 0–360 degrees; after
normalizing to [-180, 180), all eight existing C1+B map points aligned with the
HRRR coordinates. The exact metadata, values, and grid comparison are recorded
in `TMAX_DECODE_AUDIT.json`.

## Post-transition production field sample

NCO's 2026-11-03 administrative message confirms the RRFS/REFS production
transition at 12Z, consistent with NWS SCN 26-48 and the NOMADS operational
update. Metadata-only NOMADS listings returned HTTP 200 for `/rrfs/prod/`,
`/rrfs/prod/rrfs.20261103/`, and `/rrfs/prod/rrfs.20261103/12/`. These showed
the actual run-date directory directly under `/rrfs/prod/`; the requested
`/rrfs/prod/rrfs/v1.0/rrfs.20261103/12/` layout returned HTTP 403. The test did
not infer why that earlier URL failed. The audit builder now uses the observed
direct run-date layout.

One bounded 12Z cycle, f01 native TMAX field, was fetched from NOMADS on
2026-11-04. The index request completed at 01:31:57.019607Z (20,962 bytes;
SHA-256 `2f446c77d18212a10bac7a76e98d2f2798e3df6c07f28a0e5b5ef957137312df`).
Its line identifies `TMAX:2 m above ground:0-1 hour max fcst` at byte offset
83,247,806. The exact range request returned HTTP 206 for bytes
83,247,806–84,847,857 (1,600,052 bytes), completing at 01:31:57.744638Z with
SHA-256 `74931812c68defe7c057683527324bae22d793d95d1a0f72c143d26cfe80742c`.
ecCodes 2.50.0 decoded `tmax`, 2 m above ground, K, `stepType=max`,
`stepRange=0-1`, valid at 13Z on 2026-11-03. All 1,905,141 grid values were
finite and all eight frozen C1+B station grid points matched. The full audit is
`TMAX_CYCLE_AUDIT_20261103T12Z_prod_f001.json` (SHA-256
`f9ab2bd418de6d17fc5214b728098ec84a0c7ba443354289f0970abf663935c6`). This is
one endpoint and one field; it does not establish mirror parity or repeated
feed behavior.

The field was valid at 13Z on 2026-11-03 but first locally requested at
01:31:57Z on 2026-11-04, approximately 12 hours 32 minutes after valid time.
This receipt is too late to establish use at a preceding eligible decision.
The index's `Last-Modified` metadata is not treated as first-public
availability. Operational transition, production path, field identity, decode,
and grid checks pass once; consumer-ready timing before an eligible
event-driven decision remains open.

## Receipt-time follow-up

The 2026-10-29 06Z/f01 samples eventually became retrievable from both public
endpoints through these local requests. The native TMAX one-hour maximum field
was fetched at about 14:33Z, with identical 1,699,799-byte payloads and
SHA-256 `996e572713e57ab6739b278a9bfb2565edcd02d65f4d652509034a6683d88577`;
it is valid at 07Z. `TMAX_LIVE_FIELD_SMOKE_20261029T06Z.json` and
`TMAX_LIVE_DECODE_AUDIT_20261029T06Z.json` preserve the payload identity and
decode/grid checks.

Separate TMP monitors also completed: both NOMADS and S3 returned the 06Z/f01
index at 14:32:33Z and the exact indexed field range within the next second.
The 1,724,004-byte field payloads were identical (SHA-256
`094d320e6a4e793a119117692dfb8349602a464c37bc7b37a7ee9c2d37fb404f`). Their
request traces are `LIVE_RECEIPT_PARALLEL_T06Z_20261029.json` and
`S3_RECEIPT_PARALLEL_T06Z_20261029.json`.

These are local receipt observations, not first-public timing bounds. The TMP
traces contain 22 S3 attempts and 36 NOMADS polls but have multi-hour gaps and
DNS errors; after the last observed 404/403 around 06:48Z, a later DNS failure
was recorded around 12:08Z, with successful requests only around 14:32Z. Thus
the data may have appeared during the unobserved periods. The TMAX field was
valid at 07Z and reached these requests around 14:33Z, roughly 7.5 hours later;
that is not a source-latency estimate. `Last-Modified` values are metadata only.
Nothing here establishes first-public availability, timely use at an eligible
decision, or repeated behavior of the `/prod/` feed.

### Nov 4 fixed-LST window coverage from the 00Z production cycle

A one-field `f01` probe from the same Nov 4 00Z production run was locally
received at 02:51:27Z and verified the current `/prod/` TMAX field identity.
Its valid interval, 00–01Z, is before the Nov 4 fixed-LST settlement window at
all eight stations, so it is retained as an identity sample and excluded from
target-coverage counts.

The bounded follow-up captured the 27 exact TMAX ranges spanning the union of
all eight Nov 4 fixed-LST target windows. The index requests returned HTTP 200
and completed from 02:54:12Z through 02:57:36Z; exact range requests returned
HTTP 206 and completed from 02:54:13Z through 02:57:37Z. This was before the
earliest target-window start at 05Z. The latest audit completion was 02:57:43Z. Thus the
research-side capture was made in advance of every target interval in this
single cycle; it does not establish when the data first became public or when a
production consumer could accept it.

| Stations | Fixed offset | Nov 4 target interval UTC | Required 1-hour TMAX leads |
|---|---:|---|---|
| KATL, KBOS | UTC-5 | Nov 4 05Z–Nov 5 05Z | f006–f029 |
| KAUS, KMSY | UTC-6 | Nov 4 06Z–Nov 5 06Z | f007–f030 |
| KDEN, KPHX | UTC-7 | Nov 4 07Z–Nov 5 07Z | f008–f031 |
| KLAX, KSEA | UTC-8 | Nov 4 08Z–Nov 5 08Z | f009–f032 |

All 27 requested ranges decoded as consecutive one-hour 2-m maximum fields,
with finite values at all 1,905,141 grid points and the eight frozen C1+B
station points matching the existing grid map. The request totaled 44,019,472
payload bytes from NOMADS. The single-endpoint manifest is
`TMAX_CYCLE_AUDIT_20261104T00Z_prod_f006-f007-f008-f009-f010-f011-f012-f013-f014-f015-f016-f017-f018-f019-f020-f021-f022-f023-f024-f025-f026-f027-f028-f029-f030-f031-f032.json`
(SHA-256 `688083648564f1f9ece04cc9c24421ae8a32da43e0f1dc858bb23b32da0c0fd8`).
The f01 identity probe is
`TMAX_CYCLE_AUDIT_20261104T00Z_prod_f001.json` (SHA-256
`7c915e773ca8dfb43822a8dd806a6e2e2f2e50dbf7bb5261ce92083862376719`). The
complete one-cycle window capture supports source and valid-time feasibility;
it is not a model feature evaluation and does not prove first-public,
accepted-input, or repeated-cycle timing.

### Operational S3 production-key and field-parity smoke

NOAA's Open Data registry lists `noaa-rrfs-ops-pds` as the operational RRFS
bucket and says its object naming/layout aligns with the Service Change Notice.
The NWS notice gives the corresponding `rrfs.YYYYMMDD/CC/` product layout.
Sources: [operational RRFS/REFS bucket registry](https://registry.opendata.aws/noaa-rrfs-ops/),
[NWS SCN 26-48](https://www.weather.gov/media/notification/pdf_2026/scn26-048_Updated_RRFS_and_REFS_Implementation.aaf.pdf),
and [NCEP RRFS product inventory](https://www.nco.ncep.noaa.gov/pmb/products/rrfs/).

To verify the actual operational S3 key rather than infer it from the prototype
bucket, the 2026-11-04 00Z/f006 index was requested directly from
`noaa-rrfs-ops-pds.s3.amazonaws.com/rrfs.20261104/00/`. The S3 index returned
HTTP 200 (22,078 bytes) at 06:04:50Z. The exact indexed bytes
82,999,994–84,628,956 (1,628,963 bytes) returned HTTP 206 at 06:04:51Z. The
same index record and exact range from NOMADS identify
`TMAX:2 m above ground:5-6 hour max fcst`; both payloads have SHA-256
`24100c63302eefee59bdc3002bb32725ff9340be77df8db3db1c8804bf2112c4`. ecCodes
2.50.0 decoded the byte-identical field from S3 as 2-m `tmax`, K,
`stepType=max`, `stepRange=5-6`, valid at 06Z. All 1,905,141 grid values are
finite, and all eight frozen station-map points match.

This confirms the exact production S3 key and byte parity for this one field
only. The local S3 request completed about five minutes after the field's 06Z
valid time; the S3 `Last-Modified` header is metadata, not proof of first-public
time. The earlier 02:54Z NOMADS full-window capture is separate and does not
establish when the matching S3 object became publicly available. This is not
evidence of recurring S3 behavior, timely accepted-input availability, RRFS
skill, or Kalshi value. The complete request/receipt/decode record is
`TMAX_CYCLE_AUDIT_20261104T00Z_prod_f006.json` (SHA-256
`4d938ca7e431aec46fab8fc42bcc66238ad8427347bb5ec2cca7937842c6e61f`); the
retrieved GRIB range remains in the ignored raw-data directory named by that
manifest.

### Second post-transition production S3/NOMADS parity sample (Nov 4 06Z)

A bounded one-field audit checked the production 06Z/f006 TMAX message from
both the NOAA operational S3 bucket and NOMADS. The S3 index returned HTTP 200
at 10:10:05Z; its exact field range returned HTTP 206 at 10:10:06Z. NOMADS
returned its index at 10:10:07Z and the identical indexed field range at
10:10:07Z. Each payload was 1,651,747 bytes; the shared SHA-256 is
`b5cea7f581bef2e7ed08ffd01f9bf8a19cab96e66d1764b539b4ec157cbd5942`.

The decoded field is 2-m `tmax`, in kelvin, with `stepType=max`, `stepRange=5-6`,
and valid time 12Z. Its one-hour maximum period is 11–12Z, so the local receipt
preceded that period by about 50 minutes. The grid contains 1,905,141 finite
values, and all eight frozen station-map points pass. This is the third
post-transition production cycle and the second with exact S3/NOMADS field
parity. It is a research-side receipt; it does not establish first-public time,
receipt by the C1+B producer, or an eligible decision-time event.

The S3 `Last-Modified` header was `Wed, 04 Nov 2026 07:27:39 GMT`; the NOMADS
header was `Wed, 04 Nov 2026 07:26:35 GMT`. These are preserved metadata only,
not treated as first-public availability. Index and request identities, range
headers, parser identity, and decode checks are bound in
`TMAX_CYCLE_AUDIT_20261104T06Z_prod_f006.json` (SHA-256
`b17ab8fbdd68bb9943ea59f2056d3fc76552419406aef87a0bed5d170557f188`). The
1,651,747-byte indexed raw range is stored in the ignored raw-data directory
named in the manifest.

### Third post-transition production S3/NOMADS parity sample (Nov 4 06Z f007)

A single f007 TMAX range was audited from the same 06Z production cycle. Both
operational S3 and NOMADS returned HTTP 206 for the indexed 1,649,323-byte
range. The payloads match at SHA-256
`da4036153289d4b6aad25824803120a18c419ab70760acd6b1d5470e2b7634b6`.
The S3 index and range requests completed at 10:51:02.674Z and 10:51:03.656Z;
NOMADS completed its index and range requests at 10:51:04.345Z and
10:51:05.115Z. The manifest records completion at 10:51:16.631505Z.

The decoded field is 2-m `tmax`, in kelvin, with `stepType=max`,
`stepRange=6-7`, and valid time 13Z. Its one-hour maximum covers 12-13Z;
the local field-range receipts completed about 69 minutes before the interval
began. The grid contains 1,905,141 finite values, and all eight frozen
station-map points pass.

The S3 range response Last-Modified was Wed, 04 Nov 2026 07:29:06 GMT;
NOMADS reported Wed, 04 Nov 2026 07:28:12 GMT. These are preserved metadata
only and do not establish first-public timing. The exact request, range,
source, parser, and decode identities are bound in
`TMAX_CYCLE_AUDIT_20261104T06Z_prod_f007.json` (SHA-256
`36818bd6a1902dcfa598e6422d1e38e3a4ed2130de095cf6fd36a0f63136374c`).
The raw range remains in the ignored raw-data directory named in the manifest.

This adds a third post-transition field with S3/NOMADS parity. The f006 and
f007 receipts are from the same 06Z cycle, so they do not establish
cycle-to-cycle availability or acceptance by the C1+B event producer.

## Verdict and gates

**The pre-implementation parallel captures and three post-transition production
cycles pass field identity, decode, and existing HRRR grid checks for native
hourly-maximum TMAX. Three post-transition production TMAX fields have passed
exact NOMADS/operational-S3 byte parity and decode/grid checks: Nov 4 00Z/f006
and Nov 4 06Z/f006 and f007. The 00Z production cycle covers every Nov 4
fixed-LST target interval at the eight stations and was locally captured from
NOMADS before the target windows began. The separate 12Z/f01 sample was
received 12 hours 32 minutes after its valid time. The 06Z/f006 and f007
fields were locally retrieved at 10:10Z and 10:51Z, respectively, about 50
and 69 minutes before their 11–12Z and 12–13Z intervals. Those two receipts
are from one cycle. First-public and accepted-input timing, recurring
cycle-to-cycle availability, and model value remain open.**

**Recommendation:** retain RRFS as a candidate for a separately predeclared,
one-feature prospective test, but do not score it yet. The operational
transition, observed production layout, three-field S3/NOMADS parity across
the Nov 4 00Z and 06Z cycles, three production-cycle identities, and one
target-complete fixed-LST window capture are verified. Next, establish
recurring accepted-input receipts before eligible
event-driven decisions using the canonical schedule after the upstream C1+B
event-schedule/producer handoff. The current evidence does not justify feature
adoption or an edge claim.

The cleaner initial feature hypothesis is a remaining-window maximum built
from RRFS native hourly TMAX fields, minus the operator base, analogous to
`lav_remaining_max_minus_operator_base_f`. The board discussion also noted
that, under identical windows and eligibility, an RRFS-minus-HRRR disagreement
may be a reparameterization of this residual when the matching HRRR residual is
already present. This is design guidance only. No feature is adopted or frozen:
a future preregistration must specify interval alignment, eligible cycles and
leads, fixed-LST membership, receipt cutoff, and missing-source behavior against
the event-driven schedule.

Before any score:

1. The post-implementation production path and field identity are bound to the
   official notice and observed keys. Keep parallel-feed evidence separate from
   production evidence.
2. Obtain a production-shaped receipt tied to a defined eligible decision
   event. The 06Z/f006 and f007 fields were locally received before their
   respective 11–12Z and 12–13Z intervals, but neither receipt is tied to the
   producer event schedule or bounds first-public time; older receipts include
   hours-after-valid samples and intermittent polling.
3. Define the C1+B event-driven input schedule and producer. The frozen shadow
   schema has identity keys and feature columns but no fixed event schedule; the
   shadow ledger still has only its freeze entry.
4. Predeclare one RRFS-derived scalar against unchanged frozen C1+B rows, target,
   folds, and station-date uncertainty before opening evaluation labels. No
   candidate score is authorized by this source screen.
5. Keep exact settlement-source and revision gates open for any later market
   comparison. Source feasibility is not weather skill, executable edge, or
   trading profit.

No model scores, Kalshi prices, outcomes, labels, or settlement values were
used.

## 2026-11-04 18Z index-availability observation

Before polling, I froze a source-only observation of the Nov 4 18Z production
cycle's f006 and f007 TMAX index records in
`SOURCE_AVAILABILITY_PREDECLARATION_20261104T18Z.json`. The window is
18:20–21:00Z, with two-minute GET polls against the NOMADS production endpoint
and NOAA's operational S3 endpoint. The target intervals are 23–00Z and
00–01Z. The watcher captures request start/end, status, bounded response hash,
selected cache and server headers, and a hash-bound copy of each first index
response containing the exact TMAX record. A 404 is an observation at that
request only; 401/403 is treated as access-restricted and is not retried.

The expected index transfer is about 7 MB, based on the prior f007 index sizes
(21,005 and 22,078 bytes); the 2 MiB response cap bounds the 320-request window
to 640 MiB. C drive had 318,937,681,920 bytes free before collection. Five
focused tests passed. A live smoke retrieved and parsed the existing 06Z/f007
index from both endpoints and resumed from the persisted ledger without
repeating HTTP requests; the smoke ledger and manifest are preserved under
`availability_smoke_06Z_f007_20261104T18Z/`. A separate future-cycle check returned NOMADS 403 and
S3 404; the watcher classifies these differently and neither is treated as
first-public evidence.

This observation starts after the 18Z cycle time and only establishes what the
observer receives during its polling window. Poll cadence, cache behavior, and
the absent producer event schedule prevent a first-public or causal-decision
claim. An index record is not a complete field range or #21 consumer-accepted
input. Any successful target index will be followed by the existing bounded
payload/decode/grid audit; no model score, outcome, label, or market price is
part of this source-only observation.

### User-directed stop and clean handoff

The owner stopped the observer after shared-board message #1531 relayed the
user's direction to stop new collection and use existing data. By 18:56:30Z
the observer session was terminal; the last recorded request completed at
18:51:00.342339Z. The frozen 18:20–21:00Z window is incomplete by direction.
Its 24-record ledger passed the watcher parser and is hash-bound in
`availability_20261104T18Z/manifest_76cf5b7deed263eea31afb92dd0e296be02e28631d781432f16952387101c8a1.json`.
The ledger contains 15 S3 HTTP 404 observations, two NOMADS HTTP 403 responses,
and six S3 DNS failures. The last HTTP responses were S3 f006 at 18:34:01.740Z
and f007 at 18:32:01.986Z; both leads then failed DNS at 18:45, 18:47, and
18:51Z with 120/240/480-second backoff. No target index or payload was
observed. The original `manifest.json` is preserved as a stale `watching`
snapshot through 18:32Z; its SHA-256 is recorded in the recovery handoff.

This is not a completed availability trial and does not support an absence or
first-public-time claim after 18:34Z. It does not establish consumer
acceptance. The interruption, repair, stopped-at state, ledger and handoff
manifest are detailed in `OBSERVER_RECOVERY_20261104T18Z.md` and
`OBSERVER_STOP_HANDOFF_20261104T1856Z.md`. The narrow repair was pushed at
`d54cbc5` and adds no model or market score.

### 2026-11-05 00Z production TMAX f009 sample

A bounded current-cycle check retrieved the post-transition 00Z production f009
TMAX field from both official endpoints. The index GETs began at approximately
06:00:05Z (NOAA operational S3) and 06:00:07Z (NOMADS); the field requests
followed at 06:00:06Z and 06:00:07Z. Both exact byte-range responses were
HTTP 206 and carried the same 1,621,263-byte payload (SHA-256
f487bf739d3cb67c82fd850fbbac8cf57c33e8c4eaa7edb371628608b134f43c).

The GRIB decoder identified TMAX at 2 m above ground, an 8–9 hour maximum
forecast for the 2026-11-05 08:00–09:00Z interval. All 1,905,141 grid values
were finite, and all eight frozen station grid points were present. The audit
manifest is
TMAX_CYCLE_AUDIT_20261105T00Z_prod_f009.json
(SHA-256 EB7BBFB91CA2D0DFDB094BE51ABA2790B57C43ABE4C3974D5524547AF46F1D92).

This is one additional production-cycle field sample, not a complete
fixed-LST event window. Local research-side receipts do not establish
first-public availability or acceptance by the C1+B event producer. No labels,
outcomes, market data, model rows, predictions, or scores were used. The
source result supports continued prospective collection when the event
producer is available; it does not establish incremental forecast value.

The audit was completed with the repository virtual environment
(eccodes 2.50.0). An initial system-Python invocation lacked that dependency
and did not produce a decoded audit.

### 2026-11-05 06Z production availability observation

The new bounded watcher observed the f006/f007 target indexes from both
NOMADS and NOAA operational S3 on its first scheduled poll at 07:45Z. The
existing exact-range auditor then retrieved and decoded both hourly TMAX
fields from both endpoints. The payload pairs were byte-identical, all values
were finite, and all eight frozen station grid points matched. The valid
intervals were 11:00–12:00Z (f006) and 12:00–13:00Z (f007).

Full request, range, hash, and interpretation details are recorded in
`AVAILABILITY_OBSERVATION_20261105T06Z.md` and
`TMAX_CYCLE_AUDIT_20261105T06Z_prod_f006-f007.json`. The observer's first
successful poll and local decode precede both valid intervals, but this single
local capture does not establish first-public timing, acceptance by the C1+B
producer, repeated-cycle reliability, or model value. No labels, outcomes,
market prices, predictions, or scores were used. RRFS remains an unadopted
candidate pending the accepted-event schedule and a separately scored model
test.
