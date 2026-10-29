# NDFD Edited Maximum Temperature Source Feasibility

Status: **SOURCE FEASIBILITY PASS; PREDICTIVE VALUE NOT TESTED**  
Experiment: `ndfd_edited_maxt_c1b_v1`  
Scope: frozen eight-station C1+B target set; source inspection and one live
archive-object decode; no labels, market data, or model scores.

## Research question

Can the NWS National Digital Forecast Database (NDFD) forecaster-edited daytime
maximum-temperature grids provide a station-scale, causally captured input for
a later fixed-LST settlement-aligned forecast experiment?

**Finding:** yes for source and parser feasibility. The sample contains an
operational MaxT GRIB grid and valid values at all eight frozen target points.
It is only a candidate additive feature. The available archive does not prove
when a particular revision first became available, and daytime MaxT is not
assumed to equal the settlement-day climate maximum. No forecast accuracy or
Kalshi edge has been measured.

## Source identity

The source is the public `noaa-ndfd-pds` S3 bucket, `us-east-1`, under
`wmo/maxt/YYYY/MM/DD/`; the selected product key prefix is `YGUZ98_KWBN_`.
NCEI describes NDFD as WFO forecasts and NCEP gridded model data enhanced by
WFO staff, and identifies the AWS archive as available from April 16, 2020 to
present. The AWS registry describes a seamless WFO/NCEP forecast mosaic, notes
that the WMO copy is organized by WMO element, and says updates can occur as
often as every half hour. An NCEI archive record independently identifies a
`YGUZ98_KWBN` object as Daytime Maximum Temperature.

- [NCEI NDFD source and archive description](https://www.ncei.noaa.gov/products/weather-climate-models/national-digital-forecast-database)
- [NOAA NDFD AWS Open Data Registry](https://registry.opendata.aws/noaa-ndfd/)
- [NWS NDFD product valid-time metadata](https://www.weather.gov/gis/NDFD_metadata.html)
- [NCEP GRIB2 Product Definition Template 4.8](https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_temp4-8.shtml)
- [NCEI example archive record for YGUZ98_KWBN](https://www.ncei.noaa.gov/thredds/catalog/model-ndfd-file_kwbn-old/201812/20181230/catalog.html?dataset=NDFD_kwbn-old%2F201812%2F20181230%2FYGUZ98_KWBN_201812301117)
- [Sample public S3 object](https://noaa-ndfd-pds.s3.us-east-1.amazonaws.com/wmo/maxt/2026/10/28/YGUZ98_KWBN_202610282346)

## Observed object and decode

The public listing for `wmo/maxt/2026/10/28/` contained 226 MaxT objects; 48
matched the selected `YGUZ98_KWBN_` key prefix and occupied 154,850,415 bytes.
This is one observed day, not a guaranteed daily rate. A 75-day projection at
that observed volume is 11,613,781,125 bytes (about 10.8 GiB); the collection
uses a 20,000,000,000-byte hard cap.

One `YGUZ98_KWBN_202610282346` object was retrieved as a feasibility sample:

| Evidence | Value |
|---|---|
| Object size | 3,130,551 bytes |
| SHA-256 | `aef155b18c8299eb3149f6f6efb08f2063c7a26a33183437239b640e92ab80bb` |
| WMO header | `YGUZ98 KWBN 282346` |
| Key issue time | 2026-10-28 23:46 UTC; agrees with WMO day/hour/minute |
| GRIB forecast reference time | 2026-10-29 00:00 UTC |
| Decoded MaxT bands | 3, with valid times on Oct 30, Oct 31, and Nov 1 UTC |
| Grid | 2145 × 1377 Lambert conformal CONUS grid |
| Frozen target points | All 8 mapped to valid MaxT values |
| Nearest cell-center distance | 0.37–1.40 km across the eight stations |

The source key and WMO issue time identify a forecast revision, not its first
availability. The sample was fetched after its archival timestamp. It is not
point-in-time evidence for any past decision.

The sample's GRIB fields use statistical-processing template 4.8. NCEP's GRIB
definition says the reference time plus forecast time marks the beginning of the
overall interval; the template separately carries the interval end and range
length. In this object, band 1 starts at `2026-10-29T12:00Z`, ends at
`2026-10-30T00:00Z`, and represents a 12-hour maximum. Bands 2 and 3 repeat that
12-hour interval on subsequent UTC dates. NWS's NDFD metadata lists the MaxT
product as valid at 00Z daily, consistent with these endpoint tags.

For the Oct 29 target date, that first NDFD window is 07:00–19:00 fixed LST at
KATL/KBOS, 06:00–18:00 at KAUS/KMSY, 05:00–17:00 at KDEN/KPHX, and 04:00–16:00
at KLAX/KSEA. It covers the main daytime period but not each station's complete
24-hour fixed-LST settlement window. The parser records forecast reference
time, forecast lead seconds, and valid-time endpoint, which jointly preserve
the interval bounds needed for a later feature mapping.

## Prospective capture startup

The 75-date local-receipt session started at `2026-10-29T03:32:02.112Z`.
Its first local date is October 29, 2026; the planned session end is
`2027-01-12T08:00:00Z`. The first listing yielded seven revisions (key times
00:16Z through 03:06Z), totaling 21,912,499 bytes. Their GET receipt times
started at `03:32:03.658Z`. All seven passed the parser and SHA-256 ledger audit;
the immediate repeated poll downloaded zero objects, confirming local resume
does not redownload verified bytes. Scheduled polls at `03:38:06.532Z`,
`03:43:07.463Z`, and `03:48:08.439Z` completed without errors and still found
seven keys. At `03:53:09.055Z`, the poll found and captured
`YGUZ98_KWBN_202610290346`, issued at `03:46Z`; its local GET receipt was
`03:53:09.607Z`. The ledger then held 16 entries. Subsequent polls at
`03:58:12.801Z` and `04:03:13.450Z` found no new keys. The full parse and
integrity audit after the latter poll passed with 18 ledger entries, eight
unique ready objects, 25,043,053 verified bytes, zero missed keys, and no
retryable, terminal, or stop events. A privileged process check confirmed the
collector still running under its lock.

For the first captured event date (October 29), fixed-LST midnight is 05Z for
KATL/KBOS, 06Z for KAUS/KMSY, 07Z for KDEN/KPHX, and 08Z for KLAX/KSEA. The
03:46Z issue captured at 03:53:09.607Z was therefore locally observed before
the event date began at every target. This establishes a usable prospective
starting snapshot, not the source's original publication time.

These initial revisions were already present in the public archive before the
local collector began. Their local receipt times can establish local observation
for later decisions, but are not evidence of original source availability.

Across the eight retrieved issue files (issue times `00:16Z` through `03:46Z`),
the first 12-hour MaxT band was unchanged at 0.1°F display precision at all
eight stations: KATL 76.0°F, KAUS 80.0°F, KBOS 65.9°F, KDEN 63.9°F, KLAX
71.0°F, KMSY 79.1°F, KPHX 87.0°F, and KSEA 53.0°F. The seven older files were
retrieved together during startup; only the `03:46Z` issue was captured in a
later poll. This is a narrow source-content observation, not a prospective
revision cadence result, forecast-accuracy result, or evidence of market edge.

## Causality and target alignment

The collector will use its own successful S3 GET response-receipt timestamp as
the earliest locally observed availability time. S3 `LastModified` is kept as
archive metadata only. Historical NCEI or S3 objects can help characterize
forecast content, but their archive timestamps do not establish a real-time
first-availability cutoff.

NDFD MaxT is a daytime maximum forecast element. Its forecast valid-time and
interval metadata must be mapped to the frozen event-local fixed-LST settlement
day before using a value. The GRIB raw bytes are retained so the interval can be
re-audited; the collection does not reinterpret a MaxT band as the observed
settlement label or as a hard lower bound. NOAA describes the product family as
forecasts from WFOs and NCEP, with WFO enhancement; the exact editing operation
and timing for an individual value are not exposed by this sample decode.

## Decision

Proceed with **source-only prospective capture** for the frozen C1+B station
set. Do not score forecasts or compare with Kalshi prices in this task. A later
experiment must be preregistered after the 75-date capture and the task #12
station settlement-source/payout binding are ready. That experiment must freeze
the valid-period-to-event-date mapping, local-receipt as-of rule, row eligibility,
weather baseline, market prices, and evaluation holdout before scoring.

## Limitations

- One sampled issue is source feasibility, not a seasonal or station-general
  performance result.
- The sample was obtained from the archive, not captured at first availability.
- No end-to-end station-label join, weather score, price comparison, or trade
  simulation was performed.
- 75-day volume is extrapolated from one observed UTC date and protected by the
  configured hard cap.
- Any modified NOAA data use must retain NOAA attribution and must not imply
  NOAA endorsement.
