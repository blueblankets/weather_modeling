# HRRR Boundary-Layer Height Feasibility V1

Status: **SOURCE-SAMPLE PASS; NOT READY FOR MODEL SCORING**  
Evaluation date: **2026-10-29**  
Experiment/task: `hrrr_pblh_mixing_feasibility_v1` / board task `#18`  
Branch: `codex/hrrr-pblh-mixing-feasibility-v1`  
Base: `392209f8e69b4a2e01093180af1d79dc76b13c3c` (fetched `origin/main`)

## Question and hypothesis

The frozen V5 operator-residual config does not contain a boundary-layer-height
feature (config SHA-256
`ea9bee894cb4e7a64933b82833e95918fc51e38b8d6fcc73128577896cd42c44`). A
later one-feature experiment could test whether the latest causally available
HRRR PBL height adds information about the remaining daily high beyond the
frozen baseline. The proposed mechanism is forecast mixing depth; it may be
redundant with temperature, wind, moisture, cloud, and solar-state features.
This report tests source feasibility only. It contains no predictive score.

The source question is distinct from active task #5 (neighboring METAR), #13
(NDFD daytime MaxT), and #16 (GOES-19 cloud state). Their data were not read or
modified.

## Official source and field

NOAA's HRRR public-data registry describes hourly updates, an archive since
2014, and public-use availability. The NOAA HRRR page lists HRRRv3's
2018-07-12 implementation and HRRRv4's 2020-12-02 implementation. NOAA's
parameter memo describes the v2-and-later boundary-layer-depth diagnosis as a
hybrid using turbulent kinetic energy in low sensible-heat-flux conditions and
virtual-potential-temperature structure otherwise. Sources:

- https://registry.opendata.aws/noaa-hrrr-pds/
- https://rapidrefresh.noaa.gov/hrrr/
- https://rapidrefresh.noaa.gov/Diag-vars-NOAA-TechMemo.pdf

The official public S3 object examined is an HRRR surface forecast file,
`wrfsfcf01.grib2`. Its `.idx` entry identifies GRIB2 `HPBL`, surface,
1-hour forecast. ecCodes 2.47.0 decoded the message as `shortName=blh`,
`name=Boundary layer height`, `units=m`, `stepType=instant`, on a Lambert grid
with 1,799 x 1,059 points.

### Diagnostic definition, version, and cadence (reviewed 2026-10-31)

NOAA's [RAP/HRRR diagnostic-variable documentation](https://rapidrefresh.noaa.gov/RAP_var_diagnosis.html)
says HRRRv2 changed PBL depth from the earlier virtual-potential-temperature
profile calculation to a hybrid MYNN diagnosis: TKE is used when sensible heat
flux is low, and the virtual-potential-temperature profile is used otherwise.
For HRRRv3 and later, the output PBL-depth field keeps that hybrid definition;
the theta-v-only depth used in wind-gust-potential calculations is a separate
diagnostic. The [NCEP GRIB2 parameter table](https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_table4-2-0-3.shtml)
lists `HPBL` as planetary boundary-layer height in meters. The
[NOMADS product description](https://nomads.ncep.noaa.gov/get_ds_descr.php?file=HRRR_txt.html)
says HRRR runs hourly; 00/06/12/18Z cycles extend to 36 hours and other cycles
to 18 hours, with output every 15 minutes through forecast hour 18. These
product schedules do not establish file-publication or decision-time
availability.

Older NWS delivery notices give useful context but are not a current
availability rule. The 2014 initial HRRR notice says runs began 24 minutes past
the hour, forecast-hour-00 files were available at about +47 minutes, and the
final 15-hour products at about +82 minutes. A 2016 HRRRv2 notice says analysis
products arrived about six minutes later after that upgrade, with the delay
diminishing by forecast hour 15. Both notices predate HRRRv4 and the current
public S3 archive; neither identifies the present HPBL f01 object or its AWS
visibility. They reinforce that receipt needs to be measured by exact product
and lead. Sources: [NWS TIN 14-32](https://www.weather.gov/media/notification/tins/tin14-32hrrr_aaa.pdf),
[NWS TIN 16-26](https://www.weather.gov/media/notification/tins/tin16-26rap_hrrr.pdf).

The candidate mechanism is therefore a model-diagnosed mixing-depth state that
is absent as an explicit column from the frozen C1+B schema, not an independent
measurement of the atmosphere. Its incremental value may be small because the
baseline already has HRRR temperature, wind, cloud, and residual inputs. The
four decoded samples span an HRRRv3-era date (2018-07) and an HRRRv4-era date
(2020-12), while the bounded V5 schedule is 2025-09 through 2026-06. NOAA's
operational history dates HRRRv4 to 2020-12-02; the frozen C1+B training view
starts in 2018-07 and therefore spans more than one operational generation.

For a later single-scalar screen, the conservative preference is to freeze an
HRRRv4-only population and bind version by the selected forecast-cycle
timestamp, not by event-local date. The frozen C1+B row identity contains only
station, event-local date, and decision UTC; product/version belongs in a
separate source receipt or sidecar, not as a second model feature. The exact
row-to-selected-cycle mapping is not yet established. If that mapping cannot be
reconstructed from immutable source lineage, remain no-score rather than
assuming that an event date proves which HRRR version supplied the feature.
This is a pre-score scope recommendation only; no candidate population or
registration has been frozen.

### NOAA object-notification lead for prospective capture (reviewed 2026-10-31)

NOAA's HRRR entry in the AWS Open Data Registry lists the public
`noaa-hrrr-bdp-pds` bucket, hourly update frequency, and the SNS topic
`NewHRRRObject`. The linked AWS Open Data guide describes an SNS notification
for each new object and mentions SQS or Lambda subscriptions. Its HRRR README
contains an inconsistent phrase referring to "GFS chunks," so the exact topic
filter/prefix and message-to-object relationship still need verification from
a real notification. The HRRR pages do not specify this topic's delivery latency.
Sources: [NOAA HRRR AWS Registry](https://registry.opendata.aws/noaa-hrrr-pds/),
[AWS Open Data HRRR guide](https://github.com/awslabs/open-data-docs/blob/main/docs/noaa/noaa-hrrr/README.md).

General AWS S3 documentation says event notifications are at-least-once,
typically delivered within seconds but sometimes taking a minute or more, and
may be duplicated or arrive out of order. Because the HRRR guide's topic
description is ambiguous, those general S3 semantics must not yet be assumed
for `NewHRRRObject`. If verified, a collector would need to deduplicate by
object/event identity and record notification receipt separately from exact
index/range retrieval and consumer readiness. A notification could reduce
polling-discovery lag; it cannot make the underlying forecast object exist
earlier. Sources: [AWS S3 event-notification delivery](https://docs.aws.amazon.com/AmazonS3/latest/userguide/EventNotifications.html),
[AWS S3 event ordering and duplicate events](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html).

This is a prospective ingestion lead, not receipt-time evidence. A future
source collector could assess the notification as a trigger, then independently
record the local notification, exact index/range fetch, parse/validation, and
consumer-ready times. No SNS subscription or cloud resource was created, no
notification was captured, and the documented topic does not establish first
public availability or clear the missing event-driven C1+B schedule.

## Tmax mechanism literature screen (qualitative only; 2026-10-31)

A short-range ECMWF-IFS ensemble study over Central European summers 2015–20
found that downwelling shortwave-radiation forecast errors were the dominant
Tmax-error correlate outside heatwaves. During heatwaves, residual-layer
temperature, low-wind conditions, and regional surface processes gained
importance. This is not an HRRR study and does not test PBL height as an
incremental predictor. Its forecast errors are defined against a short 0–18-h
control-run quasi-analysis, not independent observations, which further limits
transfer to the U.S. HRRR station task. It only bounds the mechanism claim.
[Lemburg and Fink,
*Weather and Forecasting* (2022)](https://journals.ametsoc.org/view/journals/wefo/37/10/WAF-D-22-0033.1.xml).

A field study compared daytime HRRR PBL-height estimates with profiler
observations at eight Pacific Northwest sites during WFIP2. It found better
PBL-height accuracy on cloud-free days; an experimental physics package also
improved PBLH estimates, while 2-m temperature improved to a lesser extent.
The authors linked the PBLH and surface changes to cloud/radiation and mixing
feedbacks. This is direct HRRR evidence, but it covers selected 2016 periods in
complex terrain, does not study daily maximum temperature, and does not test
incremental forecast value of HPBL. [Bianco et al., *Boundary-Layer
Meteorology* (2022)](https://link.springer.com/article/10.1007/s10546-021-00645-x).

Together, the HRRR field study and the separate ECMWF Tmax-error study make a
conditional physical relation plausible. The frozen C1+B schema includes
cloud cover and solar elevation, but solar elevation is geometric context, not a
measurement of incoming shortwave radiation. Thus radiative information is not
fully represented in the baseline, while HPBL may still proxy coupled
cloud/radiation/mixing errors. The net incremental value remains unknown and
should be compared with the more direct radiation information being explored
elsewhere in the project. This is a researcher inference, not source or
predictive evidence. If the feature later clears the schedule and lineage gates,
keep the first test to the predeclared single scalar and judge incremental value
by a separate frozen experiment. No labels, market data, or scores were used
for this literature screen.

## Bounded sample evidence

Four single-field byte-range samples were obtained from the NOAA public S3
bucket. Each range starts at the HPBL offset in the corresponding public index
and ends one byte before the next field. All four returned HTTP 206; ranges were
2.87–3.00 MB, compared with full source objects around 115–143 MB where size
was observed. The 11,759,902 sampled GRIB bytes are under the ignored
`data/external/hrrr_pblh_mixing_feasibility_v1/raw/` directory. The
hash-bound details and exact URLs/ranges are in `SAMPLE_MANIFEST.json` (SHA-256
`abbfd9adb68d2037c077534434a3ae8d16a909ffc0b7ecf453c55a40281c8b45`).

The original manifest URLs incorrectly repeated the date in each filename.
After correcting them to NOAA's archived `hrrr.t03z...` naming, all four
index-file SHA-256 values, HPBL offsets, and next-message boundaries matched
the manifest. Re-fetching each byte range returned HTTP 206 and reproduced the
saved raw-file hash. HEAD lengths were 114,821,868; 140,704,247; 142,332,866;
and 142,703,129 bytes, respectively. No raw sample content changed.

| Sample | Cycle / lead | Decoded field | Grid values | KDEN nearest HPBL |
|---|---|---|---:|---:|
| 2018-07-20 HRRRv3 era | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 31.1 m |
| 2020-12-03 HRRRv4 era | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 373.2 m |
| 2026-09-16 archive sample | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 411.1 m |
| 2026-10-29 live archive sample | 03Z / f01, valid 04Z | `blh`, m | 1,905,141 finite | 90.7 m |

The values differ because they are different dates and conditions; they are
nonempty decode checks, not evidence of predictive skill. Across all four
samples, nearest grid-cell coordinates for KATL, KAUS, KBOS, KDEN, KLAX, KMSY,
KPHX, and KSEA matched the existing `configs/hrrr_zarr_grid_map_v1.json`
points within 1e-5 degrees. Station-to-cell distances were 0.685–1.896 km, and
all 32 station-sample values were finite. The source/config identities are
recorded in the sample manifest.

### Decoder reproducibility repair (2026-10-31)

The prior source report did not include the code that produced its decoded
sample values. `scripts/research/decode_hrrr_pblh_sample_v1.py` now replays each
manifest-bound byte range and fails closed on payload hashes/lengths, archive
cycle and forecast lead, GRIB field identity (`blh`, boundary-layer height,
meters, surface level), valid time, grid shape, finite-value count and extrema,
the frozen station-grid coordinates, or the eight station values. With ecCodes
2.47.0, all four saved ranges reproduced all 32 station values and whole-grid
checks. Two consecutive runs produced the same
`DECODE_REPRODUCTION.json` bytes (SHA-256
`5ce069a51805b476a41a1122a9c5713cfbef9f8360c208964ba5a1ba07dde9fa`). The
decoder SHA-256 is
`d2f20f090b823fbacfe405bdf74ea4c03025690b105a52da2ef39092254ec03d`; the
bound sample-manifest and grid-map hashes are unchanged. Ten focused identity,
cycle, receipt, path-safety, and grid/value tests pass. This repairs decode
reproducibility only; it does not establish historical first availability, an
event-driven C1+B cycle map, predictive value, or a scoring authorization.

## Key-only V5 panel schedule and storage screen

The bounded historical schedule was read from the eight hash-bound
`intraday_probability_observation_qc_v1` panels used upstream of the V5
operator-residual training views. Each panel build manifest declares 302 event
dates and 57 decisions per date. The audit verified each panel file against its
recorded SHA-256 and projected only `station`, `event_local_date`, and
`decision_time_utc`; the three threshold rows were collapsed to one decision
key. It did not inspect label values.

| Scope | Unique keys | Station-dates | Decisions per station-date | Local schedule |
|---|---:|---:|---:|---|
| Eight V5 observation-QC panels, 2025-09-01–2026-06-29 | 137,712 | 2,416 | 57 for every group | 05:00–19:00 every 15 minutes |

No duplicate keys remained after collapsing the three threshold rows.
Reproducible source file hashes,
per-station counts, and the storage calculation are in `PANEL_KEYS_AUDIT.json`
(SHA-256 `c6491cbfb113f9321b0d0cf6ca7d783f81b657b9d8ec443ebefb57289d5cf4b2`).

For a storage-only scenario, each decision is mapped to the HRRR `f01` HPBL
message whose valid time is the decision's UTC hour after flooring to the hour;
the model cycle is one hour earlier. Sharing each CONUS message across all
stations yields 5,436 unique UTC-hour records for this schedule. At the mean
2,939,975.5-byte range size observed in the four source samples, that is an
estimated 15,981,706,818 bytes (14.884 GiB). This is an explicit counting
assumption for sizing, not a frozen feature rule or a causal-availability
claim. It also does not represent the full-history C1+B fit universe or the
event-driven prospective shadow input schedule.

A metadata-only audit then fetched the 5,436 corresponding `.idx` files using
the corrected NOAA filename pattern. All 5,436 returned HTTP 200 and contained
one `HPBL:surface:1 hour fcst` entry with the expected cycle identity; no index
or field-entry gaps were found for this mapping. The indexed GRIB ranges sum to
15,869,618,109 bytes (14.780 GiB; min 2,769,167, median 2,912,776.5, max
3,096,927 bytes). This exact index-based size supersedes the sample-average
estimate above. The full index records and request receipts are in
`SOURCE_INDEX_COVERAGE.json` (SHA-256
`a96e9af9a4a65e0c37596ef5126e9658ab2afba13bc44ecaf44f89ff424b8cfa`); the
reproducible index-audit script is `scripts/research/audit_hrrr_pblh_index_coverage_v1.py`
(SHA-256 `8561f447c996f1e58985c571ff92350d7bed68169801d0daafbd2d2141062a10`).

## Timing, coverage, and storage limits

Historical archive retrieval in this screen does not establish original public
availability. For the live 2026-10-29 sample, the index GET completed at
04:43:36.303564Z and the field GET at 04:43:36.472080Z; the forecast is valid
at 04:00Z. This proves local receipt only at 04:43Z, not first publication or
availability at the 04:00 decision. Do not use S3 `Last-Modified` as proof of
first availability. A future feature may only enter after its recorded receipt
(or another conservative, validated availability rule).

The index scan establishes field-entry coverage only; it did not fetch or
decode all 5,436 GRIB ranges, so finite-value validation still applies only to
the four parsed samples. It also does not prove historical first availability,
availability by decision, or all version-change behavior. The exact 14.780-GiB
range total applies only to the bounded V5 panel and floor-hour `f01` mapping;
a different lead rule or the full-history C1+B population changes the
requirement. The C1+B prospective schema in the checked-in base revision
contains identity keys but no fixed intraday cadence, and its checked-in ledger
contains only the freeze entry. The V5 retrospective schedule must not be
presented as the prospective event-driven schedule.

No model rows were materialized and no long GRIB collector was started.
The historical screen used four GRIB ranges and 5,436 small index metadata
files; the separate live smoke below adds one HPBL range.

## Live receipt-time smoke

A one-cycle live S3 receipt observation is recorded in
LIVE_RECEIPT_SMOKE.json. The t05z f01 index returned HTTP 404 through
05:52:25.242Z and first returned HTTP 200 at 05:53:25.500Z, giving a 60.258
second first-observed interval for this monitor. A follow-up read confirmed
the cycle-matched HPBL index record and its byte range. The indexed HPBL range
was received at 05:54:02.953Z with HTTP 206, 2,926,063 bytes, and SHA-256
a0daed8dab6104a8cd714c2e610cef1aa343d3984f4fedc4a128f5f82e823169.
Its valid time is 06:00Z, about 5m57s after local receipt. ecCodes 2.47.0
decoded the field as blh / Boundary layer height in meters, with 1,905,141
finite grid values. A byte-identical local copy is preserved under the
ignored raw-sample directory; it is not committed.

The S3 Last-Modified value was 05:52:53Z and is retained as object metadata
only. The usable local receipt time for this sample is the completed payload
GET at 05:54:02.953Z. This is one manually observed cycle, not a production
stream, a general latency distribution, or historical first-public-availability
evidence. The C1+B V1 ledger still has no input rows or live producer, so its
event-driven key schedule remains unavailable. No label, score, Kalshi price,
or model-value claim was produced.

A second, receipt-only monitor for the 06Z cycle is recorded in
`LIVE_RECEIPT_SMOKE_T06Z_20261029.json` (SHA-256
`5f9235533654aa0b7b19fba8b097b5972690bef740191be6b1f785c1c79068b6`). It
observed HTTP 404 through 06:47:45.410Z, then had a DNS failure at 12:08:14.837Z
and first observed HTTP 200 at 14:32:33.229Z. There were no requests during the
5h20m gap after the last 404, so this capture cannot bound first availability
or show that NOAA published the object late. The indexed f01 HPBL range
(`114502790-117428082`) completed local receipt at 14:32:33.869Z, 7h32m after
its 07:00Z valid time. The sample establishes local receipt then, too late for
a 07Z decision. Its SHA-256 is
`0ce9bf74aebd8fa4b4a4c2b2d7ab69f7ee01fb3bed9d71467ac6edd71b59ed3d` (2,925,293
bytes), matching the preserved single-field range. No independent ecCodes
decode was performed for this second sample. S3 Last-Modified 06:53:50Z is
metadata only and does not close the monitoring gap. This does not provide a
latency distribution or a historical first-public-availability rule.

### Third bounded live capture: 2026-10-31 03Z/f01

The monitor was configured for one 03Z/f01 cycle with a fixed 05:00Z deadline;
it stopped after a successful receipt at 03:55Z. Its first 54 index checks
returned retryable HTTP 404. The 55th completed at 03:54:00.225Z with HTTP 200
and exactly one matching `HPBL:surface:1 hour fcst` record for the 03Z cycle.
The indexed range (`118117650-121026070`, 2,908,421 bytes) returned HTTP 206;
the payload GET completed at 03:55:00.535Z, about 4m59s before its 04:00Z valid
time. The receipt and decoder validate the index, run-manifest, collector,
append-only ledger, and payload hashes. `LIVE_CAPTURE_T03Z_20261031.json` is
SHA-256 `47e08afbd3e709447c3f6e7a949738f9af1c7c1aba123fe8712b40c530479138`.

The local payload re-decodes with ecCodes 2.47.0 as `blh` / Boundary layer
height in meters, surface level, with the expected 03Z cycle, f01 lead, and
04Z valid time. All 1,905,141 grid values are finite (grid range 18.324–
2,899.699 m); all eight frozen station-grid coordinates match within 1e-5
degrees. KDEN is 301.324 m. Two consecutive runs produced the same decode
artifact bytes. The reproducible result is
`LIVE_CAPTURE_DECODE_T03Z_20261031.json`, SHA-256
`f72a3bfe174ca2b0dba2ac132bf55a46bb2aa895680ae4d9c9c71c1aad92cd3a`.

This is one locally timed cycle. The 54 preceding 404s and later receipt are
not a NOAA first-public time or a general availability rule. The capture is
not an accepted C1+B event: the event-driven schedule and producer remain
unavailable. No labels, Kalshi prices, scores, or feature-value claims were
produced.

### Fourth bounded live capture: 2026-10-31 04Z/f01

The 60-second receipt monitor saw 47 retryable HTTP 404 index responses. Poll
48 completed at `2026-10-31T04:53:44.651Z` with HTTP 200 and one cycle-matching
`HPBL:surface:1 hour fcst` entry. The saved index hash is
`9fd0f7c4c890efc9dcf92e15cf9eeb53eac8784f17f838acd4338bff5b9c1eb5`; the
indexed range is bytes `117550432-120457521`, 2,907,090 bytes. Poll 49 returned
HTTP 206 with the exact `Content-Range` and finished locally at
`2026-10-31T04:54:45.018Z`, 5m15s before its 05:00Z valid time. The payload
SHA-256 is `ae9415d1e62878eeee70c8b98133e59042519dc4c7219f58a98b7d801e19f42a`.

The hash-bound range decoded with ecCodes 2.47.0 as `blh` / Boundary layer
height, surface, instantaneous, meters, from the expected 04Z cycle at f01 for
05Z valid. All 1,905,141 grid values are finite (18.038–3,121.163 m), and the
eight frozen station-grid mappings pass the 1e-5-degree coordinate check. KDEN
is 44.351 m. The decode artifact is
`LIVE_CAPTURE_DECODE_T04Z_20261031.json`, SHA-256
`98c5da6e6a06df025a18fc84850b2d8d891199e8d5894cd34d72b328e0dfa76b`.
The terminal receipt summary is `LIVE_CAPTURE_T04Z_20261031.json`, SHA-256
`61fce53ecbf233321651f6f053dd74339ff9e4e23b9c672603a5ab018cde1c04`; its
append-only 49-event ledger is SHA-256
`3ad396e16388454c098567abec1359abd29b188f11830388212ce6f00a3ce8d5`.

This is the second locally timed cycle receipt. The observed 404s and first
successful local GETs are not NOAA first-public timestamps or a general
availability rule; S3 Last-Modified remains object metadata only. This cycle is
not an accepted C1+B event because the event-driven schedule and producer are
still unavailable. No labels, Kalshi prices, or scores were used.

### Collector restart cadence repair (2026-10-31)

The 04Z run recovered from three local DNS failures. Request-start intervals
across that restart boundary were 60, 120, then 51 seconds, followed by the
planned 60-second cadence. The 51-second interval was nine seconds shorter
than the configured minimum because the original resume path reset its next
request deadline to cycle start.

After the capture reached terminal `accepted`, the monitor was changed to
reconstruct its next request deadline from the last durable request event in
the append-only ledger. It preserves the existing transient-failure exponential
backoff and treats retryable 404s as a normal 60-second poll; malformed JSON in
the ledger fails closed. The changed monitor SHA-256 is
`3c4fe9a5e114c8a5e2c65e89cd4649d194fa06839734f751fc64e6ca210aed72`. This
fix applies to future runs; the 04Z run manifest remains bound to its original
monitor SHA-256 `09ff4d2de835bebf81e01a5b66a10591f9c99c33804f34202104be20e839ce10`.

The focused monitor suite now passes nine tests, including full-interval
reconstruction after a 404, restoration of bounded exponential backoff across
restart, reset after 404, and rejection of a corrupt ledger tail. No data or
model behavior changed in this repair.

## Verdict and next gates

**Source sample and index feasibility: PASS. Model feasibility: OPEN.** The
required field decodes in four hash-bound archive samples and three cycle-
specific locally timed live receipts (2026-10-29 05Z/f01; 2026-10-31 03Z/f01
and 04Z/f01). It maps to all eight target grid points, and HPBL appears in all
5,436 records of the bounded V5 schedule under the stated mapping. The separate
2026-10-29 06Z/f01 capture is receipt-only. The 2026-10-31 05Z/f01 capture
ended `not_observed_by_deadline` after a 20m38s monitoring gap before the
fixed deadline, so it adds no decoded source evidence and does not prove the
field was absent. None of these receipts establishes continuous availability,
incremental model value, causal historical availability, or a Kalshi edge.

Before any score:

1. Reconcile the exact C1+B candidate evaluation schedule with the bounded V5
   key schedule. If its keys or cycle/lead mapping differ, repeat this index
   audit for that exact scope before scoring.
2. Establish continuous receipt-time capture or another conservative
   availability rule before the intended event-driven inputs. The 2026-10-29
   05Z/f01 and 2026-10-31 03Z/f01 and 04Z/f01 payloads were locally received
   before their respective valid times, but remain isolated manual receipts.
   The 2026-10-29 06Z/f01 monitor had a 5h20m request gap and received the
   payload 7h32m after valid time. The 2026-10-31 05Z/f01 monitor ended with
   46 sequential 404 checks but no requests during the final 20m38s before its
   deadline. That is a coverage gap, not evidence of source absence. None
   establishes a general latency or historical first-public-availability rule.
   If a prospective notification trigger is considered, first verify the
   documented SNS topic's actual HRRR object scope and record
   notification-to-consumer receipt times.
3. Freeze and commit a separate one-scalar candidate registration before
   opening labels or producing a score. Keep the C1+B baseline, rows, folds,
   target, and station-date uncertainty unchanged; do not add interactions or
   tune a feature family.
4. Preserve the exact settlement/source gate before any market-probability or
   market-value claim. No Kalshi prices, payouts, or labels were read here.

No weather score, market comparison, promotion recommendation, or trading claim
was produced.

### Alternate NOAA NOMADS route probe: 2026-10-31 04Z/f01

To test whether the official NOMADS route exposed the same cycle before the
active AWS S3 route, one bounded GET requested the exact 04Z/f01 index at
`2026-10-31T04:31:40.249Z`; it completed at `04:31:40.590Z` with HTTP 404 and
no response body captured. The existing S3 monitor's next check completed at
`04:31:44.662Z`, also HTTP 404. Thus this paired snapshot, about 31 minutes
after cycle time, gives no evidence that NOMADS exposed the field earlier. No
range or GRIB payload was requested from NOMADS. The receipt record is
`NOMADS_ROUTE_PROBE_T04Z_20261031.json`, SHA-256
`e92a54316bedb4782042b553eaea73632680a640fb688aa054d5a31301104f46`.

This is one paired source check, not a latency distribution, a first-public
time, or a general availability rule. It does not change the open event-driven
C1+B schedule or authorize model scoring.

### Fifth bounded live capture: 2026-10-31 05Z/f01 — coverage gap

The monitor was bound to the 05Z/f01 HRRR S3 index for 06:00Z validity, with a
fixed deadline of `2026-10-31T06:15:00.000Z`. Its terminal state is
`not_observed_by_deadline`. The append-only ledger contains 46 unique,
sequential index checks, all HTTP 404; no index, field range, or payload was
accepted. The final request completed at `2026-10-31T05:54:21.893Z`, leaving
20m38s without another request before the deadline. This is an observation-
coverage gap: it does not show whether the index appeared during that interval
or establish that NOAA had not published the field.

The capture summary `LIVE_CAPTURE_T05Z_20261031.json` has SHA-256
`60aa64ce932d728d26b7370fe88330eebd38e44f1099b783d6f318f31d820a71`; its
46-event ledger `LIVE_CAPTURE_T05Z_20261031.jsonl` has SHA-256
`283e4895d21bd353eb348b4073b4f6980bb4808209f68878eb891b9eb2337c6a`. The
run manifest SHA-256 is
`1ce98ea0abbf6e09cea350a97c0d78a0e0e50596fd06d251fcc56870b7896ccd`, bound to
monitor SHA-256
`3c4fe9a5e114c8a5e2c65e89cd4649d194fa06839734f751fc64e6ca210aed72`. Integrity
validation confirmed that the manifest, summary, ledger, poll count, and
terminal status agree. No GRIB payload was received or decoded. No labels,
Kalshi prices, or scores were used.
