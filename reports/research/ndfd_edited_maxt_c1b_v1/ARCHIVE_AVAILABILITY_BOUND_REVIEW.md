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
element, projection, and domain. In this capture, 73 of 74 adjacent GRIB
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

## Clocks that must stay distinct

| Clock | What it describes | What it does not establish |
|---|---|---|
| WMO issue time | Bulletin issue timestamp represented in the product key/header | NDFD production cycle or first availability to users |
| GRIB reference time | Forecast cycle timestamp encoded in the GRIB; the NWS GRIB design page calls it the production cycle | Exact release time of this WMO bulletin on the S3/NCEI path |
| NDFD public dissemination | NWSI 10-201 describes new/revised NDFD data becoming available at each hour; the AWS registry says its WMO copy can update every half hour | A per-object, per-path first-seen timestamp, maximum delay, outage guarantee, or exact edition mapping |
| Local successful GET receipt | Earliest time this collector has evidence it received an object | Original public availability before collection began |
| NCEI/S3 archive listing and `LastModified` | Archive inventory and archive object metadata | Operational forecast publication time or a real-time as-of cutoff |

In the 75 captured objects, WMO issue time and GRIB reference time differ by
13–24 minutes; 73 of 74 adjacent reference-time gaps are 30 minutes, and one
gap is 180 minutes. Issue-to-local-receipt lag ranged from 4.12 to 464.83 minutes;
the median was 76.13 minutes, with 34/75 at or below 60 minutes and 41/75 above
60 minutes. Long local lags are consistent with collector/network gaps and do
not show that NDFD publication was late. Conversely, a successful archive GET
only proves local observation at receipt. These counts come from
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

Do not use either candidate as an availability fact until all of the following
are checked for the exact product and period:

1. The GRIB reference time and WMO bulletin edition are mapped to the NDFD
   production/publication event for `YGUZ98_KWBN`.
2. The relationship among the hourly NWSI statement, the half-hour AWS WMO
   copy cadence, and the live `YGUZ98_KWBN` S3 path is resolved, including
   revisions, delays, outages, and retries; a maximum release delay is
   established before any historical inclusion rule is used.
3. A continuous local capture sample and archived operational objects are
   compared without replacing missing or late local receipts with archive
   timestamps.
4. Any historical use before the current NWSI 10-201 directive dated
   2023-11-21 receives a separate period-specific timing policy review.

The XML service's separately documented :25/:55 update schedule describes a
different service path and is not transferred to the GRIB/WMO product. The
current evidence supports timing sensitivity research, but no defensible
historical first-availability bound or retrospective NDFD score. No claim of
Kalshi-market edge is supported. Contract settlement source/operator/finality
gates remain open.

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
- Existing source qualification and receipt policy:
  `SOURCE_FEASIBILITY.md` and `INTERVAL_ALIGNMENT_AUDIT.md` in this experiment
  directory.
