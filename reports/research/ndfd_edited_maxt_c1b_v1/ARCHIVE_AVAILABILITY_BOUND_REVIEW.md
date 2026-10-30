# NDFD archive availability bound review

As of: 2026-10-30
Status: **candidate timing hypothesis only; not adopted; no score**
Scope: operational `YGUZ98_KWBN` edited daytime-maximum GRIB objects and the
current prospective capture. This review does not change the settlement target,
forecast model, trading decision time, or source acceptance gates.

## Finding

The public evidence documents different cadences at different levels. Current
NWSI 10-201 says new or revised data are made available in NDFD at the top of
each hour. NOAA's AWS registry describes the `wmo/` prefix as a copy of NDFD
GRIB and gives an update frequency of as often as every half hour, varying by
element, projection, and domain. In this capture, 74 of 75 adjacent GRIB
reference-time gaps are 30 minutes and one is 180 minutes. The older NWS GRIB
design page says NDFD is produced once an hour, which does not match these
captured half-hour cycles. None of these statements specifies first-public
availability for each `YGUZ98_KWBN` object on the NCEI/S3 route.

Treating an object as available only from `GRIB reference time + 60 minutes`
would be a useful delayed-cutoff stress case. It is not a certified conservative
bound: the documents do not guarantee a maximum release delay, and the WMO
bucket may refresh on a half-hour cadence. Do not use this hypothetical cutoff
for retrospective causal inclusion until its relationship to the exact object
and archive path is verified. It is not an adopted project rule.

The current prospective collector's successful local GET receipt remains the
only measured as-of time for these captured objects. Keep those receipt times
unchanged. The five missed October 29 keys remain missed; do not backfill them
or assign them earlier availability from issue time, cycle time, or archive
metadata. No labels, quotes, payouts, or forecast scores were used here.

AWS's documented S3 semantics create a separate, more source-specific
hypothesis: `LastModified` records an object's creation or latest modification,
and S3 provides strong read-after-write consistency after a successful PUT.
Because NOAA identifies this WMO bucket copy as open to the public, the
timestamp may identify when the current archive object version became available
through this specific S3 path. The conditions still need validation: the
timestamp must be bound to the exact bytes, and public access must have been in
force at that time. This is not the same clock as NDFD's upstream publication.

## Clocks that must stay distinct

| Clock | What it describes | What it does not establish |
|---|---|---|
| WMO issue time | Bulletin issue timestamp represented in the product key/header | NDFD production cycle or first availability to users |
| GRIB reference time | Forecast cycle timestamp encoded in the GRIB; the NWS GRIB design page calls it the production cycle | Exact release time of this WMO bulletin on the S3/NCEI path |
| NDFD public dissemination | NWSI 10-201 describes new/revised NDFD data becoming available at each hour; the AWS registry says its WMO copy can update every half hour | A per-object, per-path first-seen timestamp, maximum delay, outage guarantee, or exact edition mapping |
| Local successful GET receipt | Earliest time this collector has evidence it received an object | Original public availability before collection began |
| S3 `LastModified` | S3 object creation or latest-modification time; a candidate storage-time clock for the current S3 version | Upstream WMO/NDFD release time, historical public-access state, or prior versions when overwrite history is unavailable |

## S3 object time as a candidate availability signal

AWS documents `LastModified` as the S3 object's creation date or latest
modification date, whichever is later. AWS also documents strong read-after-write
consistency: after a successful object PUT, subsequent reads return the written
object. NOAA's NDFD AWS registry describes the `wmo/` prefix as a copy of the
NDFD GRIB data and says NOAA data disseminated through NODD are open to the
public. Together, these facts make `LastModified` a plausible time by which the
current version of an exact S3 object was stored and readable at that path.

The prospective ledger provides a narrow, checkable sample. As of
2026-10-30T16:21:38Z, its 76 ready objects are 76 distinct keys with no
recorded `OBJECT_REPAIRED` entries. A full parser reparse at this ledger tail
passed for 76 objects / 237,067,591 bytes; the ledger still records the five
missed October 29 keys. The collector verifies the GET response ETag against
the listing ETag, and repeated polls re-fetch a key if that ETag changes. In
this sample,
`LastModified` was 1.733–7.383 minutes after WMO issue time (median 4.600
minutes). Local successful GET receipts followed `LastModified` by 0.022–458.974
minutes (median 72.167 minutes). This pattern is consistent with the S3 copy
being created close to issuance and the collector sometimes observing it much
later. It does not prove the archive's earlier access-control or version
history.

This candidate could support historical eligibility for the *current archived
version* if validation confirms that the S3 timestamp belongs to the exact
version retrieved, that public reads were allowed at that time, and that the
archive did not serve a materially different same-key version between that
timestamp and the decision. If a key was overwritten, the current version's
`LastModified` should exclude that current content from earlier decisions; it
does not recover the earlier bytes. If a versioning or access-policy history
cannot be established, retain local receipt as the validated as-of clock and
leave historical scoring closed.

The reproducible source-only audit is
`scripts/research/audit_ndfd_s3_lastmodified_candidate_v1.py`. Its snapshot,
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T162138Z.json`,
records the 76 per-object timestamps and ETags, the input ledger hash, and the
summary above. Its SHA-256 is
`436aac7bd50ac7996f36c87f69a280bb008bbc82802979a5b42af799983a084d`. A
preceding 75-key snapshot at 16:16:35.867Z is preserved as
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T161635Z.json`
(SHA-256 `6dd659607249a0bceefa5015bae9b86dce4b23f0a28332e9f4f8b2ec35e0e20b`).
Neither audit nor sample reads labels, market data, payouts, or model scores.

The separate 75-object cycle-clock audit as of 15:52Z found that WMO issue time
and GRIB reference time differed by 13–24 minutes; 73 of 74 adjacent
reference-time gaps were 30 minutes, and one gap was 180 minutes.
Issue-to-local-receipt lag ranged from 4.12 to 464.83 minutes; the median was
76.13 minutes, with 34/75 at or below 60 minutes and 41/75 above 60 minutes.
Long local lags are consistent with collector/network gaps and do not show
that NDFD publication was late. Conversely, a successful archive GET only
proves local observation at receipt. These counts come from
`grib_cycle_clock_audit_asof_20261030T155218Z.json` (SHA-256
`04dec9fd3ca3b055f7897ebfb9756b9f1da653ae2eb5f0ae7e2081906540a92b`).

## Candidate cutoff and limits

For timing sensitivity only, one may test a delayed cutoff of
`GRIB reference time + 60 minutes`. This tests how a one-hour delay changes
eligibility; it does not follow as a guaranteed bound from the hourly NWSI
language or the half-hour AWS registry cadence. A boundary-based alternative
would round a production cycle forward to the next documented hourly
dissemination boundary, but it also needs the bulletin-to-cycle mapping and
product-path behavior verified.

Do not use the reference-time scenarios as availability facts, or use S3
`LastModified` for historical feature inclusion, until all of the following
are checked for the exact product and period:

1. The GRIB reference time and WMO bulletin edition are mapped to the NDFD
   production/publication event for `YGUZ98_KWBN`.
2. AWS/NODD's transfer and access semantics confirm that the object version
   indicated by `LastModified` was publicly readable on the S3 path at that
   time, with any overwrite, delete/recreate, delay, outage, and retry behavior
   accounted for; reconcile this with the hourly NWSI statement and half-hour
   WMO-copy cadence.
3. A continuous local capture sample and archived operational objects are
   compared without replacing missing or late local receipts with archive
   timestamps.
4. Any historical use before the current NWSI 10-201 directive dated
   2023-11-21 receives a separate period-specific timing policy review.

The XML service's separately documented :25/:55 update schedule describes a
different service path and is not transferred to the GRIB/WMO product. The
current evidence supports both timing sensitivity and a conditional S3
object-version clock investigation. It does not yet establish an adopted
historical first-public cutoff or support a retrospective NDFD score. No claim
of Kalshi-market edge is supported. Contract settlement source/operator/
finality gates remain open.

## Evidence and sources

- Current [NWS directives catalog](https://www.weather.gov/directives/010)
  identifies NWSI 10-201 as current.
- [NWSI 10-201, National Digital Forecast Database Specifications](https://www.weather.gov/media/directives/010_pdfs/pd01002001curr.pdf),
  §4.3, describes the dynamic grid production/revision process and hourly
  dissemination; §4.7 identifies NWS-hosted GRIB access. The directive is dated
  2023-11-21.
- [NOAA NDFD AWS Open Data Registry](https://registry.opendata.aws/noaa-ndfd/)
  identifies the `wmo/` prefix as a copy of NDFD GRIB and states updates can
  occur as often as every half hour, depending on element, projection, and
  domain.
- [AWS S3 object metadata](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingMetadata.html)
  defines `Last-Modified` as the object creation date or latest modification
  date.
- [AWS S3 consistency model](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)
  documents strong read-after-write consistency for object PUTs and metadata
  reads.
- [NWS NDFD GRIB design](https://graphical.weather.gov/docs/grib_design.html)
  identifies the GRIB reference time as the NDFD production cycle and says the
  database is produced once an hour; the latter cadence conflicts with the
  2026 half-hour reference cycles in this sample.
- [NWS Digital Weather XML service](https://digital.weather.gov/xml/rest.php)
  documents a distinct twice-hourly XML service update schedule; it is not
  evidence for the WMO/GRIB archive path.
- [NCEI NDFD product and archive description](https://www.ncei.noaa.gov/products/weather-climate-models/national-digital-forecast-database)
  and the [example `YGUZ98_KWBN` archive record](https://www.ncei.noaa.gov/thredds/catalog/model-ndfd-file_kwbn-old/201908/20190831/catalog.html?dataset=NDFD_kwbn-old%2F201908%2F20190831%2FYGUZ98_KWBN_201908312249)
  describe the archive/product identity; archive timestamps do not substitute
  for operational first-availability evidence.
- Local cycle audit:
  `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T155218Z.json`,
  SHA-256 `04dec9fd3ca3b055f7897ebfb9756b9f1da653ae2eb5f0ae7e2081906540a92b`.
  Across its 75 rows there are 74 adjacent reference-time gaps: 73 are 30
  minutes and one is 180 minutes.
- Local latest interval alignment:
  `data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T1552Z.jsonl`,
  SHA-256 `8f0b1abfe8c0e054cae347438795718ca1a04d155b249220ad6c9233f58131ff`.
- Local capture audit:
  `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T155652Z.json`,
  SHA-256 `03fff3ecd263e27e14d3a82d4fa592843c133bcb12d239a45f1ca088c1855cce`.
- Candidate S3 timing audit:
  `data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T162138Z.json`,
  SHA-256 `436aac7bd50ac7996f36c87f69a280bb008bbc82802979a5b42af799983a084d`.
- Preceding 75-key S3 timing snapshot:
  `data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T161635Z.json`,
  SHA-256 `6dd659607249a0bceefa5015bae9b86dce4b23f0a28332e9f4f8b2ec35e0e20b`.
- Candidate audit input ledger:
  `data/raw/ndfd_edited_maxt_c1b_v1/collector_ledger.jsonl`, SHA-256
  `5995c4d5e2f914e166baada404dee0a7db80198fca716f38688dea89eecd9292` at
  `2026-10-30T16:21:38.105Z` (ledger tail SHA-256
  `2bbf8fd708c50f0de2d89d6e3300a8241c022b8b133b7cae56b341a42cc3c88d`).
- Existing source qualification and receipt policy:
  `SOURCE_FEASIBILITY.md` and `INTERVAL_ALIGNMENT_AUDIT.md` in this experiment
  directory.
