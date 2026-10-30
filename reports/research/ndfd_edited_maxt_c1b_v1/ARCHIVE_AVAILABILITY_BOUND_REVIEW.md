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
Because NOAA currently identifies this WMO bucket copy as open to the public,
`LastModified` is a plausible lower bound on when the current object version
existed at this S3 path. If public access was enabled then, AWS's consistency
guarantee means the object could be read after its successful write. The
timestamp alone does not prove the historical access policy or first public
read time, and it must be bound to the exact bytes. This is not the same clock
as NDFD's upstream publication.

The public archive timeline adds a material qualification. NCEI says the AWS
NDFD archive covers April 16, 2020 onward, while AWS's July 15, 2020 public
dataset announcement lists NDFD among datasets then made available. The
sampled June 1 objects' `LastModified` timestamps therefore predate that
public-dataset announcement. These pages establish the archive's historical
coverage and a public-availability milestone, but do not give the bucket's
exact first anonymous-read time or prove that access began only on July 15.
They reinforce that object modification time alone is not evidence of when the
object became publicly readable.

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
version* if the current ETag is bound to the downloaded bytes and public reads
were allowed at that time. If a key was overwritten, its current
`LastModified` should exclude the current content from earlier decisions; it
does not recover the earlier bytes. A current, anonymous `ListObjectVersions`
request for 207 selected keys returned one `null` latest version for each, and
`GetBucketVersioning` returned no status. AWS documents that an absent status
means versioning was never enabled, so prior overwritten bytes are not retained
in this bucket. This does not prevent dating the current version, but it limits
historical revision recovery. Historical public-access policy and the exact
availability boundary around the S3 write are still unverified. Keep local
receipt as the adopted live-capture rule and leave historical scoring closed
until those conditions are accepted.

## Current S3 versioning and backfill probe

An anonymous, read-only S3 API sample was captured on 2026-10-30 from five
fixed WMO-key date prefixes: the first archived date, the next day, June 1,
2020, the NWSI 10-201 effective date, and October 29, 2026. The probe returned
207 current object records; every record had `VersionId=null` and was marked
latest. The bucket's `GetBucketVersioning` response had no `Status`, which AWS
defines as a bucket where versioning has never been enabled. This confirms the
current bucket has no retained earlier versions for these keys; it does not
reveal past anonymous-access policy changes.

| WMO-key folder date | Current objects | `LastModified` minus key issue time, minutes | More than 24h late |
|---|---:|---:|---:|
| 2020-04-16 | 17 | 66,115.83–66,596.72 (median 66,356.77) | 17/17 |
| 2020-04-17 | 46 | 64,698.77–66,110.45 (median 65,405.62) | 46/46 |
| 2020-06-01 | 48 | 1.35–8.35 (median 4.27) | 0/48 |
| 2023-11-21 | 48 | -0.28–5.07 (median 1.96) | 0/48 |
| 2026-10-29 | 48 | 1.90–7.38 (median 4.64) | 0/48 |

All 63 objects from April 16–17 currently have S3 timestamps on June 1, 2020,
about 45–46 days after issue. This is consistent with an archive backfill: for
those dates, `LastModified` is not the original NDFD/WMO issue or upstream
release time. From June 1 onward in these selected samples, the S3 copy was
usually written within minutes of the key issue time. The 2023 and 2026 rows
are selected dates, not a random sample of the archive; one 2023 key has an S3
timestamp 17 seconds before its nominal WMO issue time, further showing that
issue time and S3 object time are separate clocks.

A later 88-object ledger review through `2026-10-30T22:51:13.800Z` found
`LastModified` minus WMO issue of 1.733–7.383 minutes (median 4.550), and local
GET receipt minus `LastModified` of 0.022–458.974 minutes (median 89.571). The
12 newest objects were not listed locally between 16:41:42Z and 22:51:00Z; the
22:51 listing fetched issue keys from 16:46Z through 22:16Z, with successful
local GET receipts around 22:51Z. Although their S3 metadata predates the GETs,
that does not establish that those objects were publicly readable at those
earlier timestamps. For any causal feature, retain each local receipt and do
not backdate these 12 revisions.

The next successful listing (poll 242 at `2026-10-30T22:56:14Z`) added the
22:46Z issue at local GET receipt `2026-10-30T22:56:15.526Z`. The updated 89-object timing
snapshot through `2026-10-30T22:56:16.113Z` reports `LastModified` minus WMO
issue of 1.733–7.383 minutes (median 4.567) and local receipt minus
`LastModified` of 0.022–458.974 minutes (median 88.725). The additional object
does not resolve historical anonymous-read availability or change the
no-backdating rule.

For a retrospective feature using the current S3 object body, `LastModified`
could be tested as a strict version-eligibility cutoff: exclude that body from
decisions before the timestamp, and include it only after the timestamp plus
any separately predeclared clock-resolution guard. The early backfill rows
would then be excluded from their April decision dates. This is a
source-path-specific hypothesis, not a claim that the forecast was first
published then or that this source was publicly readable at that instant.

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
2. For historical S3 inclusion, the exact current object's list ETag is bound
   to the bytes used in the feature, and its `LastModified` is applied as a
   strict current-version cutoff; the April 2020 backfill sample is excluded
   from its earlier issue dates.
3. Historical anonymous-read availability is evidenced for the selected
   period. The current public API responses and current NOAA NODD registry do
   not prove the bucket's public-access policy at every historical timestamp.
4. A continuous local capture sample and archived operational objects are
   compared without replacing missing or late local receipts with archive
   timestamps. Any use of upstream NWS dissemination timing before the current
   NWSI 10-201 directive dated 2023-11-21 needs separate period-specific review.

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
- [NCEI's NDFD archive description](https://www.ncei.noaa.gov/products/weather-climate-models/national-digital-forecast-database)
  says AWS coverage begins April 16, 2020. AWS's [July 15, 2020 public-dataset
  announcement](https://aws.amazon.com/about-aws/whats-new/2020/07/new-aws-public-datasets/)
  lists NDFD among datasets made available then; neither source gives the
  bucket's exact first anonymous-read time.
- [AWS S3 object metadata](https://docs.aws.amazon.com/AmazonS3/latest/userguide/UsingMetadata.html)
  defines `Last-Modified` as the object creation date or latest modification
  date.
- [AWS S3 consistency model](https://docs.aws.amazon.com/AmazonS3/latest/userguide/Welcome.html#ConsistencyModel)
  documents strong read-after-write consistency for object PUTs and metadata
  reads.
- [AWS `GetBucketVersioning`](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetBucketVersioning.html)
  defines a response without a `Status` as the state where versioning was never
  enabled; [AWS `ListObjectVersions`](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectVersions.html)
  returns metadata for retained object versions.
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
- Latest full parser reparse:
  `data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261030T1643Z.json`,
  recorded at `2026-10-30T16:42:53.262Z`, 76 objects / 237,067,591 bytes,
  ledger tail SHA-256
  `9c51bdbc9198b78f340c92cc4be14d431858f3810a0080107161fd14840f8fb4`,
  artifact SHA-256
  `cd3bcf3b0d44d38544121d19e43cd45738daaf7d743fb114be9bff2192129794`.
- Catch-up full parser reparse:
  `data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261030T2252Z.json`,
  recorded at `2026-10-30T22:52:11.842Z`, 88 objects / 276,748,196 bytes,
  ledger tail SHA-256
  `4a855365c122a72299843e846ca11979a16f24516db8b19ded113013488da775`,
  artifact SHA-256
  `8db88d239feaa16a00ab31f33179a6f9e58049ba6b85035737ac7a10d0ca760a`.
- Updated 88-object S3 timing candidate:
  `data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T225200Z.json`,
  ledger SHA-256 `8195c80af66f870d595929cb2d2e6a303165ee6a2dc00e463bf25556c6a7b9b7`,
  artifact SHA-256
  `09e548c1a47ca2f3a8c1a9bbec9286bdf3e75a4e9dfa8be7539158d006617a7c`.
- Latest 89-object full parser reparse:
  `data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261030T2257Z.json`,
  recorded at `2026-10-30T22:57:26.766Z`, 89 objects / 280,929,419 bytes,
  ledger tail SHA-256
  `bc3d5d4cd79a86da1fa5e21000c8e2e04c2e39b4b588a3c7a70ad9c3904f5e4e`,
  artifact SHA-256
  `045d1cd196ac1ab35f0c4806b48e3feeaf035f35399301e39f8ed631744acfa7`.
- Latest 89-object S3 timing candidate:
  `data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T225700Z.json`,
  ledger SHA-256 `7ba7f9a69405e3b9ece43ffe0d93cb04c47577ac6c8301d34ad23ecb3b3e2533`,
  artifact SHA-256
  `777f4f547b73ea3d31675741992d30b205df553a8775df65a04108a2b2172a90`.
- Candidate S3 timing audit:
  `data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T162138Z.json`,
  SHA-256 `436aac7bd50ac7996f36c87f69a280bb008bbc82802979a5b42af799983a084d`.
- Anonymous S3 versioning/backfill sample:
  `data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_archive_samples_asof_20261030T163247Z.json`,
  SHA-256 `87ed01ed9d2cb0590396f7f9d92e06449258604218fbc9246531b50ce98fab77`.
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
