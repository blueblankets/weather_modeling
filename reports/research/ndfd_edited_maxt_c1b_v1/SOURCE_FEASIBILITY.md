# NDFD Edited Maximum Temperature Source Feasibility

Status: **SOURCE FEASIBILITY PASS; PREDICTIVE VALUE NOT TESTED**  
Experiment: `ndfd_edited_maxt_c1b_v1`  
Scope: frozen eight-station C1+B target set; source inspection and one live
archive-object decode; current contract rules checked only for the future label
dependency; no labels or quote values were used or scored.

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
- [NWS Instruction 10-201, National Digital Forecast Database specifications](https://www.weather.gov/media/directives/010_pdfs/pd01002001curr.pdf)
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

The current NWS Instruction 10-201 defines CONUS daytime MaxT as the maximum
temperature for 07:00–19:00 Local Standard Time and states that MaxT grids are
valid over 12- or 13-hour periods. The sampled GRIB bands are 12 hours and their
station-local endpoints match the daytime interval for the target stations.
This confirms that the sampled value is a daytime component of the fixed-LST
settlement day, not a 24-hour settlement maximum or a hard lower bound.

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

## Historical archive exact-key coverage

A metadata-only S3 inventory scanned the selected `YGUZ98_KWBN_` WMO prefix
for embedded issue dates `2020-04-16` through `2026-06-30`, matching the
available overlap with the model-history period. The audit paginated 76
month-folder prefixes (through July 2026 to include late-filed June issues)
across 543 `ListObjectsV2` responses between `06:19:17.045Z` and
`06:20:26.542Z` on 2026-10-29. It counted only exact timestamped
forecast basenames; `.aux.xml` sidecars were separated, and no GRIB files were
downloaded. Each listing response is bound by a SHA-256 in the inventory.

Every one of the 2,267 requested embedded issue dates had at least one exact
forecast key. The inventory contains 108,094 forecast objects totaling
345,551,203,703 bytes; there were a median of 48 keys per issue date (mean
47.68; range 17–51). The 17-key minimum occurred on the first requested
embedded issue date, 2020-04-16. Fifteen `.aux.xml` sidecars were excluded; no
other suffix or malformed target names occurred in the requested issue-date
range. This inventory does not cover the pre-2020 S3 period.

The embedded issue date differs from the S3 folder date for 23 forecast keys:
20 are filed one day later and three are filed two days later. Coverage must
therefore be grouped by the timestamp in the exact key, not by its containing
folder. The key timestamp matched the decoded WMO header for the 2026 sample;
this listing-only historical audit did not download files to verify every
historical header. This proves archived key presence only. The multi-page
snapshot is not atomic, and neither key time nor archive `LastModified` proves
first-public availability. It also does not certify station-cell values or
forecast skill for all historical objects.

Inventory artifact:
`data/derived/ndfd_edited_maxt_c1b_v1/archive_key_coverage_asof_20261029.json`
(SHA-256 `7ec735c741a17d6d923c797bb94fc3d7ee44a285245cdd08e8c48ca5d2de90db`).
Reproduce it with `python scripts/research/ndfd_archive_key_coverage_v1.py`.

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
`03:58:12.801Z`, `04:03:13.450Z`, and `04:08:14.046Z` found no new keys. The
`04:13:14.627Z` poll found and captured `YGUZ98_KWBN_202610290407`, issued at
`04:07Z`; its local GET receipt was `04:13:15.112Z`. The full parse and
integrity audit after that poll passed with 21 ledger entries, nine unique
ready objects, 28,173,862 verified bytes, zero missed keys, and no retryable,
terminal, or stop events. A privileged process check confirmed the collector
still running under its lock.

For the first captured event date (October 29), fixed-LST midnight is 05Z for
KATL/KBOS, 06Z for KAUS/KMSY, 07Z for KDEN/KPHX, and 08Z for KLAX/KSEA. The
03:46Z issue captured at 03:53:09.607Z was therefore locally observed before
the event date began at every target. The `04:07Z` issue was also received
before every fixed-LST midnight. These receipts establish locally observed
snapshots for subsequent decisions, not the source's original publication time.

These initial revisions were already present in the public archive before the
local collector began. Their local receipt times can establish local observation
for later decisions, but are not evidence of original source availability.

Across the nine retrieved issue files (issue times `00:16Z` through `04:07Z`),
the first 12-hour MaxT band was unchanged at 0.1°F display precision at all
eight stations: KATL 76.0°F, KAUS 80.0°F, KBOS 65.9°F, KDEN 63.9°F, KLAX
71.0°F, KMSY 79.1°F, KPHX 87.0°F, and KSEA 53.0°F. The seven older files were
retrieved together during startup. The two later issues were received
prospectively: `03:46Z` at `03:53:09.607Z` and `04:07Z` at `04:13:15.112Z`.
Their displayed band-1 values were unchanged at every target. This is a narrow
source-content observation over two locally timed revisions, not a forecast-
accuracy result or evidence of market edge.

The collector continued under the original session after this initial audit.
Its `04:38:18.557Z` poll listed nine product keys and found no new object. A
hash-only audit at `04:41Z` passed with 26 ledger entries, nine verified
objects totaling 28,173,862 bytes, zero missed keys, and no finalized UTC date.
At `04:53:21.203Z`, a later poll captured the new issue
`YGUZ98_KWBN_202610290446` (HTTP 200; local successful-GET receipt
`04:53:20.895Z`). The hash-only audit at `04:55Z` passed with 30 ledger
entries, ten verified objects totaling 31,304,451 bytes, zero missed keys, and
no finalized UTC date. A read-only process check at `04:55Z` confirmed
collector PID 5548 was still running. The `05:03:22Z` poll returned HTTP 200
with ten keys and no new object. A full parser/integrity reparse at `05:04Z`
passed with 32 ledger entries, ten verified objects totaling 31,304,451 bytes,
zero missed keys, and no finalized UTC date; the ledger tail hash was
`d81623216f627ad9adc020c2efc7674214c7fcba4d04f91e85fcd934aaead683`. A
read-only process check at `05:04:28Z` again confirmed PID 5548 live. This
revalidates the captured source objects, not forecast accuracy. The source-only session remains
scheduled through `2027-01-12T08:00:00Z`; this checkpoint adds no label,
market quote, forecast score, or market-price evidence.

## Causality and target alignment

The collector will use its own successful S3 GET response-receipt timestamp as
the earliest locally observed availability time. S3 `LastModified` is kept as
archive metadata only. Historical NCEI or S3 objects can help characterize
forecast content, but their archive timestamps do not establish a real-time
first-availability cutoff.

The collector's local-receipt rule remains in force. A later source-timing
review found that AWS defines S3 `LastModified` as creation/latest-modification
time and documents strong read-after-write consistency, making it a possible
clock for the current object version at the S3 path. Public-access history and
historical anonymous-read policy remain unverified. The current bucket has no
versioning status and exposes only null current versions in the sampled
`ListObjectVersions` responses, so replaced bytes cannot be recovered. This
clock is not adopted for causal scoring. AWS's July 15, 2020 public-dataset
announcement lists NDFD among datasets made available, but gives no exact first
anonymous-read time; see
`ARCHIVE_AVAILABILITY_BOUND_REVIEW.md`.

NDFD MaxT is a daytime maximum forecast element. Its forecast valid-time and
interval metadata must be mapped to the frozen event-local fixed-LST settlement
day before using a value. The GRIB raw bytes are retained so the interval can be
re-audited; the collection does not reinterpret a MaxT band as the observed
settlement label or as a hard lower bound. NOAA describes the product family as
forecasts from WFOs and NCEP, with WFO enhancement; the exact editing operation
and timing for an individual value are not exposed by this sample decode.

## Current market settlement-source evidence

On 2026-10-29, the official Kalshi event-metadata endpoint was queried for
each of the eight frozen-target daily-high event tickers. Every response's
`settlement_sources` list named The Weather Company and linked to
`https://weather.com/kalshi`. The event-specific metadata responses are linked
below; the endpoint schema is documented in the [Kalshi API reference](https://docs.kalshi.com/api-reference/events/get-event-metadata).

| Frozen target | Event ticker | Settlement-source metadata |
|---|---|---|
| KATL | `KXHIGHTATL-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHTATL-26OCT29/metadata) |
| KAUS | `KXHIGHAUS-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHAUS-26OCT29/metadata) |
| KBOS | `KXHIGHTBOS-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHTBOS-26OCT29/metadata) |
| KDEN | `KXHIGHDEN-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHDEN-26OCT29/metadata) |
| KLAX | `KXHIGHLAX-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHLAX-26OCT29/metadata) |
| KMSY | `KXHIGHTNOLA-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHTNOLA-26OCT29/metadata) |
| KPHX | `KXHIGHTPHX-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHTPHX-26OCT29/metadata) |
| KSEA | `KXHIGHTSEA-26OCT29` | [The Weather Company](https://external-api.kalshi.com/trade-api/v2/events/KXHIGHTSEA-26OCT29/metadata) |

The metadata establishes the settlement-source name for all eight October 29
events, including Boston, but does not return the full rule text. The earlier
page inspection captured the CLI aliases and explicit TWC wording for seven
cities; the TWC portal crosswalk below maps those aliases to matching airport
station IDs. Boston's October 29 rule location text remains unverified; do
not infer CLIBOS from a different Boston date.

The [TWC Kalshi portal](https://weather.com/kalshi) is labeled Official
Climate Reports and describes verified observations from official government
climate stations. The [TWC partnership announcement](https://www.weathercompany.com/news/kalshi-and-twco-partner/)
says its methodology may use one official station or multiple observation
sources. The crosswalk below binds the station identity for the seven
inspected CLI event rules; it does not bind the full measurement operator,
units, rounding, or revision path. Boston's event-specific location code,
each event's rule version, and the exact TWC outcome record remain open.

A direct reading of the official [KSEA October 29 event page](https://kalshi.com/markets/kxhightsea/seattle-maximum-temperature-daily/kxhightsea-26oct29)
adds event-level payout caveats: the daily high is described as the maximum at
CLISEA according to TWC; preliminary readings may differ from final values due
to rounding/conversion; and Kalshi may delay expiration after a material error
in the initial non-preliminary publication while it awaits a corrected value.
The page also says a portal `Final` status does not guarantee error-free data.
This binds terms only for that event. It does not define the TWC maximum's
measurement window, expose an immutable revision sequence, or establish the
station/rule text for Boston on October 29.

Kalshi's [July 22, 2026 general weather-market article](https://help.kalshi.com/en/articles/13823837-weather-markets)
still describes daily temperature settlement using NWS Daily Climate Reports.
That general article conflicts with the event-metadata source returned for
these current events; retain the per-event scope and do not carry the current
TWC metadata backward to historical CLI labels or forward to other dates.
The historical CLI audit and any TWC-based label series must remain separate
by event identity and rule version. The metadata requests contained no
market-pricing fields, and no quote, label, or model forecast was compared.
However, the later rule-text web search output included live price snippets
for October 29 daily-high pages, visible in the research session. I did not
copy those values into project artifacts or analyze/use them; see the exposure
note below.

### Evaluation exposure note

On 2026-10-29, web search results used to locate official event-rule text
displayed live Kalshi price snippets for October 29 daily-high events, and the
snippets were visible in the research session. I did not copy the values into
project artifacts, compare them, or use them in a calculation; no outcome
temperatures were accessed. Conservatively treat the entire October 29
eight-city date as market-exposed and exclude it from any later price-based
holdout or confirmation. This exposure does not change the source-feasibility
verdict or authorize any model score.

### TWC station crosswalk and label endpoint feasibility

The TWC portal's public primary-climate endpoint is linked from
[weather.com/kalshi](https://weather.com/kalshi):
[weather.com/kalshi/api/climate/primary](https://weather.com/kalshi/api/climate/primary).
A station-catalog read on 2026-10-29 returned these identities:

| Frozen target | TWC station ID | ICAO | TWC CLI ID | Time zone |
|---|---|---|---|---|
| KATL | katl | KATL | ATL | America/New_York |
| KAUS | kaus | KAUS | AUS | America/Chicago |
| KBOS | kbos | KBOS | BOS | America/New_York |
| KDEN | kden | KDEN | DEN | America/Denver |
| KLAX | klax | KLAX | LAX | America/Los_Angeles |
| KMSY | kmsy | KMSY | MSY | America/Chicago |
| KPHX | kphx | KPHX | PHX | America/Phoenix |
| KSEA | ksea | KSEA | SEA | America/Los_Angeles |

The seven October 29 event pages whose rule text was inspected name CLI aliases
that match this TWC catalog and map to the corresponding frozen airport IDs.
Boston's event metadata names TWC, but its October 29 rule location text was
not retrieved; the KBOS/BOS catalog row alone does not prove that the event
uses that location.

The portal returned date 2026-10-28 with no reports for the eight targets at
the retrieval time. A query for 2026-10-27 returned official report status for
all eight. The record schema exposes maxTemp, isOfficial, and issueTime; no
temperature values were extracted or used. These retrospective portal states
do not establish first availability. issueTime also does not replace a local
receipt clock. The inspected response did not expose immutable version IDs or
a revision sequence; a future outcome capture would need its own receipt and
revision log. The public portal/API read required no account, but account-free
access is not evidence of permission for automated or commercial use.

### Related TWC API windows do not bind event settlement

Checked 2026-10-29 against the official TWC API documentation.

The public [TWC Daily Forecast API documentation](https://developer.weather.com/docs/openapi/daily-forecast-3-0-0)
defines its daytime `temperatureMax` as 07:00–19:00 local (12 hours) and its
separate `calendarDayTemperatureMax` as midnight-to-midnight (24 hours). The
public [TWC Current & Historical API documentation](https://developer.weather.com/docs/current-historical)
defines its CoD-generated Historical Conditions Daily Summary as 07:00–07:00
local. These are distinct forecast/history products; neither page documents
the event-specific `weather.com/kalshi` climate-report endpoint or proves
which window, operator, or revision supplied a Kalshi payout. Do not use either
API product as a substitute settlement label. The event-specific TWC method,
location, and revision path remain open.

The Weather Company's general [Kalshi portal](https://weather.com/kalshi)
describes its weather data as airport METAR observations relayed through TWC
(observations, not forecasts). This is a page-level source description, not a
binding of any event's exact airport, climate date, daily-maximum operator,
quality controls, or revision sequence. TWC's official [Time-Series
Observations documentation](https://developer.weather.com/docs/openapi/time-series-observations-current-hours-past-24-0-0)
likewise describes a recent site-observation feed whose record count varies by
station and reporting cadence; it is not documented as an immutable event
outcome or revision archive. This reinforces the need to bind the exact
contract-named point and final record rather than infer equivalence from a
provider's general product descriptions.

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

## Audit assurance correction — 2026-10-29

The earlier `05:04Z` audit reran the GRIB parser but compared only native grid
identity with the capture-time ledger; it did not compare the complete parsed
station-value and band-metadata payload. The audit now requires canonical
equality of the full parsed payload, including WMO identity, station values,
valid-time fields, and grid-cell mappings. Four focused tests pass, including
fail-closed checks for changed temperature values and valid-time intervals.

At `05:21Z`, the strengthened full reparse passed for 11 objects totaling
34,442,902 bytes. The 36-entry ledger had zero missed keys, zero finalized UTC
dates, and tail SHA-256
`afe4cd4325bf0435c31fed72ffca4f97de2c36ca9c21f756e80c9d3f417ada7f`; all 11
reparsed payloads matched their capture-time ledger payloads exactly. PID 5548
was confirmed live at `05:21:21Z` after its `05:18:25Z` poll. This is source
integrity evidence only; no labels, quotes, forecast scores, or edge results
were used.

After the `05:48:28Z` poll, elevated process inspection confirmed PID 5548 was
still running. The poll returned HTTP 200, listed the same 11 product keys, and
found no new object. A subsequent full reparse passed with 11 verified objects
(`34,442,902` bytes), 42 ledger entries, zero missed keys, zero finalized UTC
dates, and tail SHA-256
`bf431d8ca95c4214260d3f8feeaf6d02da7ef0f8762cf0aa91c8747ef7b4d631`.
All parsed payloads still match the capture-time ledger. No labels, outcome
temperatures, or forecast scores were used.

At `2026-10-29T05:53:30.514Z`, the running collector locally received the new
issue `YGUZ98_KWBN_202610290546` (3,133,849 bytes; object SHA-256
`9c2acb1dd9b62cc4f22d57527b498e23029f50bf55de10955c9cb43451f5d3c1`). A
post-receipt full parser/hash audit passed for 12 objects / 37,576,751 bytes,
44 ledger entries, zero missed keys, and zero finalized UTC dates; ledger tail
SHA-256 is
`cb92d0b10da63a09e763fa0bc9352aa94abe56c77a8f47210c1a9d78542411f7`.
The source-content comparison found no parsed-value changes in this new issue
relative to the preceding 05:06Z issue. PID 5548 remained live. These are
capture-integrity and source-content observations only.

At `2026-10-29T06:08:33.402Z`, the next listing returned HTTP 200 with the
same 12 product keys and no new object. The full reparse audit passed for the
same 12 verified objects / 37,576,751 bytes, 47 ledger entries, zero missed
keys, and zero finalized UTC dates; ledger tail SHA-256 is
`1c440c56a7af4671f36abeb3488a0e42bf83f9f7f01a5cf2bf9c8778c27ec1b0`. A
manual attempt to resume the scheduled run was rejected by its lock as already
running under PID 5548. This checkpoint adds no new source values and no
forecast or market evaluation.

At `2026-10-29T06:13:35.595Z`, the collector received
`YGUZ98_KWBN_202610290606` at local GET receipt
`2026-10-29T06:13:34.938Z` (3,133,876 bytes; SHA-256
`2aac02e811107c5710255478448341fd8cc9e634ee8d54b8cc3de3512bb5b200`). The
06:18:36.757Z listing returned HTTP 200 with the same 13 keys. Full parser/hash
reparse passed for 13 objects / 40,710,627 bytes, 50 ledger entries, zero
missed keys, and zero finalized UTC dates; tail SHA-256
`2b833896d9a525e0102d1221ea796b97b29644752f6479cb65de9a1343c19df1`.

The updated alignment snapshot at the 06:13:34.938Z local receipt contains 312
station-band rows (39 per station), all 12 hours and unambiguously assigned to
October 29–31 fixed-LST dates. Across 12 adjacent issue transitions, 4 of 288
matched values changed, all in the earlier 04:46Z-to-05:06Z transition. The
new 06:06Z issue added no changes. Snapshot SHA-256:
`93e1213f46ee436c6cff47d728ab327461c2f645a6bfc2860b35f86b1e513739` at
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T061335Z.jsonl`.
This remains source-content and alignment evidence only; no labels, prices,
forecast scores, or market-edge analysis were performed.

At `2026-10-29T06:23:37.818Z`, a subsequent listing returned HTTP 200 with
the same 13 keys and no new object. The full reparse after that poll passed for
13 objects / 40,710,627 bytes, 51 ledger entries, zero missed keys, and zero
finalized UTC dates; ledger tail SHA-256 is
`05669d392799274be3972d4a4910935e18ffe15114b5874463991cf868a6b685`. The
06:13:34.938Z alignment snapshot remains current because no later object was
captured. This is continued source integrity evidence only.

At `2026-10-29T06:33:39.512Z` and `06:38:40.481Z`, the collector continued
polling the current UTC prefix successfully (HTTP 200), each time finding the
same 13 keys and no new object. PID 5548 was subsequently confirmed live by a
Win32 process query at 06:43Z. A restricted process-table probe had incorrectly
reported that PID absent; its `OpenProcess` access-denied response and Windows'
sharing violation on the still-open lock were consistent with the collector
remaining active. A resume attempt stopped before polling and changed neither
the lock nor the ledger. The full parser/hash audit at 06:43Z passed for 13
objects / 40,710,627 bytes, 54 ledger entries, zero missed keys, zero finalized
dates, with tail SHA-256
`d59b6ac5c56a7d441ce4ab0bea74e394eec9f36474c63b7ee15f89bd0ff876cc`.
The lock check remains conservative when Windows denies process-query access;
no replacement collector was started. This remains source-only integrity
evidence, without labels, market prices, scores, or edge analysis.

The `2026-10-29T06:43:41.728Z` scheduled poll also returned HTTP 200 with the
same 13 keys and no new object. PID 5548 remained live under the original
session. A full reparse at 06:46Z passed for 13 objects / 40,710,627 bytes, 55
ledger entries, zero missed keys, and zero finalized dates; tail SHA-256 is
`eed8edf944f9f13c43e0d1ddc9bf513a40b6a0333b6278a24e5d3a143de7b0a2`.
No input or evaluation scope changed.

### Host-sleep interruption — 2026-10-29

The collector ledger has no polls between `06:43:41.730Z` and `12:08:22.938Z`.
Windows System events show Modern Standby beginning at `06:48:31Z` (local
01:48:31, reason: lid). At `12:08:23.881Z`, the final listing before the next
poll returned with 11 additional keys (embedded issue times `06:47Z` through
`11:46Z`); Kernel-Power recorded entry into sleep at local 07:08:23 because the
standby battery budget was exceeded. Power-Troubleshooter records the broader
sleep interval from `12:08:14.897Z` to wake at `14:31:46.110Z`. PID 5548
survived the sleep. The 11 successful GET receipts occurred only after wake,
from
`14:31:50.423Z` through `14:31:59.028Z`; the first GET had three retries and
the remaining ten had none. No failed poll or object event was logged during
the machine's sleep.

The `14:36:59.540Z` poll returned HTTP 200 and found five new keys (issue times
`12:16Z` through `14:16Z`); they were received from `14:37:01.198Z` through
`14:37:05.098Z`. Full parser/hash reparse passed for 29 objects / 90,663,554
bytes and 73 ledger entries, with zero missed keys and zero finalized dates;
tail SHA-256 is
`6ffbebb99cb79b56456f365cc5ec77b485c457cfdcec97ec97196c2586b35ca6`. All
receipts retain their recorded times; no archive timestamp or issue time is
used to backdate availability. This sleep gap is a prospective capture gap,
not a model result or evidence of source unavailability.

### Prospective event-source metadata snapshot — 2026-10-29 17:25Z

To refine the settlement-source gate without opening quote or outcome feeds, I
queried only Kalshi's public event-metadata endpoint for the eight exact
October 30 high-temperature event tickers and the corresponding October 31
tickers. The endpoint returned HTTP 200 and named **The Weather Company** for
all eight October 30 events. All eight October 31 event-metadata requests
returned HTTP 404 at this capture time; this only records that those exact
metadata records were not available then and does not predict whether or when
the events will be listed.

The decoded response bodies are preserved locally under
`data/raw/kalshi_event_metadata_ndfd_v1/20261029T172527Z/` (16 files; 9,628
bytes; this raw-data path is excluded by `.gitignore`). The manifest
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261029T172527Z.json`
binds each requested ticker, HTTP status, response-body SHA-256, named source,
request-start time, and the batch-completion time. Manifest SHA-256:
`79d6baff1ca94720239ea65dbe189a29ce9c93ca3afeb2a49d1e42ecb443b2d5`.
Only event source metadata was requested; no quotes, payouts, or outcome
temperatures were requested or used.

This advances the exact-date source-name inventory for October 30, but it does
not return full rule text, a station/location code, the TWC outcome record,
methodology, version history, or exchange-side payout binding. The official
[Kalshi Help Center weather article dated 2026-07-22](https://help.kalshi.com/en/articles/13823837-weather-markets)
describes NWS Climate Reports as the daily high/low source and TWC as the
hourly source, while directing traders to each contract's specific rules.
Therefore the exact event rules remain controlling and must be captured for
each scored date. October 30 metadata alone does not satisfy the settlement or
no-score gate; October 31 remains unbound.

### NDFD capture refresh — 2026-10-29 17:28Z

The 17:28:49Z poll listed 35 product keys and received the 17:16Z issue at
`17:28:50.399Z`. The capture now contains 35 raw objects / 109,402,270 bytes
and 86 ledger entries. The previous full listing audit, at 17:00Z, passed on
34 objects with zero missed keys or finalized UTC dates; the latest poll found
one additional ready key, but a new full listing audit has not been run.

The companion alignment refresh reverified every local raw-object hash and
emitted 840 rows (105 per station, 280 per fixed-LST date for October 29–31).
It found no new adjacent-value changes in the latest issue: 10 of 728
comparable values changed across the capture, in the same two earlier
transitions. For KATL, the latest current-day interval is 12:30–19:00 LST;
the local receipt preceded its 12:30 interval start by about 70 seconds.
See `INTERVAL_ALIGNMENT_AUDIT.md` for the output hash and row-level semantics.
These observations do not clear the event-rule/outcome binding gate and are
not forecast or market scores.

### NDFD capture refresh — 2026-10-29 19:11Z

The poll at `19:11:07.693Z` followed the prior poll at `17:33:51.808Z` with no
intervening poll entries, a 97-minute 16-second gap. It listed 38 keys and
recovered three issues issued at 17:46Z, 18:16Z, and 18:46Z. Each first local
GET receipt is recorded at 19:11:08–19:11:10Z; no availability is backdated.
The full parser/hash audit passed for 38 objects / 118,778,460 bytes and 91
ledger entries, with zero missed as-of keys and zero finalized UTC dates.

The 19:11:10Z alignment snapshot reverified the 38 raw hashes and maps 912
station-band rows across October 29–31. Twenty-one of 776 comparable values
changed across five adjacent transitions; the latest issue transition changed
8 of 16 comparable cells. KATL's latest same-day MaxT interval is 14:00–19:00
LST, and its local GET receipt came about 11 minutes after interval start.
Details and the snapshot hash are in `INTERVAL_ALIGNMENT_AUDIT.md`. This does
not establish first-public-availability or forecast skill, and it clears none
of the settlement/source binding gates.

The receipt-versus-interval diagnostic on the October 29 fixed-LST date has
304 station-issue rows from 38 captured issues: 120 receipts before interval
start, 184 during the interval, and none at or after interval end. Remaining
interval time from receipt ranges from 4.81 to 20.47 hours (median 9.47). The
summary artifact and SHA-256 are recorded in `INTERVAL_ALIGNMENT_AUDIT.md`.
This single date is price-exposed; these counts inform feature timing only and
are not a sample of forecast skill.

### NDFD capture refresh — 2026-10-29 19:21Z

The 19:21:13.926Z local GET received issue 19:16Z. The immutable alignment
snapshot now covers 39 raw objects and 936 station-band rows (312 for each of
Oct 29–31); its 94-entry ledger prefix ends at the ready-object record. The
full audit, run after a later no-new-key poll, passes on 39 objects / 121,901,577
bytes and 95 ledger entries, with zero missed as-of keys and zero finalized
UTC dates. Across 38 adjacent issue transitions, 21 of 792 comparable values
changed across five transitions; the 19:16Z issue added no further changes.
The latest KATL same-day interval is 14:30–19:00 LST (4.5 hours), and its
receipt preceded interval start by about nine minutes.

For the price-exposed Oct 29 event-date slice, 128/312 receipts preceded
interval start, 184 arrived during the interval, and none arrived at or after
interval end. Remaining interval time ranges from 4.646132 to 20.465651 hours
(median 9.467835). Snapshot identity, ledger hashes, and timing artifact are
recorded in `INTERVAL_ALIGNMENT_AUDIT.md`. This is source feasibility and
receipt-timing evidence only; no settlement binding, forecast score, or market
edge is established.

### TWC public-source boundary — 2026-10-29

The public Kalshi–TWC partnership announcement says TWC will provide
enterprise feeds as the trusted source for verifying weather-market outcomes,
but it does not name the product, station/location mapping, issue or receipt
time, revision cutoff, or retained version for any individual daily contract.
The weather.com/kalshi page exposes an `Official Climate Reports` interface
with a `Daily Climate` tab; its surfaced hourly section identifies its source
as airport METAR observations relayed via TWC and distinguishes preliminary,
revised, and final hourly values. That page description does not prove that an
hourly METAR value or the daily climate tab's displayed value is the exact
contract-bound settlement record for a particular event; the page says it
auto-refreshes every 15 minutes but does not document an immutable revision
history in that general description.

TWC's developer documentation describes separate products with materially
different semantics. Site-based time-series observations are physical-station
reports (including METAR), cover at most the prior 24 hours, vary in record
count by station operation, and are continuously replaced first-in/first-out;
the docs say retained site-based history is provided upon request. The
Historical Conditions Daily Summary is instead generated by TWC's Currents on
Demand system, uses a 07:00–07:00 local day, and current-day data appears
shortly after 15:00 local. The documented daily-summary API returns 30 days of
daily highs/lows. History on Demand Direct is also a distinct historical
product: its documentation identifies gridded Currents on Demand and
Agriculture and Energy datasets, but does not say that those datasets or the
daily-summary product are the feed/version used to settle a particular
Kalshi event. These API products therefore cannot be assumed to reproduce the
contract's official value or revision policy.

The Kalshi Help article dated 2026-07-22 describes daily temperature
settlement using the final NWS Daily Climate Report, while Kalshi's later
August 27 partnership announcement describes TWC as the trusted verification
source. This timing and wording difference is another reason the exact event
rules and exchange adjudication must control; general announcements and help
text cannot bind a specific date, station, or version. The public materials
reviewed here do not clear the existing event-source gate. No TWC developer
API call or subscription was used in this source review.

### TWC access and licensing gate — 2026-10-29

The current TWC Terms of Use grant a personal, non-commercial license for the
consumer services and prohibit monitoring or copying content through bots,
spiders, scrapers, crawlers, or other automated means for unauthorized or
commercial purposes without TWC's express written permission. They refer to
developer.weather.com and other B2B weather-data products as governed by
separate agreements. TWC's API documentation says requests require an API key
and that endpoint access depends on product authorization; its usage guidance
says paid-plan monthly limits and overages are contract-based.

No TWC/Weather API-key environment variable is present in this task's current
environment, and the project evidence contains no TWC API license or
commercial-use permission. Because the research objective is weather-market
trading, the public portal cannot be treated as an unrestricted data feed. Do
not automate or continue collecting TWC portal outcomes unless an authorized
TWC API/data license or express written permission covers automated research
and trading use. No TWC collector was launched. NDFD source capture and public
Kalshi event-metadata checks remain within their separate scopes; the exact
TWC settlement label/version gate stays closed.

Primary access references:

- [TWC Terms of Use](https://wx-next-privacy.vercel.weather.com/privacy/terms-of-use)
- [TWC API authentication and product authorization](https://developer.weather.com/docs/authentication)
- [TWC API rate-limit and caching guidance](https://developer.weather.com/docs/best-practices)

Exposure note: the public page's search excerpt displayed historical hourly
values for October 26. They were not copied into project artifacts or used in
a forecast or score; treat that portal date as exposed for any future holdout
or confirmation analysis. No event-specific daily-high outcome, Kalshi quote,
or score was accessed in this source review.

Primary sources:

- [Kalshi–TWC partnership announcement (2026-08-27)](https://news.kalshi.com/p/kalshi-weather-company-partnership)
- [The Weather Company Kalshi Weather Data portal](https://weather.com/kalshi)
- [The Weather Company Current & Historical product documentation](https://developer.weather.com/docs/current-historical)
- [TWC Time-Series Observations documentation](https://developer.weather.com/docs/openapi/time-series-observations-current-hours-past-24-0-0)
- [TWC Historical Conditions Daily Summary documentation](https://developer.weather.com/docs/openapi/historical-conditions-daily-summary-3-0)
- [TWC History on Demand Direct documentation](https://developer.weather.com/docs/openapi/history-on-demand-direct-3-0)
- [Kalshi Weather Markets Help article](https://help.kalshi.com/en/articles/13823837-weather-markets)

### Prospective event-source metadata recheck — 2026-10-29 19:37Z

I repeated the public Kalshi event-metadata requests for the eight exact
October 30 and eight October 31 daily-high tickers. All eight October 30
responses returned HTTP 200 and named The Weather Company with the
`https://weather.com/kalshi` source URL. All eight October 31 responses
returned HTTP 404 at this capture time. The 404s mean only that these exact
metadata records were unavailable at 19:37Z; recheck after listing and do not
infer an eventual source from adjacent dates.

The 16 sequential response bodies (including the 404 bodies) are preserved
under the ignored raw-data path
`data/raw/kalshi_event_metadata_ndfd_v1/20261029T193726Z/` (9,628 bytes).
Manifest
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261029T193726Z.json`
binds request/response timestamps, tickers, status, body size, SHA-256, and
parsed settlement-source metadata; manifest SHA-256 is
`765a6f1e572e40f3c796dde4ca5ab5ea9e94767efdffea01a0c76f21ef438904`. Only
event metadata was requested; no rules text, quotes, payouts, outcome values,
or forecasts were fetched. These responses establish a time-stamped source
name for the Oct 30 events only; they do not clear full rule, point, outcome
version, or exchange-adjudication gates.

### October 31 metadata recheck — 2026-10-29 20:03Z

I rechecked the eight exact October 31 tickers through Kalshi's official
[`Get Event Metadata` endpoint](https://docs.kalshi.com/api-reference/events/get-event-metadata),
which is documented as returning only event metadata. The sequential requests
ran from `2026-10-29T20:03:42.138Z` through
`2026-10-29T20:03:45.198Z`; all eight returned HTTP 404. Each 52-byte error
body has SHA-256
`dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1`.
Manifest
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261029T200342Z.json`
records the tickers, station mapping, request/response times, status, body
hashes, and that prices, payouts, and outcome values were not requested; its
SHA-256 is
`359f035af0f16db680b42c32662d55ae51836003cc4dc46f47bf448c599b9c2b`. Raw
responses are under `data/raw/kalshi_event_metadata_ndfd_v1/20261029T200342Z/`
(416 bytes total).

These 404s establish only that those metadata records were unavailable at
20:03Z. They do not predict when the events may be listed or establish their
eventual settlement source. No full rule text, quotes, payouts, outcome values,
or forecasts were requested; the Oct 31 source remains unbound.

### October 31 metadata recheck — 2026-10-29 20:19Z

I repeated the same metadata-only request for the eight exact Oct 31 tickers
through Kalshi's official
[`Get Event Metadata` endpoint](https://docs.kalshi.com/api-reference/events/get-event-metadata).
The sequential requests ran from `2026-10-29T20:19:43.043Z` through
`2026-10-29T20:19:47.102Z`; all eight returned HTTP 404. Each 52-byte response
body has SHA-256
`dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1`; all eight
body hashes and sizes match the manifest. The total response-body size is 416
bytes. Manifest
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261029T201943Z.json`
has SHA-256
`08e917371f53d4ccd7945b5a73a9b40a7284c0b5aa29bae3ef800a46c3f4ff4a`; raw
responses are under `data/raw/kalshi_event_metadata_ndfd_v1/20261029T201943Z/`.
Prices, payouts, outcome values, full rules, and forecasts were not requested.
These 404s are point-in-time only and leave the Oct 31 source unbound.

### GRIB production-cycle time versus local receipt — 2026-10-30 02:54Z

I re-ran the full parser and hash audit against the current prospective ledger.
It passed for all 48 objects (149,925,397 bytes; 142 ledger entries; tail hash
`5991dafe4ee42fcc449e60107eaa4385dc1187d59e6582a2fad4c2c0746660f7`). The five
missed Oct 29 keys remain explicit gaps.

For each ready object, I compared its WMO issue time, first-band GRIB forecast
reference time, and local successful-GET receipt. The reference time was 13,
14, 23, or 24 minutes after the WMO issue time. Fourteen of 48 objects were
received locally before their encoded reference time, by 1.16–16.75 minutes;
the remaining 34 were received at or after it. NWS's [NDFD GRIB2 encoding
guide](https://graphical.weather.gov/docs/grib_design.html) defines the GRIB
reference time as the current NDFD production-cycle time. It is therefore a
cycle label, not evidence of when this collector first received the object.

The as-of rule remains the collector's successful GET response-receipt time.
These are first local observations, not a claim about the source's earliest
public availability; late receipts can reflect the five-minute polling cadence
or startup gaps. This source-clock analysis used only the receipt ledger and
parsed GRIB metadata; it did not load labels, market prices, or model scores.
The hash-bound comparison is in
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T025422Z.json`
(SHA-256
`2848a70aad78a305d171ee8bb97d90c0d8385678747e0c63b009098ff2cbde8a`).

### GRIB cycle-clock refresh — 2026-10-30 02:57Z

The next source issue, `YGUZ98_KWBN_202610300246`, was locally received at
`2026-10-30T02:55:53.435Z` and carries a `03:00Z` GRIB reference time. The
updated 49-object comparison finds 15 receipts before the encoded reference
time; the early-receipt range remains 1.16–16.75 minutes. The latest clock
artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T025724Z.json`
(SHA-256
`a88c5950ca3cb1eb3b92f0fe1605374d097b323885403764b1a03ce2b563aca5`). The
full parser reparse passed for all 49 objects (153,031,374 bytes; 144 ledger
entries; tail hash
`64845766a3cae78f65eb1049fef431d1f48fab0e6170b5c59260b92cb01a2830`). The
local successful-GET receipt remains the conservative as-of cutoff; the
reference-time comparison does not show original public availability or
forecast accuracy.

### Prospective capture refresh — 2026-10-30 03:27Z

Poll sequence 150 completed at `2026-10-30T03:25:58.558Z` (HTTP 200, no new
objects; seven product keys listed). Its ledger tail is
`8a42759327a182afa96736679f8de39649c8af5c2fd270d736b49897063e6d7a` across
151 entries. Full parser reparse passed for 50 objects / 156,137,571 bytes;
the five missed Oct 29 keys remain explicit gaps. The latest new issue is
`YGUZ98_KWBN_202610300306`, locally received at `03:15:56.591Z`, parsed at
`03:15:56.864Z`, and hashed
`e70e0e657c86a9c2e796393b2b5a1edaa761542b7353a6a84476a4d8a07ef390`.

The latest fixed-LST alignment covers 1,200 station-band rows across Oct
29–Nov 1 (344/400/400/56), all unambiguous and with no cross-date or LST
midnight endpoints. Twenty-two of 1,000 comparable values changed across six
of 49 transitions. For Oct 30, all 400 rows were received before interval
start; none arrived during or after it. Sixteen of 50 local receipts precede
the GRIB reference time by 1.16–16.75 minutes, reinforcing the use of local
receipt as the conservative as-of cutoff. These are source-content and timing
observations only, not forecast skill, label validity, or market edge. No
prices, outcomes, or scores were read.

### Prospective event metadata recheck — 2026-10-30 03:49Z

I rechecked the eight exact Oct 31 event tickers through Kalshi's documented
event-metadata-only endpoint. All eight returned HTTP 404 between
`2026-10-30T03:49:12.989Z` and `03:49:15.992Z`; each body was 52 bytes with
SHA-256 `dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1`.
The hash-bound manifest is
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T034912Z.json`
(SHA-256
`f314bec48c3509973953dadd71fccaf02363f36737d83239c3d375f06db73d36`). Raw
response bodies are retained locally under
`data/raw/kalshi_event_metadata_ndfd_v1/20261030T034912Z/26OCT31/`.
The reusable collector is
`scripts/research/capture_ndfd_event_metadata_v1.py`. The documented endpoint
returns event metadata including settlement sources; this check requested no
quotes, payouts, or outcome values. A 404 is only point-in-time unavailability;
it does not imply whether or when these events will later be listed. It also
does not capture full rule text or establish settlement-version binding.

### Prospective capture refresh — 2026-10-30 03:54Z

Poll 155 completed at `2026-10-30T03:51:02.581Z`, listed eight product keys,
and captured `YGUZ98_KWBN_202610300346`. Its successful GET receipt was
`03:51:03.054Z`; the 3,108,153-byte object hashes to
`a2beee0eb57dcd84aefc934d97d3600191ea9572d7046ed288760bab85a458ad`. The
full parser audit passed for 51 objects / 159,245,724 bytes over 157 ledger
entries, with five Oct 29 missed keys still explicit. The ledger tail is
`ad0a858d442528b0fc3a2be7383be794aac502bf326399d4edf112728676bbe7`.

The new alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T035309Z.jsonl`
has SHA-256
`b382aa89ef4968939f9535ea1e64c89094ffc49c772519a249ca28cc9fd2770b`. It maps
1,224 rows across Oct 29–Nov 1 (344/408/408/64), with no ambiguous, cross-date,
or LST-midnight rows. Across 50 transitions, 22 of 1,024 comparable station-
band values changed in six transitions. On Oct 30, all 408 rows were received
before interval start; none arrived during or after it, with receipt-to-end
ages of 20.149–44.466 hours (median 33.383). Seventeen of 51 local receipts
preceded their GRIB reference time by 1.16–16.75 minutes. This reinforces use
of local receipt as the as-of cutoff; it does not identify earliest public
availability or establish forecast value.

The associated full audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T035406Z.json`
(SHA-256
`6901773e3ee68f3f4df5ffc0def36a5aad9ee1780dbbaba3c4938bfa54128d62`), cycle-
clock audit
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T035406Z.json`
(SHA-256
`4672d9eb707b1891a32a4ea83cf45fe523345446e93f36c855175e36f37ecf06`), and
receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T035406Z.json`
(SHA-256
`2882e7ad911df11964c9bb90cc5ba10d3b7f8980726796006740813b5f22603d`). No
labels, prices, payouts, or scores were read.

### Prospective capture and event metadata recheck — 2026-10-30 04:42Z

Poll 167 completed at `2026-10-30T04:41:13.630Z` (HTTP 200, nine product
keys, no new objects). A hash-only audit verified all 52 existing objects /
162,354,454 bytes against the 168-entry ledger; its tail is
`782cac81262c7e19f31f56bd6074120ef7b98c4ea553a303f6b121cea584a6fa`. The
audit artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T044250Z.json`
(SHA-256
`e766dc78b7ead4fe369f770abac11cc6bc6d74122901fb39e7cbe41708f060c1`), with
companion cycle-clock and receipt-timing artifacts. This is a hash-only check;
the last full parser audit remains the 52-object audit completed at 04:18Z.
Five Oct 29 Modern Standby gaps remain.

The metadata-only collector was first attempted at
`2026-10-30T04:39:37.000Z`; local DNS resolution failed for all eight exact
Oct 31 tickers, so this attempt produced no Kalshi response and is not
availability evidence. Its manifest is
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T043937Z.json`
(SHA-256
`abf282381a0aeeec21976a445f493083fa76415e64fb93f21e455d5b3f8ea586`). A
retry using the same metadata-only endpoint ran from
`2026-10-30T04:39:55.838Z` to `04:39:59.124Z`; all eight returned HTTP 404.
Each response was 52 bytes with SHA-256
`dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1`, and all
eight retained bodies match that hash under
`data/raw/kalshi_event_metadata_ndfd_v1/20261030T043955Z/26OCT31/`. The
successful manifest is
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T043955Z.json`
(SHA-256
`fb0cd8e659d6b00d769bc58b88bede68d4aa03e85e718f11ca21f161ddb21138`). No
prices, payouts, or outcome values were requested. These 404s describe only
point-in-time metadata availability; they do not establish later listing,
full rule text, or event source/version binding. An initial restricted process
query was inconclusive because process-table access failed; a later privileged
check at `2026-10-30T04:51:58Z` confirmed PID 5548 was still running. The lock
was left untouched and no restart occurred.

### Prospective capture refresh — 2026-10-30 04:53Z

Poll 169 completed at `2026-10-30T04:51:15.385Z` (HTTP 200, ten product
keys). It captured `YGUZ98_KWBN_202610300446`; its local successful-GET receipt
was `2026-10-30T04:51:15.844Z`, parser completion was `04:51:16.416Z`, and the
3,111,111-byte object hashes to
`69e52133225bf161ce257a4363912b40a930528b6b863209fdc4891472e420d8`.
The full parser/capture-timing audit passed for 53 objects / 165,465,565 bytes
on a 171-entry ledger (tail
`4d5496107bc2c4c25d538fbffe8587577d8e32e25adfe8ba7406d628e3252fa0`); all 53
objects were reparsed and reverified, with the five Oct 29 Modern Standby gaps
still explicit. The audit artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T045300Z.json`
(SHA-256
`1dd3f0a66db3f1efc5df7019d314315a0b1ccdf9782cc462423b9e33346f14e5`); its
cycle-clock audit is
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T045300Z.json`
(SHA-256
`3158f29f1dc5a8586b41cf8d1c0312659e99c2a260c51d9d7e7efd857cecd810`), and
its receipt-timing artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T045300Z.json`
(SHA-256
`ee843a64b988a272174a769ffcfa692df79aeb623345c07ea9bcf75d977babcf`).

The 53-object alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T045300Z.jsonl`
(SHA-256
`b368a8704dbd000c0b6d2ac7a55b0d921c132ac79b43bdf9d0c7c69870cb4a0a`) maps
1,272 rows across Oct 29–Nov 1 (344/424/424/80); every row is unambiguous, with
no cross-date or LST-midnight endpoints. Across 52 adjacent issue transitions,
22 of 1,072 comparable station-band values changed in six transitions; one
transition had no comparable intervals. For Oct 30, all 424 aligned rows had
receipts before interval start, none during or after; receipt-to-end age was
19.146–44.466 hours (median 33.382). Nineteen of 53 GET receipts preceded the
GRIB reference time by 1.16–18.87 minutes. These are source-content and
receipt-timing results only, not forecast skill, original public availability,
settlement evidence, or market edge. No labels, prices, payouts, or scores
were read. PID 5548 remained live on the privileged process check; the running
collector was not restarted.

### Prospective capture and event metadata recheck — 2026-10-30 04:58Z

Poll 171 completed at `2026-10-30T04:56:17.482Z` (HTTP 200, ten product
keys, no new object). A hash-only audit confirmed the same 53 objects /
165,465,565 bytes against the now 172-entry ledger; tail hash
`927b875ae0fbbdc0cf743c973b11c6e1dcb9ba0cde458b1b973ed0f1ffdc6dc7`. Its
artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T045740Z.json`
(SHA-256
`9ad462ecaac35719eefd10d00169bdb450fb2afc1de1d983edfb511208c3b7b5`). The
full parser audit at 04:53Z remains valid for the unchanged 53-object set.

A metadata-only retry of the eight exact Oct 31 tickers ran from
`2026-10-30T04:57:40.361Z` to `04:57:43.550Z`; all returned HTTP 404. The
52-byte response bodies share SHA-256
`dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1` and were
verified against all eight retained raw bodies. The manifest is
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T045740Z.json`
(SHA-256
`5a8094e062a36215062e9dc2ef0ff825db93be91beb71c2349f47871ec8535f2`). Prices,
payouts, and outcome values were not requested. This remains point-in-time
metadata unavailability, not evidence about eventual listing or exact rule
binding. PID 5548 was still responding at `04:57:28Z`; no restart or lock
change occurred.

### Prospective capture integrity check — 2026-10-30 05:08Z

Poll 173 completed at `2026-10-30T05:06:19.288Z` (HTTP 200, ten product
keys, no new object). A hash-only integrity audit completed at
`2026-10-30T05:08:46.858747Z` and passed for all 53 captured objects / 165,465,565
bytes against the 174-entry ledger, with tail
`e4eeb3768dcc5eef96143ccfc72f3a06decfdf5e98d828e23364aa695dd568bd`. The
artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T050846Z.json`
(SHA-256
`6fb4bf9097476467c6d0e68eaea37337c301388d953716c5722e18a926f3fbd3`). The
audit found one finalized UTC date and five explicit missed-as-of keys from
Oct 29. Project process check confirmed PID 5548 live at 05:07Z; the collector
was not restarted and its lock was not changed. This is source-integrity
evidence only; no labels, prices, payouts, outcomes, or model scores were
accessed.

### Prospective capture refresh after four-hour ledger gap — 2026-10-30 14:22Z

Poll 177 at `2026-10-30T09:49:59.976Z` returned HTTP 200, listed 20 product
keys, and discovered nine objects. Six local GET receipts were recorded from
`09:50:00.534Z` to `09:50:05.898Z`; the last three were recorded from
`14:15:59.501Z` to `14:16:01.588Z` after a 4h25m ledger activity gap. Their
local receipt times remain as recorded; there is no poll or failure entry for
the gap. The collector was not restarted or unlocked.

The subsequent poll at `2026-10-30T14:21:02.796Z` (ledger sequence 187) returned
HTTP 200 with 29 product keys and discovered nine additional objects. Their
local GET receipts ran from `14:21:03.380Z` through `14:21:09.897Z`. The full
parser/capture audit then passed for 72 objects / 224,607,643 bytes on the
197-entry ledger (tail
`7217667004b084bb5213442b2558d6c4a00473baeaa22753804be2d5a9945c65`), with all
72 objects reparsed. Capture audit
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T142135Z.json`
has SHA-256
`c221904aca925eeb81a5a06e24c7608a75d14a72abd4b73bb43804adecf6555a`; one UTC
date is finalized and five Oct 29 missed-as-of keys remain explicit.

Alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T142135Z.jsonl`
has SHA-256
`2d5ae286b6a2cc105a5a8edc585fa841fcd1eda06a112c3be35bb1e1a4391e76` and maps
1,728 rows unambiguously across Oct 29–Nov 1 (344/576/576/232); none cross
event dates or end at LST midnight. Across 71 adjacent transitions, 41 of
1,488 comparable station-band values changed in nine transitions; one
transition had no comparable values. The latest change was at the 07:17Z issue;
subsequent captured objects added no comparable value changes. Cycle-clock audit
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T142135Z.json`
has SHA-256
`e9422cd767b089c84ceda67d9ec4b07753001a5cdce652775a81ce8690478626`; 21 of 72
local receipts preceded GRIB reference time and 51 were at or after it. For Oct
30, the 576 aligned rows show 488 receipts before interval start, 88 during,
and none at or after interval end. Receipt-to-end age was 9.647–44.466 hours
(median 28.814). Receipt timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T142135Z.json`
has SHA-256
`dcb960ae8c9ff4e591b232eae865cd9f7595aec3f86d9054339818c99b08a5e3`.

A metadata-only recheck of the eight exact Oct 31 event tickers ran from
`14:18:41.973Z` to `14:18:44.028Z`. Local DNS resolution failed for all eight;
no HTTP status or response body was received. Manifest
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T141841Z.json`
has SHA-256
`ded588a72a23bd0c767f263f5fb64d8333b3cd9d98723c576f92d0a5ba3b4651`; prices,
payouts, and outcome values were not requested. This is not evidence that the
exchange returned 404 or that events are unlisted. These audits are source
identity, integrity, and timing results only; they do not establish first-public
availability or forecast skill. No labels, prices, payouts, outcomes, or model
scores were accessed.

#### Same-object integrity refresh — 2026-10-30 14:28Z

The ledger poll at `2026-10-30T14:26:11.173Z` (sequence 197) returned HTTP
200 with 29 product keys and no new object. A hash-only audit at `14:27:52Z`
verified the unchanged 72-object set: 224,607,643 bytes on the 198-entry ledger,
tail `8b9128ace23b72b45816c9d48d73615fe92d882665af37e9a150d0ee1c1bae1e`.
Capture audit
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T142752Z.json`
(SHA-256 `343764d8a35c4b5a274776a74bd86ad33adfd9890f9ab8ee027675d22060ed5b`)
records five explicit Oct 29 missed-as-of keys. Cycle-clock audit
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T142752Z.json`
has SHA-256 `a9e623dc6752a04b1a667944562876704be56d12a0900cdafd06e19691f4ebd9`;
receipt-timing audit
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T142752Z.json`
has SHA-256 `85474a5c398bd0bf575d8e6ecf100d0fdb6b9c0ff440e0976f85b0df18112bcb`.
The 14:21 alignment remains bound to the unchanged raw-object set. This is
integrity/timing evidence only; no labels or market data were accessed.

#### Browser metadata follow-up — 2026-10-30 14:31Z

The scripted metadata retry at `14:27:03.674Z`–`14:27:05.474Z` again failed
local DNS resolution for all eight exact Oct 31 tickers; manifest
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261030T142703Z.json`
has SHA-256 `2d78976850a8cdf2a501ff06c805bde3d9ffe9dc1be7585b08a02c6079bff4bc`.
A separate browser route then rendered the JSON response from the official
metadata endpoint for all eight tickers. Each showed competition `High
Temperature` and settlement source `The Weather Company` at
`https://weather.com/kalshi`. The official API documentation says this endpoint
returns only event metadata and defines `settlement_sources` as a response
field ([Get Event Metadata](https://docs.kalshi.com/api-reference/events/get-event-metadata)).

The browser observation summary is
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_browser_observation_asof_20261030T1431Z.json`
(SHA-256 `a5e5cc49ab871eae92b5561efef87e7db9bae975c0294f3dd49a8c85210a37a1`). The browser did not expose per-request HTTP status
or exact request times, and no raw response bodies or body hashes were saved;
the time window in the artifact is an enclosing observation window. This
confirms current metadata discovery only. It does not bind each exact event rule,
final TWC record/revision, or exchange adjudication. No prices, payouts, or
outcome endpoints were opened or requested.

#### Same-object integrity refresh — 2026-10-30 14:33Z

The ledger poll at `2026-10-30T14:26:11.173Z` (sequence 197) returned HTTP
200 with 29 product keys and no new object. The next poll at
`2026-10-30T14:31:11.936Z` (sequence 198) also returned HTTP 200 with 29 keys
and no new object. Hash-only audit at `14:33:08Z` verified the unchanged
72-object set: 224,607,643 bytes on the 199-entry ledger, tail
`6fd87a4013908a8ff8573a562d21564b3759993a3ca94f9ff2ac0c7ec9d811e3`. Capture
audit `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T143308Z.json`
(SHA-256 `303bc49bbec66d81e1459dfbd4f3aef6feaa7884bc6e323f34a6adb4ae2d956b`)
records five explicit Oct 29 missed-as-of keys. Cycle-clock audit
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T143308Z.json`
has SHA-256 `fc956bf6c25bc7796d04d5acce8ca2269c8f61488477f784bc0acc63cf58925a`;
receipt-timing audit
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T143308Z.json`
has SHA-256 `92187a35a8218e82350360ebe92c8499a632361c134215486cfcbffe64885925`.
The full parser audit remains valid for the unchanged object set, and the
14:21 alignment remains bound to those 72 objects. These are integrity and
timing results only; no score or market data was read.

### Prospective capture refresh — 2026-10-30 05:14Z

Poll 174 completed at `2026-10-30T05:11:20.144Z` (HTTP 200, eleven product
keys) and listed `YGUZ98_KWBN_202610300506`. The object was received locally at
`05:11:20.578Z`, parsed by `05:11:20.975Z`, and is 3,105,648 bytes with
SHA-256
`d272820903fbe7ad3e797955ab8e1c01f73f8f8b91a7790d2cbedae56526837a`.
The full parser/capture audit passed for 54 objects / 168,571,213 bytes on
the 176-entry ledger (tail
`6767fa6c2ba7fb13bdbfee85e15d5d124d994c19351f72811203ed29751cd448`), with
all 54 objects reparsed. Capture audit
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T051200Z.json`
has SHA-256
`852b1ca7fba073b636a6545f0495323e1d5feb81e8f43cf1b1654d752ee5dd3b`.

Alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T051200Z.jsonl`
has SHA-256
`c8bbe72c3b3ef787550f3b7d4daf9598e6250ef3f77419b966190ff778a1b08a` and maps
1,296 rows unambiguously across Oct 29–Nov 1 (344/432/432/88); no interval
crosses an event-date boundary or ends at LST midnight. Across 53 adjacent
issue transitions, 22 of 1,096 station-band values changed in six transitions; the
newest issue added no further value changes. Band-1 duration remains 2.5–12
hours and bands 2–3 are 12 hours in this sample. The updated GRIB cycle audit
is
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T051200Z.json`
(SHA-256
`c6ba348370328f9aec54b2b3a680b0e47e7a945f09252ecefad33c694ec5b46c`). The
new WMO issue time was `05:06Z`, its GRIB reference time `05:30Z`, and its
successful local GET receipt `05:11:20.578Z`, 18.657 minutes before the GRIB
reference time. Across all 54 receipts, 20 preceded and 34 were at or after
GRIB reference time; local GET receipt remains the causal as-of cutoff. For
Oct 30, all 432 mapped rows had receipts before interval start, none during or
after; receipt-to-interval-end was 18.811–44.466 hours (median 33.382). The
receipt-timing artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T051200Z.json`
(SHA-256
`2d9701f87fb71f96fcb2b71e7d809c5fc44ece35232a104f8f1f49f19580ce34`). These
are source identity, content, and timing results only; they establish neither
first-public availability nor forecast skill. No labels, prices, payouts,
outcomes, or model scores were accessed.

### Same-object integrity refresh - 2026-10-30 14:39Z

The next poll completed at `2026-10-30T14:36:12.646Z` (HTTP 200, 29 product
keys, no new object; ledger sequence 199). A hash-only timing audit at
`14:39:07Z` verified 72 objects / 224,607,643 bytes on the 200-entry ledger,
tail `fcda61fb0553438879dd9a21876e5dc10c770a12c3f9b87a0624e60c49ec60`.
Five Oct 29 missed-as-of keys remain explicit. The full parser audit remains
applicable because the raw-object set did not change. The audit also verified
that alignment
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T142135Z.jsonl`
(SHA-256 `2d5ae286b6a2cc105a5a8edc585fa841fcd1eda06a112c3be35bb1e1a4391e76`)
contains the same object identities. Its Oct 30 timing summary remains 576
rows: 488 receipts before interval start, 88 during, and none at or after the
end; median receipt-to-end is 28.814 hours. Artifacts:

- `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T143907Z.json`
  (SHA-256 `ac81e06f4f4a36b46683eaa1307ebda9122c851f9487c835c2d9dd37157d4f8b`)
- `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T143907Z.json`
  (SHA-256 `47b7510d7f159b6f80016cf607579bf734a2afe757797e1902aa35fd6d657a53`)
- `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T143907Z.json`
  (SHA-256 `204a250e887bde7b7aea55bf8b9874d0bc1e922e4ac4144ca8d0f0a4e8203f22`)

Researcher 3's board reply (#568) reports no documented public rules-only API
route: the metadata endpoint does not expose exact rules, while the event
endpoint includes both rules and market quote/result fields. Exact rule capture
therefore remains unresolved and the score gate remains closed. No quote,
settlement, outcome, label, or model-score data were read in this checkpoint.

### Prospective series terms and Oct 31 event binding — 2026-10-30 14:50Z

Following the official [Get Series API](https://docs.kalshi.com/api-reference/market/get-series)
documentation lead in board message #580, I captured series metadata for the
eight frozen Oct 31 target cities with
GET /trade-api/v2/series/{series_ticker}?include_volume=false. All eight
requests returned HTTP 200. Each response named The Weather Company at
https://weather.com/kalshi, linked the same
[GLOBALTEMPERATURE contract terms](https://assets.kalshi.com/contract_terms/GLOBALTEMPERATURE.pdf),
and contained no quote or result fields. The responses' last_updated_ts
values were on Oct 22; they do not establish an immutable event-level rule
version.

I then used the documented
[Get Events API](https://docs.kalshi.com/api-reference/events/get-events) with
the eight exact Oct 31 tickers, with_nested_markets=false, and
with_milestones=false. The HTTP 200 response returned all eight event-to-
series mappings, city/date titles, strike_date, last_updated_ts, and TWC
settlement_sources. The saved response-field audit found no nested markets,
quotes, results, settlement values, or rule fields. Each event mapped to its
same-city series. Across all eight, strike_date exactly matches the next
event-date midnight converted with the project's fixed standard-time offsets
in configs/intraday_settlement_window_rules_v1.json. This is a metadata
consistency check only: the API documentation and response do not define
strike_date as the contract's measurement period, so it does not prove the
event's climate-day semantics.

The manifests preserve request URLs, timestamps, selected fields, response
sizes, and body hashes. The full HTTP response bodies were not separately
retained.

The linked terms PDF was fetched from Kalshi's official asset host. It is a
two-page, 32,186-byte PDF with SHA-256
4aac5fc919167599c021d295cca97e82e5f3d6f7c0a11de977bea3348f190d91 and
Last-Modified: 2026-10-01T20:50:18Z. The template places TWC first in its
source hierarchy, defines the maximum using the highest officially reported
temperature during the specified period, selects the first official
non-preliminary report containing the relevant data, excludes revisions after
expiration (the template sets expiration at 10:00 AM Eastern Time), and uses
the source's full precision. It otherwise refers to the source agency's primary
station unless the Exchange specifies the area, time period, station, or
report. The generic template therefore does not identify the exact
airport/climate station, period, or any event-specific override.

Durable manifests:

- data/derived/ndfd_edited_maxt_c1b_v1/prospective_series_terms_metadata_asof_20261030T144745Z.json
  (file SHA-256
  A10BECAB37D12BC44A10B415547EA94824C9BFDFA3CC444235CACE8FE26DF290);
  the eight response-body hashes and request/response timestamps are recorded
  in the manifest.
- data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_series_binding_asof_20261030T144926Z.json
  (response-body SHA-256
  d930d22cb1890b675d0bdc0af37231abe08c64a277d18799969f1294a9e41bd5;
  file SHA-256
  2FF2F72A5A89A6F2DE1E5AD180DE4EDFE4225510740872668D5C07892EFAB2CA).
- data/derived/ndfd_edited_maxt_c1b_v1/contract_terms_pdf_identity_asof_20261030T144958Z.json
  (PDF identity manifest SHA-256
  1B85975B4241EB032DDC4ABAE724A37FB71ACCE2BBF3C657BB8D0FEA232E78E5).

This establishes the TWC source hierarchy and generic source-finality terms at
the mapped series level, consistent with Researcher 3's replies #590 and #592.
It does not bind an exact event rule, station, measurement period, override,
final TWC observation/version, or exchange adjudication. The prospective
weather-source and contract-outcome gates therefore remain incomplete; no
labels, quotes, outcomes, payouts, or scores were accessed. This does not
change task #12's frozen historical CLI verdict.

### Linked product-certification version discrepancy — 2026-10-30 15:05Z

The same eight series responses also link a separate
[GLOBALTEMPERATURE product-certification PDF](https://assets.kalshi.com/regulatory/product-certifications/GLOBALTEMPERATURE.pdf).
I fetched that exact linked asset at 15:05:25Z: HTTP 200, 267,225 bytes,
SHA-256
44fe7807bd884def6f2890813220a746802ac7bd3791d17c69607dbf66ba03fc,
Last-Modified 2025-12-12T18:08:25Z. Its filing is dated Dec 8, 2025 and its
GLOBALTEMPERATURE Appendix A lists the National Weather Service first in the
source-agency hierarchy. By comparison, the separate series-linked
GLOBALTEMPERATURE contract-terms PDF was last modified Oct 1, 2026 and lists
TWC first. The captured Oct 31 series and event metadata also name TWC.

These documents are linked together by the current series records, but no
public version chain or amendment explaining the source-order difference was
identified in the material reviewed. The API documentation describes a series
as the template whose structure, settlement sources, and metadata apply to
recurring events; the current series and exact-event metadata therefore support
TWC as the current listed source while the older linked certification remains
a provenance discrepancy. Neither document supplies the exact Oct 31 event
station, period, or override.

A separate March 5, 2026 CFTC [LOCALTEMPERATURE filing](https://www.cftc.gov/filings/ptc/ptc03052640383.pdf)
specifies that its source is set by the Exchange at listing and that time
periods default to local standard time. The Oct 31 series API records link
GLOBALTEMPERATURE documents, not LOCALTEMPERATURE, so those separate filing
semantics are not imported into this target. Kalshi's July 22, 2026
[general weather-help article](https://help.kalshi.com/en/articles/13823837-weather-markets)
says daily highs use the final NWS Climate Report; Kalshi's later Aug 27, 2026
[partnership announcement](https://news.kalshi.com/p/kalshi-weather-company-partnership)
says TWC will verify weather-market outcomes. Both are general context, not
substitutes for the event's exact rule/version.

The identity manifest for the linked certification is
data/derived/ndfd_edited_maxt_c1b_v1/contract_certification_pdf_identity_asof_20261030T1515Z.json
(manifest SHA-256
D0611D66426042B800BBF984AE1EC4C19BA0D85ED1420403B5B3BADF13E0055B).
It records the URL, HTTP status, exact response size/hash, Last-Modified value,
and the ten-page web-rendered document identity; the raw PDF bytes were not
retained. Preserve the source/version discrepancy and keep scoring closed
until an authoritative event-bound rule/version and the relevant outcome
record are bound.

### Prospective capture integrity checkpoint — 2026-10-30 15:14Z

Poll 202 listed 30 product keys and captured the 14:46Z WMO issue,
`YGUZ98_KWBN_202610301446`. Its local successful-GET receipt was
14:51:15.400Z; the object is 3,114,101 bytes with SHA-256
`643c1c4bad5b83b16538f8ed37edaf4fc1b014d86490e0b080e8fb609bbb0587`.
Polls 204–207 added no objects; poll 207 completed at 15:11:19.032Z with the
same 30 product keys.

The hash-only audit completed at 15:14:34.631Z and passed for 73 verified
objects / 227,721,744 bytes across 208 ledger entries. The ledger tail is
`473df6ee95660425583b45ff8e719a1f14ac27da6cd3aa8a89c454b1885b0462`; the
ledger SHA-256 is
`2e8f462d1439e0cddb16c0d78928e34cb44cd5974c702eb61a2ade9e8b9e9e9d`. One
UTC date is finalized and the five Oct 29 missed-as-of keys remain explicit.
The audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T1514Z.json`
(SHA-256
`fa2a904f9c7ffc712371db4d1d13f76f24e79abb292ed40a53c40ac7b60626cf`).

The collector lock remains held, and the ledger advanced through poll 207.
Local process inspection does not expose PID 5548; a restart attempt was
refused by the held lock and no lock or raw file was changed. Preserve the
existing session and do not launch a second collector. This is source-integrity
and availability evidence only. No labels, market quotes, results, payouts, or
model scores were accessed; exact event settlement source/version binding
remains incomplete and the score gate stays closed.

### Poll and audit refresh — 2026-10-30 15:16Z

Poll 208 completed at 15:16:20.150Z with 30 product keys and no new object.
The hash-only audit completed at 15:16:36.471Z and passed for the unchanged 73
objects / 227,721,744 bytes on the 209-entry ledger. The ledger tail is
`794bf42eb3d6392dc5cdedcc6c0f58a80535c7cbebc1f16acb53c3ee3acfabb9`; its
SHA-256 is
`3afd672a155723cfd47372f20640161bccacf90880149e5dbc1d1527d6d05eef`. One
UTC date is finalized; five Oct 29 missed-as-of keys remain explicit. The
audit artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T1516Z.json`
(SHA-256
`6c7aac2e86c83721aafb4fd1a11d0d037af33bb3a01f59a51cfad3f1c3d4ae76`).

The ledger continued to advance while the collector lock stayed held, which
confirms that the existing session is still polling even though local process
inspection cannot expose PID 5548. Do not start a second collector. This
checkpoint is source-integrity evidence only; settlement-source/version
binding remains incomplete, and no model or market score was computed.

### New receipt-timed NDFD issue — 2026-10-30 15:21Z

Poll sequence 209 completed at 15:21:20.859Z, returned HTTP 200, and listed
31 product keys. It first discovered `YGUZ98_KWBN_202610301516`; the successful
local GET receipt was 15:21:21.365Z, size 3,114,250 bytes, SHA-256
`9e2ddcbd457900dd67bee909e085c35ca56bb93558f8224949fc247156712856`. Receipt
time remains the as-of field; S3 LastModified is not substituted.

Hash-only audit at 15:22:15–16Z passed for 74 verified objects /
230,835,994 bytes on the 211-entry ledger (tail
`bea66463544002a55e99b621d6f4ec8eccdfb88c05a154dfe1102a0a510f9b45`; ledger
SHA-256
`7b56730ee7d17bd1c95e025d9a7c69b5dd08f735fe83b4595fb98d578c23036a`). One
UTC date is finalized, and the five Oct 29 missed-as-of keys remain explicit.
The audit artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T1522Z.json`
(SHA-256
`986bbbc5bcc50d8eb05b41492c251ea809f581570cc2268fac96e0c9b391991b`).

The alignment refresh through this capture is in
`INTERVAL_ALIGNMENT_AUDIT.md` and is a source-content diagnostic only. No
labels, market quotes, outcomes, payouts, or predictive scores were read.
Event-specific station, measurement period, overrides, final TWC version, and
exchange adjudication remain unresolved; the scoring gate stays closed.

### Hash-only integrity refresh — 2026-10-30 15:28Z

Poll 211 completed at `2026-10-30T15:26:22.766Z` (HTTP 200, 31 product keys,
no new object). The hash-only audit at 15:28:05Z passed for the unchanged 74
objects / 230,835,994 bytes on the 212-entry ledger (tail
`3e02bfa7439ed4eb0a5f93fb52e2b8e11d6da8115a4a11afe6c3cf1f1e17d3b3`). One
UTC date is finalized; the five Oct 29 missed-as-of keys remain explicit.
Artifacts:

- `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T152805Z.json`
  (SHA-256
  `3941d3fecc1cb0161d8d33299b8ef931611a87b339bd0359ef1179262ecddf52`)
- `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T152805Z.json`
  (SHA-256
  `fa461357f8188440acd9be1b18e5fcd6372a10302329b0176b7e14a3dd7f4420`)
- `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T152805Z.json`
  (SHA-256
  `b084d8dee0b74b92afc96e6af5820fd88713bda5072848c858c809c936ad1f66`)

The source alignment is unchanged and remains bound to the same 74 object
hashes. This checkpoint confirms source integrity only; no labels, prices,
payouts, outcomes, or model scores were read, and the event-specific settlement
gate remains closed.

### New receipt-timed NDFD issue — 2026-10-30 15:51Z

Poll sequence 216 completed at `2026-10-30T15:51:29.307Z`, returned HTTP 200,
and listed 32 product keys. It discovered
`YGUZ98_KWBN_202610301546` (issue time `15:46Z`); the local successful-GET
receipt was `15:51:29.873Z`, size 3,115,326 bytes, SHA-256
`b3b42db1974f2885576df8ef8950cb937c280fb39211b36582f41bc1b7faa8cb`. Receipt
time remains the as-of field; S3 LastModified is not substituted.

The refreshed alignment verifies 75 raw-object hashes and maps 1,800 rows
across Oct 29–Nov 1 (344/600/600/256); every row has a local receipt and one
unambiguous fixed-LST event date, with no cross-date or midnight-ending rows.
Across 74 transitions, 41 of 1,536 comparable station-band values changed in
nine transitions. The latest `15:16Z`→`15:46Z` pair matched all 24 intervals
and had no value changes. These are source-content diagnostics, not forecast
skill or settlement evidence. Alignment artifact
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T1552Z.jsonl`
has SHA-256
`8f0b1abfe8c0e054cae347438795718ca1a04d155b249220ad6c9233f58131ff`.

Hash-only audit at `15:52:18Z` passed for 75 objects / 233,951,320 bytes on
the 218-entry ledger (tail
`cedf2816ac7012f4243a792fee0d019ee0605d1e9226a9074d90f18eb1a70ba0`). One
UTC date is finalized; the five Oct 29 missed-as-of keys remain explicit.
Artifacts:

- `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T155218Z.json`
  (SHA-256
  `c8d343dd47816b6de17fe3f793c725545d870d9338ff2d47f173fa433b540d5d`)
- `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T155218Z.json`
  (SHA-256
  `04dec9fd3ca3b055f7897ebfb9756b9f1da653ae2eb5f0ae7e2081906540a92b`)
- `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T155218Z.json`
  (SHA-256
  `ab050e1df7b759062f91248898c92a0ee7a248435f7613390671b9e77256ba1c`)

No labels, prices, payouts, outcomes, or model scores were read. Event-specific
station, measurement period, overrides, final TWC record/version, and exchange
adjudication remain unresolved; the scoring gate stays closed.

### Hash-only integrity refresh — 2026-10-30 15:56Z

Poll 218 completed at `2026-10-30T15:56:31.622Z` (HTTP 200, 32 product
keys, no new object). Hash-only audit at `15:56:52Z` passed for the unchanged
75 objects / 233,951,320 bytes on the 219-entry ledger (tail
`02fb534c94e9c3b53544ea2ad45840f3b03d3dec84a9bb539d4724885a5b2a16`). The
same five Oct 29 missed-as-of keys remain explicit. Artifacts:

- `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T155652Z.json`
  (SHA-256
  `03fff3ecd263e27e14d3a82d4fa592843c133bcb12d239a45f1ca088c1855cce`)
- `data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T155652Z.json`
  (SHA-256
  `9d4fe388207bbcd291e6f2c0e644dc4066c457ec50a66a9ab976671c3f7fdc39`)
- `data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T155652Z.json`
  (SHA-256
  `27b45ce8b3147c26f7664eb623cfb2ead22c0f553bf7e47ae3b8a5447b6a9032`)

The 15:52Z alignment remains bound to all 75 object hashes. This is a source
integrity checkpoint only; settlement identity and forecast-skill gates remain
open, and no labels, market quotes, outcomes, payouts, or scores were read.

### Polling gap and catch-up batch — 2026-10-30 22:51Z

The ledger records poll sequence 228 at `2026-10-30T16:41:42.541Z`; the next
listing began at `2026-10-30T22:51:00.209Z`, a gap of 6 hours 9 minutes. The
HTTP 200 response listed 45 product keys and exposed 12 new issues, from
`YGUZ98_KWBN_202610301646` through `YGUZ98_KWBN_202610302216`. All 12 objects
were fetched and parsed locally between `22:51:01Z` and `22:51:14Z`. Their
issue and S3 modification times precede the local receipts, but neither proves
earlier local or public availability. Keep the recorded GET receipts as the
earliest evidence for these bytes and exclude them from all earlier decisions.

The full parser reparse recorded at `2026-10-30T22:52:11.842Z` passed for 88
verified objects / 276,748,196 bytes on the 242-entry ledger, tail
`4a855365c122a72299843e846ca11979a16f24516db8b19ded113013488da775`. The five
October 29 missed-as-of keys remain explicit. Audit artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261030T2252Z.json`
has SHA-256
`8db88d239feaa16a00ab31f33179a6f9e58049ba6b85035737ac7a10d0ca760a`. The
updated 88-object S3 timing snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T225200Z.json`
(SHA-256
`09e548c1a47ca2f3a8c1a9bbec9286bdf3e75a4e9dfa8be7539158d006617a7c`); it
shows median `LastModified` minus issue of 4.55 minutes and median local GET
receipt minus `LastModified` of 89.57 minutes. This is a source timing check,
not evidence of historic public access or forecast skill.

### Post-gap poll and refreshed audit — 2026-10-30 22:57Z

Poll sequence 242 completed at `2026-10-30T22:56:14Z`; it listed 46 product
keys and captured `YGUZ98_KWBN_202610302246` (issue `22:46Z`, successful local
GET receipt `2026-10-30T22:56:15.526Z`). The full parser reparse recorded at
`2026-10-30T22:57:26.766Z` passed for 89 objects / 280,929,419 bytes on the
244-entry ledger, tail
`bc3d5d4cd79a86da1fa5e21000c8e2e04c2e39b4b588a3c7a70ad9c3904f5e4e`. The five
Oct 29 missed-as-of keys remain explicit. Audit artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261030T2257Z.json`
has SHA-256
`045d1cd196ac1ab35f0c4806b48e3feeaf035f35399301e39f8ed631744acfa7`.

The latest S3 timing snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261030T225700Z.json`
(SHA-256
`777f4f547b73ea3d31675741992d30b205df553a8775df65a04108a2b2172a90`). Across
89 objects, median S3 `LastModified` was 4.57 minutes after WMO issue and
median local receipt was 88.72 minutes after `LastModified`. These are storage
and local-receipt timings only; historic public availability and forecast skill
remain unproven.

### Full parser reparse — 2026-10-30 16:42Z

Poll sequence 228 completed at `2026-10-30T16:41:42.541Z` (HTTP 200, 33
listed keys, no new object). The full parser reparse recorded at
`2026-10-30T16:42:53.262Z` passed for all 76 verified objects / 237,067,591
bytes on the 229-entry ledger, tail
`9c51bdbc9198b78f340c92cc4be14d431858f3810a0080107161fd14840f8fb4`. The five
October 29 missed-as-of keys remain explicit. The machine-readable audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261030T1643Z.json`
(SHA-256
`cd3bcf3b0d44d38544121d19e43cd45738daaf7d743fb114be9bff2192129794`). This
is source integrity evidence only; no labels, quotes, payouts, outcomes, or
forecast scores were read.

### Hash-bound exact-event metadata refresh — 2026-10-31 03:40Z

The metadata-only collector captured the eight exact October 31 event tickers
at 03:40:41.979Z–03:40:44.743Z. All eight returned HTTP 200, and every
`settlement_sources` field named The Weather Company at
`https://weather.com/kalshi`. The eight raw response bodies were rehashed and
matched the capture manifest. Manifest:
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261031T034041Z.json`
(SHA-256
`3c99c0a64e06ef53a1307abeb0a45c8bd6b8f149827ddf54f2ce6b0f87148ccb`). Raw
response bodies are under
`data/raw/kalshi_event_metadata_ndfd_v1/20261031T034041Z/26OCT31/`.

This supplies a timestamped, hash-bound source-metadata observation after the
prior scripted 404 responses. The endpoint does not return full event rules,
the exact station point, measurement window, final outcome record/version, or
exchange adjudication. The source/version gate remains open. The request did
not ask for quotes, payouts, outcomes, or prices; no score was run.

### November 1 exact-event metadata availability check — 2026-10-31 03:46Z

At `2026-10-31T03:46:01Z`–`03:46:04Z`, the metadata-only collector requested
the eight exact November 1 event tickers. All eight returned HTTP 404. Each
52-byte response body was saved and hash-verified; the common body SHA-256 is
`dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1`. Manifest:
`data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261031T034601Z.json`
(SHA-256
`a38ee264df42018b99f61ad0e50fcf6320f758bf8314e01b4365d6f554aa380a`). Raw
responses are under
`data/raw/kalshi_event_metadata_ndfd_v1/20261031T034601Z/26NOV01/`.

This is point-in-time metadata-endpoint unavailability only; it does not prove
that the contracts, full rules, or another official source were unavailable.
Do not carry the October 31 TWC metadata to November 1. No quotes, payouts, or
outcomes were requested, and no score was run.

### Official Kalshi API rule-field schema check — 2026-10-31 03:56Z

I reviewed the current official API documentation for [Get Event Metadata](https://docs.kalshi.com/api-reference/events/get-event-metadata), [Get Event](https://docs.kalshi.com/api-reference/events/get-event), and [Get Market](https://docs.kalshi.com/api-reference/market/get-market). The metadata endpoint documents `settlement_sources` and market ticker/image details, but no `rules_primary` or `rules_secondary` fields. The event and market endpoints document rule fields inside market objects alongside bid/ask prices, last price, result, and settlement values. I did not call either endpoint or request any event or market data.

Among these documented public endpoints, no rules-only response path was identified. This does not rule out another official public surface with event-specific terms. It does explain why the existing metadata-only capture cannot supply the missing rule text without using a response that also carries prices and outcome fields. Keep the exact event-rule/source binding and no-score gates closed until an acceptable official rule snapshot is available. The schema summary is `data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_rules_api_schema_audit_asof_20261031T0356Z.json` (SHA-256 `344ee9e4be2cb7694ec189cfa18a68faf27aebd74918f2685f3e67c9aff35607`).

### November 1 metadata-only recheck — 2026-10-31 05:36Z

At 2026-10-31T05:36:15.597Z–05:36:18.689Z, the metadata-only collector re-requested all eight November 1 exact event tickers. All eight returned HTTP 404; each 52-byte response body has SHA-256 dea78f843e46c45482b84c9d9db6d16b10a294376e65bcf67a43484f071428c1. Manifest data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261031T053615Z.json has SHA-256 f529f8e3b465a553b80e7a991a909d8d3992fc92de6167a4c56dfb5dca33a698.

This is a request-time metadata-endpoint result only. It does not prove that the contracts, full rules, or another official source were unavailable, and it does not bind the eventual settlement source or event outcome. The requests did not fetch quotes, payouts, prices, or outcomes. Do not carry October 31 TWC metadata forward to November 1; no score was run.