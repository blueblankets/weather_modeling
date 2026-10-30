# Kalshi Weather Index Station Blend Feasibility

Status: **CAPTURE RUNNING — RESUME AUDIT PASSED**

Evidence cutoff: **2026-10-29 05:12:07 UTC**

Branch: codex/kalshi-weather-index-feasibility-v1  
Base: 392209f8e69b4a2e01093180af1d79dc76b13c3c  
Board task: #19  
Experiment ID: kalshi_weather_index_station_blend_feasibility_v1

## Question and value path

Could Kalshi's public minute-resolution Weather Index add timely spatial
temperature information to daily-high probabilities beyond the frozen C1+B
inputs? The plausible source mechanism is a five-station calibrated blend,
with per-member readings and quality fields, plus a published calibration
timeline. It is not a weather forecast, and it is also the input behind Kalshi
hourly temperature markets. The index may mostly repackage observations already
available in public METAR feeds.

This is source feasibility only. No weather model, settlement labels, Kalshi
prices, payouts, quote data, or trades were evaluated. There is no skill,
market-edge, or execution conclusion.

## Source and capture design

The collector uses the public endpoints documented by Kalshi:

- [Get Weather Index](https://docs.kalshi.com/api-reference/live-data/get-weather-index)
- [Get Weather Index Calibrations](https://docs.kalshi.com/api-reference/live-data/get-weather-index-calibrations)

It captures greater-boston, puget-sound, and la-coastal sequentially. The
registered plan is one detailed request per city per minute, with a five-minute
inclusive overlap, plus the full calibration timeline at launch and daily
thereafter. The configured capture window is 2026-10-29 05:00 UTC through
2026-11-13 08:00 UTC; target fixed-LST event dates are 2026-10-30 through
2026-11-12.
Concurrency is one, retries are bounded, and the aggregate raw-object cap is
500,000,000 bytes.

Before collection, the C: drive had 336,903,585,792 bytes free. A prior
seven-day detailed Boston query returned 5,396,215 bytes. Scaling a
five-minute response window across 15 days, three cities, and one-minute
polling gives a rough upper estimate below 200 MB; the cap is 500 MB. That
estimate is provisional and will be replaced with the measured run size.

The collector stores exact response bytes by SHA-256 and records the URL,
request parameters, local request-start and response-receipt times, HTTP
metadata, parser summary, and status in an append-only ledger. The manifest
binds the configuration and producer hashes. Writes are atomic, each existing
object is reverified before reuse, torn final ledger lines are quarantined, and
a cross-process lock prevents concurrent writers.

## Live startup and restart evidence

The bounded production-shaped capture at
2026-10-29 05:03:14–05:09:02 UTC made twelve accepted requests: three city
index reads and three calibration reads in cycle 1, then three city index
reads in each of cycles 2 and 3. All twelve returned HTTP 200 and parsed.
Restarting for cycle 2 reused the same three index body hashes; neither restart
repeated daily calibration reads. The updated collector added a durable
prepare/recovery record before each object write. Cycle 3 resumed from the
earlier producer version and continued under the new producer hash. The store
now has nine unique objects and 36,184 bytes. The independent integrity audit
passed:

- 12 accepted request events and 12 verified response references;
- 9 unique objects, all size/hash checks passing;
- manifest/config hash agreement;
- no unreferenced object files;
- 3 durable cycles with both producer hashes registered in the manifest;
- the later process resumed from cycle 2, and the earlier restart test resumed
  from cycle 1.

The exact startup audit and nine content identities are in
CAPTURE_INTEGRITY_STARTUP.json. The capture is durably paused after cycle 3;
that pre-run checkpoint was committed and pushed as `0ee7b60` before resuming
the same directory. The hidden collector resumed at 2026-10-29 05:11:56 UTC
(PID 31552 was visible at launch) and completed cycle 4 with three accepted
index reads. At the next audit, all 15 request events and response references
verified, all 12 unique objects passed hash/size checks, the four-cycle manifest
was `running`, and the audit verdict was PASS with no errors. Total unique
object storage was 39,330 bytes. The independent resume audit is
CAPTURE_INTEGRITY_RESUME.json. The collection directory remains ignored raw
data at data/raw/kalshi_weather_index_station_blend_feasibility_v1/capture/.

## Calibration and station coverage

Each city's fetched calibration history contains five equal-weight stations.
Across all 29 records (10 Boston, 10 Puget Sound, 9 Los Angeles), every
station weight was 0.20; offsets and configuration versions are preserved in
the raw calibration objects and startup audit. The newest observed version was
published 2026-10-26.

The member IDs were compared with the frozen AWC station graph in commit
ec4b6080db957f5ab07dca7f877e3f958eba5849 (graph SHA-256
6453789bc0c06776e21e05cc638920b5690763b85675b9f70b9612e95e014686). For this
coverage comparison, the Weather Index station IDs were normalized by removing
their trailing 1M product suffix to match the graph's ICAO identifiers. This
is a name-based crosswalk; the documentation does not define that suffix
mapping, so treat overlap counts as inferred pending a station-ID contract.

| City | Weather Index calibration members | Members also in AWC graph | Members outside AWC graph |
|---|---|---|---|
| Greater Boston | KBOS1M, KBED1M, KOWD1M, KORH1M, KTAN1M | KBOS, KBED (2/5) | KOWD, KORH, KTAN |
| Puget Sound | KSEA1M, KBFI1M, KPAE1M, KOLM1M, KTIW1M | KSEA, KBFI, KTIW (3/5) | KPAE, KOLM |
| LA Coastal | KLAX1M, KHHR1M, KLGB1M, KSMO1M, KSNA1M | KLAX, KHHR, KLGB, KSMO (4/5) | KSNA |

This establishes some constituent coverage beyond the current AWC graph, not
independent meteorological information or predictive value. The active AWC
capture and its worktree were not modified.

## Timing and response behavior

Across the first four capture cycles, the resume audit returned seven Boston
points, eight Seattle points, and eight Los Angeles points including overlap.
Every returned point had raw status `incomplete`. None had a non-null index
value, contributor count, or `receipt_basis`. Member rows carried station IDs,
source, temperature, receipt time, and code; all observed code values were
`pending`. The meaning of these status/code values remains unresolved, and this
nighttime sample does not establish daytime behavior.

The current Kalshi endpoint documentation says failed-quorum minutes have no
value and are never returned as points, but these live responses did return
`incomplete` points without an index value. The documented response schema
types `status` and member `code` as strings and provides no value enumeration.
This is an observed documentation/payload contract discrepancy; do not assume
that `incomplete` means quorum failure or that `pending` means a particular QC
state. Preserve the raw records and resolve the contract before relying on
status-filtered features. [Get Weather Index documentation](https://docs.kalshi.com/api-reference/live-data/get-weather-index)

### Longer live nighttime checkpoint (2026-10-29T05:34:18Z)

The collector remained active. An independent audit of the append-only ledger,
manifest, config, producer identities, and every referenced response body
covered 26 cycles: 81 accepted requests and 81 verified responses, represented
by 78 unique objects (150,626 bytes). All object hashes, sizes, ledger
summaries, and manifest totals matched; there were no unreferenced objects or
audit errors (`PASS`).

The 26 index requests per city returned 69 Greater Boston points, 69 Puget
Sound points, and 72 LA Coastal points, including the API's overlapping
timestamps. Every point still had raw status `incomplete`; none had a non-null
`v`, `contributors`, or `receipt_basis`. The `stations` field was populated
for every point. All member codes remained `pending`; `station_id`, `source`,
`temp_f`, and `received_at_ms` were present, while `obs_time_ms` and
`primary_code` were absent. This extends the earlier four-cycle nighttime
finding but does not resolve the documented status/code discrepancy or
establish daytime usability.

Across the audited member rows, the difference between source
`received_at_ms` and local full-response receipt ranged from 15.621 to 163.381
seconds, with city medians of 85.171–87.929 seconds. This compares two clocks
in these responses; it is not evidence of first public availability. The
versioned audit is
[CAPTURE_INTEGRITY_CYCLE26_20261029T0534Z.json](CAPTURE_INTEGRITY_CYCLE26_20261029T0534Z.json),
SHA-256 `db26f688472da06185b6814b417592af83adf2fef9ca7e8854c8ce60c40850bb`.
Reproduce it with `python scripts/research/audit_kalshi_weather_index_station_blend_capture_v1.py data/raw/kalshi_weather_index_station_blend_feasibility_v1/capture --config configs/kalshi_weather_index_station_blend_feasibility_v1.json --report reports/research/kalshi_weather_index_station_blend_feasibility_v1/CAPTURE_INTEGRITY_CYCLE26_20261029T0534Z.json`.

In the four-cycle sample, station `received_at_ms` was present on all 110
observed member rows, while `obs_time_ms` and `primary_code` were absent. The
difference between member `received_at_ms` and local full-response-receipt time
ranged from about 26 to 150 seconds. This is a source-clock comparison only: it
does not prove the first time the index or underlying reading was publicly
available. Local response-receipt times are preserved separately. The raw
response also retains source-level point timestamps and all missing fields
verbatim.

### Continued live nighttime checkpoint (2026-10-29T05:47:56Z)

The independent ledger/object audit now covers 39 cycles, with 120 accepted
requests and 120 verified responses: 117 index requests plus three calibration
requests. The 117 unique index objects total 214,258 bytes. Config and producer
hashes match, the manifest remains `running`, and the audit reports zero errors.

The 39 requests per city returned 105 Greater Boston points, 107 LA Coastal
points, and 103 Puget Sound points. All 315 points had raw status `incomplete`;
none had a non-null `v`, `contributors`, or `receipt_basis`. Member codes were
still `pending`; station ID, source, temperature, and `received_at_ms` were
present, while `obs_time_ms` and `primary_code` were absent. Source-received to
local full-response receipt gaps ranged from 15.621 to 163.381 seconds, with
city medians of 86.163–88.399 seconds. These remain two-clock comparisons, not
first-public-availability measurements.

The integrity snapshot is
[CAPTURE_INTEGRITY_PROGRESS_20261029054755Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029054755Z.json),
SHA-256 `8842a763ab008656c70916aa07bd142796e986319d229ab4937ac2afb41b0b9d`.
Reproduce with `python scripts/research/audit_kalshi_weather_index_station_blend_capture_v1.py data/raw/kalshi_weather_index_station_blend_feasibility_v1/capture --config configs/kalshi_weather_index_station_blend_feasibility_v1.json --report reports/research/kalshi_weather_index_station_blend_feasibility_v1/CAPTURE_INTEGRITY_PROGRESS_20261029054755Z.json`.

### Continued live nighttime checkpoint (2026-10-29T05:51:07Z)

The independent ledger/object audit now covers 43 cycles and passed with zero
errors. It verified 132 accepted requests and response bodies (129 index
requests plus three calibration requests), 129 unique objects totaling 234,238
bytes, and 298 ledger events. Manifest status remains `running`; config and
producer hashes match the supplied identities.

The overlapping API responses contain 116 Greater Boston points, 119 LA Coastal
points, and 115 Puget Sound points. All 350 points have raw status `incomplete`
and none has a non-null `v`, `contributors`, or `receipt_basis`. Member rows
have 1,667 populated `station_id`, `source`, `code`, `temp_f`, and
`received_at_ms` values; `obs_time_ms` and `primary_code` remain absent. The
difference between member source-received time and local full-response receipt
ranges from 15.621 to 163.381 seconds. City medians are 88.486 seconds for
Boston, 90.449 for LA, and 87.032 for Puget Sound. These compare two clocks and
do not establish first public availability.

The snapshot is
[CAPTURE_INTEGRITY_PROGRESS_20261029055101Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029055101Z.json),
SHA-256 `5c51feacb6ff28f76027af4e0974c02f15a83a8f861357cbbab991b991436e764`.
Reproduce with `python scripts/research/audit_kalshi_weather_index_station_blend_capture_v1.py data/raw/kalshi_weather_index_station_blend_feasibility_v1/capture --config configs/kalshi_weather_index_station_blend_feasibility_v1.json --report reports/research/kalshi_weather_index_station_blend_feasibility_v1/CAPTURE_INTEGRITY_PROGRESS_20261029055101Z.json`.

### Filed contract cross-check: all three sampled cities

The October 1, 2026 CFTC filings for Greater Boston, Puget Sound, and Coastal
Los Angeles each specify Kalshi Weather Index Methodology 2.0, with initial
configurations `greater-boston-temperature-v1.0`,
`puget-sound-temperature-v1.0`, and `la-coastal-temperature-v1.0`. Each filing
defines a canonical observation as a numeric value with status `normal` or
`degraded`; status `unavailable` yields no canonical observation. Each also
defines numeric availability through quorum and uses a 300-second receipt
deadline. See the [Greater Boston filing](https://www.cftc.gov/filings/ptc/ptc10012630809.pdf),
[Puget Sound filing](https://www.cftc.gov/filings/ptc/ptc10012630780.pdf), and
[Coastal Los Angeles filing](https://www.cftc.gov/filings/ptc/ptc10012630844.pdf).

All captured city rows have status `incomplete` and no numeric `v`. That status
is absent from the three filed vocabularies, so the captured rows cannot be
validated as canonical observations from these fields. This does not establish
what `incomplete` means. These filings govern hourly Weather Index contracts;
they do not determine the settlement rules for the daily-high markets under
study.

## Daytime detailed-member checkpoint (capture cycle 236)

A daytime API response batch completed at 2026-10-29T20:36:24Z (16:36 EDT
Boston; 13:36 PDT Puget Sound and Los Angeles). All three city requests returned
HTTP 200 and were accepted by the collector. The exact raw object hashes matched
the append-only request ledger.

| City | Returned points | Member rows | Non-null `temp_f` | Raw status | Distinct member codes | Source label |
|---|---:|---:|---:|---|---|---|
| Greater Boston | 2 | 8 | 8 | `incomplete` (2/2) | `pending` | `hf_asos` |
| Puget Sound | 2 | 10 | 10 | `incomplete` (2/2) | `pending` | `hf_asos` |
| LA Coastal | 2 | 10 | 10 | `incomplete` (2/2) | `pending` | `hf_asos` |

Across the six points, the response point fields were only `stations`, `status`,
and `t`: no numeric city `v`, `contributors`, or `receipt_basis` was present.
All 28 returned member rows had `temp_f`, `station_id`, `source`, `code`, and
`received_at_ms`. `obs_time_ms` and `primary_code` were absent from every member
row, despite both appearing in the current API response schema. The current API
description calls detailed readings a pre-incorporation member breakdown and
lists these station fields, but it does not define the live `pending` code. See
the [official Get Weather Index schema](https://docs.kalshi.com/api-reference/live-data/get-weather-index).

| City | Response bytes | Raw object SHA-256 |
|---|---:|---|
| Greater Boston | 1,067 | `5a533beba2bbc0de6fbe4c552f2794c917b6a9b52554ddc4a471f9674fc5366f` |
| Puget Sound | 1,279 | `3512bbacd24bfa3c7ff4fa69c4c067bba873ebc56bdbeba8dd9766fb3e814fff` |
| LA Coastal | 1,277 | `a6312894bc309455509a8fda7ad211279bec0383a053ad1af281ff07f4b83c19` |

The hash-bound summary is
[DAYLIGHT_MEMBER_CAPTURE_CYCLE236.json](DAYLIGHT_MEMBER_CAPTURE_CYCLE236.json),
SHA-256 `d0a3a85f54481d23a902bed2f3f30515a5cb9486b334069282cd5960ef274598`.
This is direct evidence that detailed member temperatures were returned in a
daytime sample; it does not validate the city index as a canonical observation
or establish model value. The point timestamp `t` and member
`received_at_ms` are retained, but observation time is not present. Until source
clock semantics are established, any future feature must use the local complete
response-receipt time as its conservative availability time and preserve the
reported source receipt separately.

### Later integrity and cadence checkpoints

The full capture audit at 2026-10-29T20:37Z passed with zero errors: 237 cycle
summaries, 724 index attempts, 712 verified response bodies, 704 unique objects
(1,138,518 bytes), and 15 retryable attempts. Across cities it found 1,890
returned points, all `incomplete`; no numeric city index value,
`contributors`, or `receipt_basis` was populated. It verified 8,853 member rows
with `temp_f`, `station_id`, `source`, `code`, and `received_at_ms`; all member
codes were `pending`. The member source-receipt to local-response differences
ranged from -0.289 to 163.381 seconds, including one source timestamp later
than the local response clock. These clocks are not interchangeable and do not
prove first-public availability. Audit:
[CAPTURE_INTEGRITY_PROGRESS_20261029T2037Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T2037Z.json),
SHA-256 `4573229382baa652e247d3953641a7e05c08c2802131431eae20f282a01d5155`.

A separate ledger cadence audit through cycle 239 found seven gaps greater than
90 seconds between cycle starts, with the largest gap 19,218 seconds (5 h 20 m
18 s). The cause is not established. Thus the integrity pass proves the
captured objects are internally consistent; it does not prove continuous
minute-by-minute coverage. See
[CAPTURE_CADENCE_AUDIT_20261029T2039Z.json](CAPTURE_CADENCE_AUDIT_20261029T2039Z.json),
SHA-256 `70bbfba457e12404c9b0badc3e237cfdededfda82d15f5d8e015c4e431d43ab0`.

### 21:05Z integrity and cadence checkpoint

The follow-on capture integrity audit at 2026-10-29T21:05:47Z passed with no
errors through cycle 256: 783 index request attempts, 769 verified responses,
761 unique response objects (1,206,950 bytes), and 17 retryable attempts. The
three cities returned 2,003 points; every point remained `incomplete` with no
non-null index scalar, contributors, or receipt basis. The capture contained
9,381 member rows, all with `pending` codes; no `obs_time_ms` or `primary_code`
was added. Reported source-receipt to local-response lag remained -0.289 to
163.381 seconds. See
[CAPTURE_INTEGRITY_PROGRESS_20261029T2105Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T2105Z.json),
SHA-256 `803c3d71d447985ad7aed3dd4a1897535d649e40c1e88be9f5241ef896b98c10`.

A matching ledger snapshot through cycle 256 found eight start-time gaps over
90 seconds (largest 19,218 seconds, 5 h 20 m 18 s). It adds a 586-second gap
between cycles 252 and 253 (20:52:24Z to 21:02:10Z); the cause is unknown.
See
[CAPTURE_CADENCE_AUDIT_20261029T2105Z.json](CAPTURE_CADENCE_AUDIT_20261029T2105Z.json),
SHA-256 `9f50dc1cec94880f8e8885eb56cfc8f8e3fbe7a42c87d92b0f8e5536e2eef0ea`.
This extends the earlier 20:37Z integrity and 20:39Z cadence checkpoints;
it does not imply continuous coverage.

### 21:20Z integrity and cadence checkpoint

The follow-on integrity audit at 2026-10-29T21:20:34Z passed with no errors
through cycle 264: 807 index request attempts, 793 verified responses, 785
unique response objects (1,241,433 bytes). The cities returned 2,062 points;
every point remained `incomplete` with no scalar value, contributors, or
receipt basis. The capture contained 9,651 member rows, all `pending`; no
`obs_time_ms` or `primary_code` was added. Source-receipt to local-response
lag remained -0.289 to 163.381 seconds. See
[CAPTURE_INTEGRITY_PROGRESS_20261029T2120Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T2120Z.json),
SHA-256 `5fb0a345714f5b5fdbc7f4f5fde9dcdc886293e88ff68e00233aabe5f1e12085`.

A ledger snapshot matched cycle 264 and found nine start-time gaps over 90
seconds (largest 19,218 seconds, 5 h 20 m 18 s). It records a 458-second gap
from cycle 259 to 260 (21:08:10.983Z to 21:15:48.586Z), in addition to the
previously reported 586-second gap. The cause is unknown. See
[CAPTURE_CADENCE_AUDIT_20261029T2120Z.json](CAPTURE_CADENCE_AUDIT_20261029T2120Z.json),
SHA-256 `176ef48483680087d91d3152b72cebda6e8376a29c26c14e4e958d5d8d495e48`.
This checkpoint does not imply continuous coverage.
### 21:25Z integrity and cadence checkpoint

The integrity audit at 2026-10-29T21:24:55Z passed with no errors through
cycle 269: 822 index request attempts, 808 verified responses, and 800 unique
response objects (1,264,228 bytes). The cities returned 2,100 points; every
point remained `incomplete` with no scalar value, contributors, or receipt
basis. The capture contained 9,831 member rows, all `pending`; no `obs_time_ms`
or `primary_code` was added. Source-receipt to local-response lag remained
-0.289 to 163.381 seconds. See
[CAPTURE_INTEGRITY_PROGRESS_20261029T2124Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T2124Z.json),
SHA-256 `f2a3e2acd1cb4e27e0a6f1161881e3a67c84ec071af33f9e0876d778f1ddc030`.

A ledger snapshot through cycle 269 found the same nine start-time gaps over
90 seconds as the cycle-264 snapshot; no new threshold gap was added. The
largest gap remains 19,218 seconds (5 h 20 m 18 s). The latest observed cycle
started at 21:24:48.591Z and finished at 21:24:49.011Z. Gap causes remain
unknown. See
[CAPTURE_CADENCE_AUDIT_20261029T2124Z.json](CAPTURE_CADENCE_AUDIT_20261029T2124Z.json),
SHA-256 `3da5badea43e3746a0eb8d86e46c05d74ea8e2c5f58791596523dc4e127ab142`.
This checkpoint does not imply continuous coverage or support a model score.

### AWC cross-source evidence gate

A row-level Weather Index/AWC comparison remains **deferred**. The active task
#5 checkout is at `ec4b608`; its live `data/external/aviation_neighbor_metar_v1/`
poll ledger and response snapshots are ignored by `.gitignore` and are not part
of that commit. In board reply #379, the task #5 owner also confirmed there is
no hash-bound AWC observation paired with the 28 Weather Index member rows.
The committed station graph establishes station identity coverage only; it does
not establish paired response identity or availability.

A preliminary scratch comparison was made against local ignored AWC files, then
discarded after this evidence gate was checked. No row-level values, parity
counts, or incremental-coverage claims from it are admitted here. To reopen the
comparison, first obtain committed AWC poll/response identity with
`obsTime`/`reportTime`/source receipt/first local capture, then bind it to the
exact Weather Index raw hashes and resolve the provisional `1M` station mapping
and member observation semantics. Any subsequent feature score needs its own
frozen registration. The gate record is
[AWC_OVERLAP_EVIDENCE_GATE_20261029T2051Z.json](AWC_OVERLAP_EVIDENCE_GATE_20261029T2051Z.json),
SHA-256 `320c3422e6c27c4a41954481e89bf8d50f8ec84ce009f89fe9e778201dcab057`.

## Verdict and next gate

Public access, calibration retrieval, raw identity capture, restart behavior,
and the resumed integrity audit passed. Constituent coverage suggests a
plausible mechanism for additional spatial information, particularly in Boston
and Seattle. Across the captured day and night samples through cycle 269,
no city index scalar is populated. Every returned point remains incomplete;
member codes remain pending and member observation time is absent.
The discrepancy between endpoint documentation, returned point/status
behavior, and the three filed status vocabularies adds a source-contract issue.
Source usability is therefore **inconclusive**; no model ablation is
authorized by this result.

Keep the bounded prospective capture running, but treat the nine observed
start-time gaps as uncovered intervals; the integrity pass does not recover
missing prospective receipts. Continue checking whether accepted city-index
values and statuses appear across additional daytime windows.

Compare exact member-station identities and timestamped readings with the
active task #5 AWC feed only from committed, identity-bound evidence; do not
change or score task #5's frozen feature plan. Keep city-index modeling stopped.
A separate member-temperature feature remains a hypothesis until its
observation/receipt semantics, quality codes, and incremental station coverage
are bound. It needs its own frozen registration before any score, and the daily-
high settlement/source gate still applies.

## Reproduction

- Collector: scripts/research/collect_kalshi_weather_index_station_blend_feasibility_v1.py
- Integrity audit: scripts/research/audit_kalshi_weather_index_station_blend_capture_v1.py
- Config SHA-256: a3f2aea6f6945834bf6cd58f53d687e902d49f97fa311feabbebbe31b02904cb
- Producer SHA-256 versions: 06b6ccea1e25083c94ac00155706a4686e63f2a5addae840609f15767a39d54b, ca097e378785bf39f980946e5aab12b3f3b3ea985036ec10fe2474a3812e3bb2
- Startup audit: reports/research/kalshi_weather_index_station_blend_feasibility_v1/CAPTURE_INTEGRITY_STARTUP.json
- Resume audit: reports/research/kalshi_weather_index_station_blend_feasibility_v1/CAPTURE_INTEGRITY_RESUME.json

## 02:31Z integrity and capture-host continuity checkpoint (2026-10-30)

The independent integrity audit at 2026-10-30T02:31:32Z passed through cycle 331 with zero errors: 1,017 index request attempts, 991 verified responses, and 970 unique response objects (1,503,348 bytes). Across the overlapping responses, Boston returned 844 points, LA Coastal 847, and Puget Sound 807 (2,498 total). Every point remains `incomplete`; `stations` is the only non-null city-point field. The 11,707 detailed member rows have temperatures and `received_at_ms`, but all member codes remain `pending`. Neither `obs_time_ms` nor `primary_code` has any non-null value. The source-received-to-local-response lag spans -0.289 to 163.381 seconds; it compares two clocks and does not establish first-public availability.

The snapshot is [CAPTURE_INTEGRITY_PROGRESS_20261030T0231Z.json](CAPTURE_INTEGRITY_PROGRESS_20261030T0231Z.json), SHA-256 `fc85ec97607e4e7361bb50ddf290f7dd5a79f700e2e852822fb109c57ce997d6`.

The cadence snapshot tied to the same event-ledger prefix has ten cycle-start gaps over 90 seconds: two startup/checkpoint restarts, seven intervals that align with Windows Modern Standby and disconnected standby networking, and one unresolved interval (cycles 101-102, 12:08:14.798Z-14:32:32.990Z). The largest is 19,218.358 seconds (cycles 100-101). These matches explain local polling interruptions only; they do not establish Kalshi availability, upstream outages, or first-public time. Treat every interval as an uncovered local-receipt interval and do not use later retrieval to certify decision-time availability.

The cadence and host-event mapping is [CAPTURE_CADENCE_HOST_CONTINUITY_20261030T0231Z.json](CAPTURE_CADENCE_HOST_CONTINUITY_20261030T0231Z.json), SHA-256 `8d20f740c11a5c7407bf4f8adcb370a56637371177e919995af02b65f3e607a5`; it binds to 2,333 ledger events through cycle 331 (SHA-256 `e23621fff64102aea2c3291514ab8d82057d41e0563f2e8fe8e9476c417bc3e5`).

This extends and supersedes the cycle-269 checkpoint above. Source usability remains inconclusive: no canonical city-index scalar appeared, while member temperatures still lack interpretable quality and observation-time fields. The AWC parity and station-identity gate remains closed. No labels, settlement values, market prices, or model scores were used.

## 15:04Z integrity and 15:06Z cadence continuation (2026-10-30)

The independent integrity audit at `2026-10-30T15:04:37Z` passed through cycle 546: 1,639 responses verified, 1,613 unique response objects / 2,326,725 bytes, and zero integrity errors. The request ledger retained 31 retryable attempts. Across three cities, 3,866 returned points all remain `incomplete`; `stations` remains the only non-null city-point field. The 18,119 detailed member rows carry `temp_f`, `received_at_ms`, `source`, `station_id`, and `code`, but every member code is still `pending`; neither `obs_time_ms` nor `primary_code` is present. The source `received_at_ms` minus local response-receipt comparison ranges from -0.289 to 163.381 seconds and does not define observation time or first-public availability.

The snapshot is [CAPTURE_INTEGRITY_PROGRESS_20261030T1504Z.json](CAPTURE_INTEGRITY_PROGRESS_20261030T1504Z.json), SHA-256 `F463F4DEE635A48951F9AF4B1DAB2DF3E89F7F85C44EFB667393DA5C5815FD45`.

A cadence comparison of completed cycle-summary events through cycle 549 at `2026-10-30T15:06:40.394Z` finds 12 cycle-start gaps over 90 seconds, up from ten through cycle 331. The two new gaps are 16,369.487 seconds from cycle 497 to 498 (`05:17:06.240Z` to `09:49:55.727Z`) and 16,004.208 seconds from cycle 498 to 499 (`09:49:55.727Z` to `14:16:39.935Z`). These windows nearly match the task #26 GOES-18 polling gaps: `05:16:52.201Z`–`09:50:00.446Z` and `09:50:00.446Z`–`14:16:49.663Z`. The boundary differences are under 14 seconds. This cross-capture timing is consistent with a shared local interruption, but does not identify its cause or establish a Kalshi/NOAA outage or availability time.

The cadence delta is [CAPTURE_CADENCE_DELTA_20261030T1505Z.json](CAPTURE_CADENCE_DELTA_20261030T1505Z.json), SHA-256 `F337BB0DAF8D84E7BC547448F0637DABF8A71A5023A971DE19C88978EB4A0765`. It records the event-ledger prefix through cycle 549 (5,224,956 bytes; SHA-256 `2449DA830066206E3EB714E4086AC5825FDFDE6597B4969DA27B9324AE056A65`) and binds the GOES-18 continuity comparison to task #26 commit `26ce777` and its audit hash.

The live daytime snapshot still supplies no interpretable city-index scalar or accepted station observation. The AWC parity/station-identity and settlement/event-producer gates remain closed. No labels, settlements, market prices, model scores, or trades were used.
