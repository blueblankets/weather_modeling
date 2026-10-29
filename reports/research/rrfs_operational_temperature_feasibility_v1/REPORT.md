# RRFSv1 Temperature Source Feasibility

Status: **PRE-IMPLEMENTATION SOURCE SAMPLE PASS; DECISION-TIME AVAILABILITY OPEN**
Evaluation date: **2026-10-29**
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

The current controlling notice is NWS Service Change Notice 26-48, updated
2026-10-15. It schedules RRFS/REFS production for **2026-11-03** and says the
real-time parallel feed has been available since 2026-08-12 at
https://nomads.ncep.noaa.gov/pub/data/nccf/com/rrfs/para/. Its post-
implementation location is /rrfs/prod/. Therefore the feed sampled here is
**pre-implementation parallel data**, not operational output. Recheck the date
and exact production path at transition; implementation can move for a
Critical Weather Day or significant weather.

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
- NCEP/EMC RRFS product inventory (preliminary):
  https://www.nco.ncep.noaa.gov/pmb/products/rrfs/
- NOAA Technical Memorandum OAR GSL-76:
  https://repository.library.noaa.gov/view/noaa/72271
- NOAA Open Data registry entry for the public RRFS operations bucket:
  https://registry.opendata.aws/noaa-rrfs-ops/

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
NOMADS 06Z/f01 receipt monitor is separately recording repeated HTTP 403
responses and will not treat them as proof of absence or availability.

One initial S3 range-check request used an invalid end offset because the index
record number was mistaken for the next byte offset. S3 returned HTTP 200 and
the whole 341,604,115-byte object; it was read once into memory, not saved.
After correcting the offset parser, the exact request returned HTTP 206 and the
1,682,089-byte indexed field. This anomaly is preserved in
S3_MIRROR_PARITY.json; no further full-object request is planned.

A metadata-only screen fetched the 00Z cycle's indexes for leads f01–f18. All
18 returned HTTP 200 and each contained one matching 2-m temperature field.
Those indexed ranges total 30,696,687 bytes (29.28 MiB), with a per-field range
median of 1,706,167.5 bytes (min 1,682,089; max 1,724,973). This sizes one
completed parallel-feed cycle's extracted 2-m field only; it does not estimate
a full event-driven collector or the future production feed. Per-index hashes,
field offsets, and local request times are in INDEX_LEAD_COVERAGE.json. This
manual retrieval proves that the parallel endpoint served the field at 06:12Z;
it says nothing about when it first became available or whether it was
available at a C1+B decision.

SOURCE_SMOKE.json records the NOMADS request and byte-range identity;
S3_MIRROR_PARITY.json records the cross-endpoint parity check and bounded
availability observation.
DECODE_AUDIT.json binds the decoded message to the frozen eight-station
C1+B input schema and existing HRRR grid map. The ignored raw field sample is
under data/external/rrfs_operational_temperature_feasibility_v1/raw/.

## Decode and station-grid check

ecCodes 2.50.0 decoded the message as:

- short name 2t, name 2 metre temperature, units K;
- 2 m above ground, instantaneous, forecast lead 1 hour;
- data date/time 2026-10-29 00Z, validity 2026-10-29 01Z;
- Lambert grid, 1,799 × 1,059 points.

All 1,905,141 grid values were finite. At all eight C1+B stations, the RRFS
coordinates at the existing grid-map indices matched the corresponding
configured HRRR 3-km grid points within 1e-5 degrees, and each decoded
temperature was finite. This confirms the coordinate mesh for this one field;
it is not a separate station-location or settlement-source audit.

## Receipt-time follow-up

Two one-cycle monitors are running against the parallel-feed 2026-10-29 06Z
f01 index, one on NOMADS and one on the public S3 mirror. Through 06:42Z,
NOMADS returned repeated HTTP 403 responses and S3 returned 14 HTTP 404
responses. These statuses are preserved separately and are not treated as
first-public evidence. The S3 monitor records every local request and, on a
valid index response, will fetch only the exact 2-m field range after verifying
HTTP 206 and the matching Content-Range. The resulting local interval will
describe this monitor's own retrieval only; it will not certify the future
/prod/ feed or a general publication-latency rule. The live trace is
S3_RECEIPT_PARALLEL_T06Z_20261029.json.

## Verdict and gates

**The pre-implementation source sample passes product, field, decode, and
existing-grid-map checks. Model value and decision-time availability remain
open.**

**Recommendation:** keep RRFS as a candidate for a separately predeclared,
one-feature prospective test, but do not begin scored evaluation yet. First
observe the production transition and show that a production-shaped capture
arrives before eligible event-driven decisions. The current evidence justifies
preparing that gate; it does not justify feature adoption or an edge claim.

A natural single-feature hypothesis is an RRFS remaining-maximum 2-m
temperature residual against the operator base, analogous to the existing
`lav_remaining_max_minus_operator_base_f` input. The exact feature is not
adopted here: the future preregistration must freeze eligible forecast cycles
and valid hours, fixed-LST settlement-window membership, receipt cutoff, and
missing-source handling against the event-driven schedule.

Before any score:

1. Observe the actual production transition and bind the post-implementation
   object path, product identity, and field metadata. Do not treat parallel
   files as operational production evidence.
2. Obtain a production-shaped receipt record tied to a defined eligible
   decision event. This sample was retrieved hours after its valid time.
3. Define the C1+B event-driven input schedule and producer. The frozen shadow
   schema has identity keys and feature columns but no fixed event schedule; the
   shadow ledger still has only its freeze entry.
4. Predeclare one RRFS-derived scalar against the unchanged frozen C1+B rows,
   target, folds, and station-date uncertainty before opening evaluation labels.
   No candidate score is authorized by this source screen.
5. Keep exact settlement-source and revision gates open for any later market
   comparison. Source feasibility is not weather skill, executable edge, or
   trading profit.

No model scores, Kalshi prices, outcomes, labels, or settlement values were
used.
