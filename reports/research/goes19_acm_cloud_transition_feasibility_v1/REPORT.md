# GOES-19 ABI Cloud-State Transition Feasibility V1

Date: 2026-10-28; source-capture update: 2026-10-29; Researcher: Researcher 2
Board task: #16 (goes19-acm-cloud-transition-feasibility-v1)  
Branch base: 392209f8e69b4a2e01093180af1d79dc76b13c3c

## Question

Can point-in-time GOES-19 ABI Clear Sky Mask (CSM) observations supply a distinct, timely cloud-clearing signal for updating the remaining-day high-temperature forecast beyond frozen C1?

This began as a source-feasibility audit. On 2026-10-29, one real-file parser check and a 14-object live collector smoke were completed, and the bounded prospective capture was started. No historical model score was computed, and no market edge is claimed.

## Finding

The CSM is a plausible, distinct input family worth a tightly scoped feasibility and prospective-capture check. NOAA documents per-pixel cloud probability, a four-level cloud class, and a data-quality flag. Candidate features could summarize the latest quality-accepted cloud probability near the settlement station and its recent change. The physical hypothesis is that observed cloud clearing or thickening can update expected remaining solar heating when cloud evolution differs from the weather model forecast.

This finding does not establish that the fields add forecast skill. It does not set the final pixel window, feature formula, station/date scope, score, or market decision rule; those require source inspection and a frozen protocol.

## Official source checks

- NOAA/NCEI lists GOES-19 Clear Sky Mask as public from 2024-10-01 and links both Beta and Provisional documentation. The product table lists 288 CONUS scans per day per satellite for ABI modes 3, 4, and 6 (nominally five-minute cadence). [NCEI GOES-R ABI/GLM product catalog](https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm)
- The GOES-19 CSM release note describes a four-level mask (clear, probably clear, probably cloudy, cloudy), cloud probability, and a quality flag. It defines DQF 0 as good, 1 as bad, 2 as invalid space view, and 6 as degraded because of focal-plane temperature or missing-channel conditions. The note records that a GOES-19 Planck-coefficient issue affecting the radiative-transfer calculation was resolved on 2024-10-23, while a CSM lookup-table update was planned after provisional status. The actual served product version and current DQF behavior still need to be checked in sample files. [GOES-19 CSM Beta release note](https://www.ncei.noaa.gov/sites/default/files/2024-12/GOES-19_ABI_L2_CSM_Beta_ReadMe.pdf)
- NOAA’s algorithm description says the mask uses spectral, spatial, and temporal tests on ABI observations. This supports testing observed cloud-state change as a separate mechanism, while leaving forecast value unproven. [NOAA STAR Clear Sky Mask description](https://www.star.nesdis.noaa.gov/goesr/product_cp_clearskymask.php)
- I deprioritized GOES-19 Downward Shortwave Radiation (DSR) for this first candidate. Its release note says the GOES-19 DSR/RSR/PAR files were Full Disk only every 10 minutes, without CONUS or mesoscale files, and lists known issues including GOES-16-derived reflectance-to-albedo coefficients, occasionally incorrect retrieval-quality percentages, and resets to the clear-sky albedo time series that can affect retrieval quality. These limitations make CSM the cleaner first source to inspect, not a validated substitute for surface irradiance. [GOES-19 DSR Beta release note](https://www.ncei.noaa.gov/sites/default/files/2024-12/GOES-19_ABI_L2_SW_Radiation_Beta_ReadMe.pdf)

## Real-file and collector smoke (2026-10-29)

- A public NOAA NODD object was downloaded and parsed: `OR_ABI-L2-ACMC-M6_G19_s20263010001171_e20263010003545_c20263010004288.nc`. It is 5,206,010 bytes, SHA-256 `27504009B06B288C8DA31FE15970666D4525F020E7D42E173F3CFA0B09E44299`; its scan interval is 00:01:17.1–00:03:54.5Z on 2026-10-28, and the file reports product version `v02r01`, G19, CONUS, 2.0 km at nadir, and `production_data_source=Realtime`.
- The file contains `ACM`, `BCM`, `Cloud_Probabilities`, and `DQF` on a 1500×2500 grid. The sampled 5×5 KDEN neighborhood had DQF 0 and no probability fill; the full file had all four ACM classes, DQF 0 throughout, and 98.742% non-fill probability entries. Packed cloud probabilities use scale factor 1.5261×10⁻⁵ and fill value 65535. `netCDF4` automatic masking can interpret packed `valid_range` before scaling; any feature decoder must test this explicitly. The collector validates container/product metadata, while spatial extraction and probability decoding remain future work.
- A CF-geostationary/pyproj mapping check used the airport coordinates already held in the station panel configs (KLAX uses the repository's `CORE_CITIES` catalog). Each nearest-pixel center was within 2.9 km of its station. In this one scan, every station's diagnostic 5×5 crop had 25/25 pixels with DQF 0, ACM 0–3, and non-fill cloud probability:

  | Station | Pixel y | Pixel x | Station-to-center distance | Joint-good pixels |
  |---|---:|---:|---:|---:|
  | KATL | 595 | 1390 | 1.220 km | 25/25 |
  | KAUS | 758 | 789 | 1.197 km | 25/25 |
  | KBOS | 260 | 1965 | 0.541 km | 25/25 |
  | KDEN | 381 | 674 | 1.339 km | 25/25 |
  | KLAX | 644 | 125 | 0.922 km | 25/25 |
  | KMSY | 756 | 1106 | 0.898 km | 25/25 |
  | KPHX | 648 | 309 | 1.036 km | 25/25 |
  | KSEA | 171 | 377 | 2.883 km | 25/25 |

  These counts establish only sample-scan coverage. The 5×5 crop is a diagnostic, not a selected or frozen feature window; multi-date coverage and station-window sensitivity remain open. Exact coordinates, grid mapping, crop bounds, and source hash are recorded in [STATION_PIXEL_SMOKE.json](STATION_PIXEL_SMOKE.json) (SHA-256 `a60d880fb9db40601e682d338dda20a8307c88c236334accb5178842857160f0`).
- The collector's bounded live smoke retrieved and validated 14 real objects (70,606,193 bytes) from the public production bucket. It recorded completed local GET times from 2026-10-29T04:20:26.354Z through 04:20:29.665Z. All 14 passed S3 size/ETag checks, G19/CONUS/Realtime NetCDF identity checks, required-variable/dimension checks, and SHA-256 verification; no retryable or terminal failures were recorded. A separate resume poll at 04:23Z retained the same 14 accepted objects and byte total without another download; all 14 raw files were re-hashed and re-opened with the NetCDF validator. The raw files remain under ignored `data/raw/goes19_acm_collector_smoke_v1/`; per-object provenance is preserved in [REAL_SOURCE_SMOKE_INVENTORY.json](REAL_SOURCE_SMOKE_INVENTORY.json) (SHA-256 `ce39efd4097e6f6e81a3e0d89f9ce41b71f37a6e62d8e5ae63da377a56af0b15`).
- The inventory records both S3 `LastModified` and the local completed GET receipt. `LastModified` is not treated as first availability; the conservative time at which this process possessed a file is its local receipt. The generic NetCDF `license` attribute says access is restricted, but this object is `Realtime` data in NOAA's public NODD bucket; NOAA's Open Data Registry describes the GOES bucket as publicly accessible and usable without an AWS account. Capture is limited to that public production bucket, not pre-operational/test data. [NOAA Open Data Registry](https://registry.opendata.aws/noaa-goes/)

## Prospective capture design

- The collector is `scripts/research/collect_goes19_acm_csm_capture_v1.py`. Its raw evidence uses an append-only JSONL ledger; each accepted file is written atomically and checked against listing size, ETag, product identity, and SHA-256. It stores scan, creation, S3 modification, first local listing, request-start, and completed local GET times separately. Retries preserve `missing`, `retryable`, and `terminal` states. Restart logic re-lists from the last successful hourly listing with an overlap, and one process lock protects the output directory.
- The bounded plan covers 14 fixed-LST event dates, 2026-10-30 through 2026-11-12, for the eight benchmark stations. The union of their settlement windows is 2026-10-30T05:00Z through 2026-11-13T08:00Z (339 hours). The collector begins ahead of that event window, polls every 60 seconds, retains one preceding hour for context, and stops ten minutes after the end boundary. Its raw-byte cap is 26,000,000,000 bytes. The observed 286-object sample day totaled 1,422,486,736 bytes; the cap leaves headroom over the roughly 23.3 GB estimate for this 15.16-day union window.
- This is an evidence-capture plan, not a frozen feature/evaluation protocol. It does not authorize scoring. The exact settlement-label/source gate in task #12 remains unresolved, and retrospective source timestamps do not establish first availability.

### Capture startup audit (through 2026-10-29T04:30:09Z)

The live capture uses raw output at `data/raw/goes19_acm_cloud_transition_v1/`. Its manifest fixes the capture window to 2026-10-29T04:24:45Z through 2026-11-13T08:00:00Z, with a 60-second poll and 26,000,000,000-byte cap. By the 04:30:09Z poll, 13 objects totaling 65,631,481 bytes were accepted, with zero retryable/missing and zero terminal objects. The 13 scan starts run from 03:26:17.2Z through 04:26:17.2Z at exact 300-second intervals. Across those scans, all eight diagnostic airport crops had 325/325 joint-good pixels each. The latest object was retrieved 74.503 seconds after scan end; this is one observed local receipt lag, not a claim about first public availability. The first 12 files were recent archive objects caught during startup, and their local GET times are the first times this collector can prove it possessed them. Later manifest and ledger updates confirm that the capture continued advancing beyond this startup checkpoint. Per-object identity, hashes, receipt times, cadence, and crop counts are recorded in [CAPTURE_STARTUP_COVERAGE.json](CAPTURE_STARTUP_COVERAGE.json) (SHA-256 `ba631fcd26f7349ce62593c3158f03b74c860971f9743b17b19daddaa2142dbd`).

### Independent capture-integrity checkpoint (as of 2026-10-29T04:41:18Z)

A separate standard-library audit re-read the live ledger and manifest, then recomputed SHA-256 and byte size for every materialized object. At this checkpoint, all 15 accepted objects (75,754,391 bytes) matched the ledger and manifest; all 15 raw files matched their recorded sizes and hashes; there were no duplicate accepted keys, extra or missing materialized objects, or unresolved missing/retryable/terminal records. All 14 observed scan-start intervals were exactly 300 seconds. The three scans whose start time was after collector launch were received locally 74.503, 78.724, and 82.970 seconds after their scan-end times. These are this collector's receipt lags, not global first-availability measurements. The collector remained active at this checkpoint; this does not establish feature coverage over the planned event dates or predictive value. Reproduce it with `scripts/research/audit_goes19_acm_capture_integrity_v1.py`. The snapshot is [CAPTURE_INTEGRITY_STARTUP.json](CAPTURE_INTEGRITY_STARTUP.json), SHA-256 `cc47d58d5ff5f58a3ac4c5400b294e4348b79c5607d29bb7a1993bae6564350`.

An additional independent snapshot at 2026-10-29T05:16:51.223Z verified all
22 then-accepted objects (111,287,528 bytes) by size and SHA-256, with 22
materialized files, 21 exact 300-second intervals, and zero unresolved
missing/retryable/terminal objects. Ten scans began after the capture launch;
their local GET receipts followed scan end by 49.775–106.330 seconds. This is a
collector-specific receipt-lag range, not proof of first public availability.
The snapshot is [CAPTURE_INTEGRITY_PROGRESS_20261029T051651Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T051651Z.json),
SHA-256 `c7921744c790de36640e6e3759296748ca57f11963808168c75456f6ee4fa7c8`.

### Multi-scan airport-window quality audit (as of 2026-10-29T05:20:28Z)

A new reproducible audit rehashed and parsed all 23 accepted capture objects
(111,287,528 bytes) against the append-only ledger. All objects matched their
recorded byte counts and SHA-256 values. The 22 adjacent scan-start intervals
were all exactly 300 seconds, from 03:26:17.2Z through 05:16:17.2Z. Across the
diagnostic 5×5 windows at all eight frozen airport pixels, every sampled cell
was DQF 0, had ACM class 0–3, and had a non-fill cloud-probability value:
575/575 joint-good pixels per station (23 scans × 25 pixels). All four ACM
classes appeared across the station set, so the categorical source is not
constant in this short sample. These results establish quality and short-window
availability only; they do not establish an appropriate feature footprint,
first-public availability, forecast skill, or market value.

The coverage audit reuses the station coordinates and expected nearest-pixel
indices in [STATION_PIXEL_SMOKE.json](STATION_PIXEL_SMOKE.json), whose SHA-256
is bound in the output as
`a60d880fb9db40601e682d338dda20a8307c88c236334accb5178842857160f0`. It
recomputes each file's geostationary mapping and fails if an airport moves to a
different grid cell. Raw NetCDF auto-mask and auto-scale are disabled; the audit
counts DQF, ACM validity, and cloud-probability fill values directly. Reproduce
with `python scripts/research/audit_goes19_acm_station_coverage_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --station-geometry reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_PIXEL_SMOKE.json --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_STATION_COVERAGE_20261029T052028Z.json`.
The snapshot is [CAPTURE_STATION_COVERAGE_20261029T052028Z.json](CAPTURE_STATION_COVERAGE_20261029T052028Z.json), SHA-256
`cf4a3d0dd2136d69eb5a0e1bdbecda7a8952ca7e74669dda77e897969ff376c4`.

### Multi-scale diagnostic-window check (as of 2026-10-29T05:24:30Z)

To measure whether the quality result depended on the narrowest crop, the same
23 objects were re-audited at 5×5, 11×11, and 21×21 pixels. All three windows
had 100% joint-good coverage at every station in every scan: respectively
25/25, 121/121, and 441/441 pixels per station-scan. Every cell had DQF 0, a
valid ACM class, and a non-fill cloud-probability value. This gives room to
compare local and broader cloud context in a future frozen protocol; it does
not establish which footprint is physically best or predictive. The output is
[CAPTURE_STATION_COVERAGE_MULTI_20261029T0524Z.json](CAPTURE_STATION_COVERAGE_MULTI_20261029T0524Z.json),
SHA-256 `530f58bd0a0afe1982244619902a15cec052387f656ed5487c58199c4505eaed`.
Reproduce it with `python scripts/research/audit_goes19_acm_station_coverage_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --station-geometry reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_PIXEL_SMOKE.json --window-sizes 5 11 21 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_STATION_COVERAGE_MULTI_20261029T0524Z.json`.
The audit CLI accepts multiple positive odd widths and requires the 5×5
reference window. Its focused suite now has eight passing tests.

### Decoded probability and exact 15-minute source changes (as of 2026-10-29T05:28:30Z)

I extended the same read-only audit to decode the packed `Cloud_Probabilities`
values manually using each file's `scale_factor` and `add_offset`, with NetCDF
auto-mask/scale disabled. The audit fails if a non-fill value decodes outside
[0, 1]. It rehashed and parsed all 24 accepted objects (121,501,378 bytes),
covering 03:26:17.2Z–05:21:17.2Z with 23 exact five-minute intervals. Every
5×5, 11×11, and 21×21 diagnostic window remained 100% joint-good. Each station
has 21 exact scan-start pairs separated by 15 minutes. The table gives the
mean absolute change in the station-window mean probability; values are
descriptive source diagnostics from this short nighttime sample:

| Station | 5×5 | 21×21 |
|---|---:|---:|
| KATL | 0.004 | 0.021 |
| KAUS | 0.068 | 0.053 |
| KBOS | 0.106 | 0.076 |
| KDEN | 0.136 | 0.072 |
| KLAX | 0.011 | 0.012 |
| KMSY | 0.004 | 0.003 |
| KPHX | 0.012 | 0.008 |
| KSEA | 0.082 | 0.052 |

Wider-window changes are mixed: the mean absolute change is smaller for five
stations, slightly larger for KATL, and nearly unchanged for KLAX. The largest
observed 5×5 absolute 15-minute changes were 0.537 at KDEN, 0.421 at KSEA, and
0.417 at KBOS. This shows short-sample spatial and temporal variation; it does
not identify a useful footprint or forecast information. Each pair records
both completed local GET receipts and their maximum as `local_pair_available_at_utc`;
that is when this collector had both objects, not evidence of first public
availability. The 12 scans beginning at or after the 04:24:45Z collector
launch were received 49.775–106.330 seconds after scan end (median 80.847
seconds). These are this collector's completed-GET lags; they do not establish
when an object first became publicly available. No feature was selected and no
score or market data were used.

The versioned output is
[CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029052825.json](CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029052825.json),
SHA-256 `31cb398ffb7f16a5c0c1198fdbc557b0ff1570aba5c4d42cafd93817878e90ee`.
Reproduce it with `python scripts/research/audit_goes19_acm_station_coverage_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --station-geometry reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_PIXEL_SMOKE.json --window-sizes 5 11 21 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029052825.json`.

### Extended live nighttime source checkpoint (as of 2026-10-29T05:53:58Z)

The independent capture-integrity audit verified all 29 accepted objects and
all 29 materialized files (147,191,524 bytes) against recorded sizes and
SHA-256 values. There are 28 exact five-minute scan-start intervals from
03:26:17.2Z through 05:46:17.2Z, with no unresolved missing, retryable, or
terminal objects. Seventeen scan starts were at or after collector launch;
local full-GET receipts followed scan end by 49.775–106.330 seconds (median
78.724 seconds). This measures this collector's receipt timing and does not
establish first public availability.

I rehashed and decoded the same 29 objects with packed probability
auto-scaling disabled. At each of the eight airports, all 29 scans had 100%
joint-good pixels in each diagnostic window: 25/25 for 5×5, 121/121 for 11×11,
and 441/441 for 21×21. Each station has 26 exact 15-minute scan-start pairs.
The table shows mean absolute changes in the window-mean cloud probability;
these are descriptive measurements from a short nighttime sample, not feature
or forecast results.

| Station | 5×5 | 21×21 |
|---|---:|---:|
| KATL | 0.004 | 0.022 |
| KAUS | 0.055 | 0.043 |
| KBOS | 0.090 | 0.070 |
| KDEN | 0.111 | 0.059 |
| KLAX | 0.009 | 0.010 |
| KMSY | 0.004 | 0.003 |
| KPHX | 0.022 | 0.013 |
| KSEA | 0.066 | 0.047 |

The raw sample spans 03:26:17.2Z–05:46:17.2Z and is still nighttime at all
study stations. It therefore checks source coverage and temporal variation;
it does not test the expected daylight-heating mechanism. No window was
selected, and no settlement labels, market prices, score, or trading claim was
used.

The capture integrity snapshot is
[CAPTURE_INTEGRITY_PROGRESS_20261029T055330Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T055330Z.json),
SHA-256 `a55ef77ee06cd6e05ebbf1339c759920b47ba65d41dbdda044536dac9270bbd1`.
The coverage and dynamics snapshot is
[CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029055330.json](CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029055330.json),
SHA-256 `2c6ede87db5830ce5c533dfb53b0d13ee0dc833087b721a20d4a6dc10336a04b`.
Reproduce the capture audit with `python scripts/research/audit_goes19_acm_capture_integrity_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_INTEGRITY_PROGRESS_20261029T055330Z.json`, and the multi-scale audit with `python scripts/research/audit_goes19_acm_station_coverage_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --station-geometry reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_PIXEL_SMOKE.json --window-sizes 5 11 21 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029055330.json`.

### Extended daytime source checkpoint (as of 2026-10-29T21:34:03Z)

The independent integrity snapshot at 21:30:58Z verified 169 accepted and
materialized objects (811,128,000 bytes); every size and SHA-256 check passed,
with zero unresolved missing, retryable, or terminal objects. The ledger snapshot
SHA-256 is `a780691896d67c406195ed457aa564c8e5b55720d04cf1fe030b2041fc833be9`.
The integrity artifact is
[CAPTURE_INTEGRITY_PROGRESS_20261029T2130Z.json](CAPTURE_INTEGRITY_PROGRESS_20261029T2130Z.json),
SHA-256 `2026496f3ad7b147bf539d0fdc8474b2e5b2a082824c6e5f37e95a97f19b540f`.

The matching station-crop audit parsed all 169 objects. Across all eight
stations, every scan had 100% joint-good pixels for each diagnostic window
(5x5, 11x11, and 21x21); the pixel windows had no DQF or probability-fill
failures. Using the existing panel builder's `_solar_elevation` function at
scan midpoint, 75–118 scans per station had elevation above zero:

| Station | Sun above horizon | Sun at/below horizon |
|---|---:|---:|
| KATL | 110 | 59 |
| KAUS | 101 | 68 |
| KBOS | 118 | 51 |
| KDEN | 92 | 77 |
| KLAX | 83 | 86 |
| KMSY | 107 | 62 |
| KPHX | 88 | 81 |
| KSEA | 75 | 94 |

This is a source-coverage classification only; it does not select a window or
establish feature or forecast value. Scan-start intervals were 166 x 300 s and
one 299 s, with one 14,700 s gap from 06:56:17Z to 11:01:17Z.

For the 157 scan starts at or after collector launch, first local listing lag
from scan end had median 1,136.238 s, p90 8,627.980 s, and maximum 19,167.539 s.
Completed GET followed first local listing by 0.270–13.662 s (median 1.392 s).
The largest-lag object ended at 06:48:54.6Z, was first listed locally at
12:08:22.139Z, and carries S3 Last-Modified 06:49:32Z. This identifies a late
local capture of an older object; neither S3 Last-Modified nor first local
listing is claimed as first public availability. Future feature timing must
use the recorded local completed-GET receipt.

This snapshot covers October 29, before the registered October 30–November 12
fixed-LST event windows begin. It confirms daylight pixel coverage in the
pre-event sample but does not establish continuity or timely receipt throughout
the target windows. No feature was frozen or scored; labels and market prices
were not read. The coverage artifact is
[CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029T2130Z.json](CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261029T2130Z.json),
SHA-256 `fdfdb321d1877dae00ee2dc827ec853db6bd7fe5015d734e0713c5fdc0dc03d0`.

### Pre-target capture timing update (latest manifest poll 2026-10-30T02:57:41Z)

The independent integrity audit as of 02:55:37Z verified 234 accepted and
materialized objects (1,126,338,233 bytes). Every object passed byte-size and
SHA-256 checks, with zero unresolved missing, retryable, or terminal records.
The manifest remained `running` at the 02:57:41Z poll with the same 234 objects
and byte count. The output lock is held, so I did not start a second collector.
Scan intervals include 231 × 300 s, one 299 s, and one 14,700 s gap. The
capture is still before the first registered fixed-LST target window, which
starts at 05:00Z; the latest scan in this snapshot started at 02:51:17Z.

The station-coverage/dynamics audit shortly after the integrity snapshot, as
of 02:51:51Z, verified and parsed 233 objects. Every scan at all eight stations
had 100% joint-good pixels for the diagnostic 5×5, 11×11, and 21×21 crops.
There were 220 exact 15-minute cloud-probability pairs per station. Mean
absolute 15-minute changes varied by station and window, establishing only
that the source contains changing readings; this does not establish forecast
information or select a feature.

For the 222 accepted scans whose start was at or after collector launch, the
ledger's first-local-listing time followed scan end by a median 2,120.696 s,
nearest-rank p90 10,839.295 s, and maximum 19,167.539 s; 168/222 exceeded 90 s.
The completed GET followed first local listing by a median 2.550 s (p90
16.130 s; maximum 29.005 s). These are this collector's local times, not
first-public availability. Most of the observed delay occurred before this
collector first listed the object, but this distribution alone does not
identify the cause. The poll-continuity audit below shows that multi-hour gaps
between successful local polls confound scan-to-listing lag. Scan time or S3
`LastModified` cannot be used to backdate feature availability. A later feature
join should preserve GOES scan end, completed local GET receipt, and scan age;
pair these with each NDFD issue's receipt and band interval, and compute
remaining daylight from the fixed-LST settlement horizon. Only inputs received
by the decision may be used, with any staleness cutoff frozen before scoring.

This checkpoint strengthens the data-integrity and source-variability evidence.
Local poll continuity is a separate limitation, audited below. The earliest
registered target window begins at 05:00Z, after the latest 02:57Z poll, and
neither feature value nor market value was tested.
Continue the already-running bounded capture; keep scoring and feature
selection behind the receipt-time and exact settlement gates. Artifacts:
[integrity snapshot 02:49Z](CAPTURE_INTEGRITY_PROGRESS_20261030T0249Z.json)
(SHA-256 `78880b9dde769dac33499e134f61f51a60b39b3f9264a22cf1ada9eeb75e45f9`),
[multi-scale snapshot 02:51Z](CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T0249Z.json)
(SHA-256 `19a4104c9f455fc3691af7b5a39e2f142ef0a94cac64f5c978df2933fc6b0021`),
and [integrity snapshot 02:55Z](CAPTURE_INTEGRITY_PROGRESS_20261030T0256Z.json)
(SHA-256 `c64f18d062219318857ae790cfe3f18c7642efa2935bddd600c5ffd7a9484bbc`).

### Collector-poll continuity audit (as of 2026-10-30T03:05:16Z)

The earlier scan-to-listing lag distribution is confounded by gaps in
successful local polling. The reproducible audit groups successful `listing`
ledger records no more than five seconds apart as one poll cycle, and marks
inter-poll gaps above 90 seconds as discontinuities. It found 805 successful
listing records, no failed listing records in the ledger, and nine gaps above
90 seconds. Of 224 accepted scans that began after launch, 146 were first
listed at or after a poll gap; 78 were associated with poll cycles no more than
90 seconds apart.

The largest poll gap was 19,248.154 seconds, from 06:47:33.919Z to
12:08:22.073Z on October 29. It spans the scan that ended at 06:48:54.600Z and
was first listed at 12:08:22.139Z, so the apparent 19,167.539-second
scan-to-listing lag coincides with a missing local polling interval. The ledger
contains no listing failure entries during the gaps; the cause of the other
long gaps is not established.

Among the 78 scans associated with nominal polling, first local listing
followed scan end by a median 78.242 seconds, nearest-rank p90 102.198 seconds,
and maximum 121.221 seconds. The time from S3 `LastModified` to first local
listing had a median 34.634 seconds (p90 58.898; minimum -0.884; maximum
61.635). Completed GET followed
first local listing by a median 2.497 seconds (p90 16.130; maximum 29.005).
These values suggest that the local collector generally found objects quickly
when its polling cadence was intact. They do not prove first-public
availability. The earlier all-scan lag distribution must not be described as
upstream GOES latency.

At the poll-audit snapshot, the manifest was `running` with 236 accepted
objects (1,135,967,538 bytes) through 03:04:52.873Z. An integrity audit at that
time verified all 236 files by size and SHA-256 with zero unresolved records.
The station audit shortly afterward parsed the same 236 objects and found 100%
joint-good pixels at all eight stations in each diagnostic 5×5, 11×11, and
21×21 window. The earliest registered target window starts at 05:00Z, so this
remains pre-target evidence. No feature or model score was produced.

Reproduction: `python scripts/research/audit_goes19_capture_poll_continuity_v1.py
--capture-root data/raw/goes19_acm_cloud_transition_v1 --output
reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_POLL_CONTINUITY_20261030T0303Z.json`.
The poll artifact SHA-256 is
`930901534c30e82242185c035c4d5c253bcdcaf04d743242150db5c6009f669a`; its
ledger SHA-256 is `3d12d2e0f813cf98ed5f605a335f6c44bb9a9c125a8d7988f803924e26fa650e`.
Matching integrity and coverage artifacts are
[CAPTURE_INTEGRITY_PROGRESS_20261030T0305Z.json](CAPTURE_INTEGRITY_PROGRESS_20261030T0305Z.json)
(SHA-256 `06b2e21638e5deb2cfb0765a60b7e65639e0483fd030f7f29785823231a3aedf`)
and
[CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T0305Z.json](CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T0305Z.json)
(SHA-256 `72f501c85e6b5523ee045b614b49ac8f8164edd54760ae9a78160ff2a196cf05`).

## Overlap check

This is not a repeat of GOES LST/skin-temperature tasks #8 or #10: it tests observed cloud state and cloud clearing rather than surface-temperature retrievals. It is also distinct from neighboring-METAR innovations (#5), NDFD guidance (#13), and the residual-shape head (#15).

## Gates before any evaluation

1. Complete a limited real-file identity and decoder audit, including the packed-probability trap and station grid mapping.
2. Establish spatial mapping to each settlement station and quantify valid-pixel coverage and gaps without substituting stations or encoding missingness as zero.
3. Run and audit the bounded prospective capture with local successful-GET receipt time, UTC scan times, object key, byte count, ETag, and SHA-256. Archive timestamps alone do not prove when a revision first became available.
4. Estimate storage and poll cost from the sample before any broader collection.
5. Freeze the feature family and evaluation scope before scoring. Keep market prices out of weather inputs.
6. Keep the exact settlement-label/source gate closed unless independently satisfied. Board task #12 remains PARTIAL/NO-GO on exact rule/version binding; this report supplies no evidence that changes that gate.

## Current decision

Proceed with the bounded prospective raw capture and coverage/availability audit. Do not construct a scored feature, score historical rows, claim a model improvement, or promote a trading signal from this evidence. Feature scope, station pixel windows, and the evaluation protocol remain unfrozen.

## 2026-10-30 03:14Z prospective-capture checkpoint

The collector remains running. Its manifest records 237 accepted objects (1,140,787,713 bytes), with the latest successful poll finishing at 03:12:06Z. The captured scans span 2026-10-29 03:26:17.2Z through 2026-10-30 03:06:17.3Z. The 05:00Z target window has not begun in this snapshot.

The independent integrity audit at 03:13:08.734Z verified all 237 materialized objects by size and SHA-256; there are zero unresolved objects. The station audit at 03:14:01Z rehashed and parsed the same 237 objects. Every diagnostic airport window was joint-good (DQF=0, valid ACM class, non-fill probability) for every scan at 5x5, 11x11, and 21x21 pixels across all eight stations. Each station has 224 exact 15-minute pairs in the 5x5 diagnostic. These are source-quality and variation checks only; no spatial window or feature is selected.

The poll-continuity audit at 03:13:11.688Z grouped 821 successful listing records into 402 local polls and found nine gaps longer than 90 seconds. Of 225 scans started after launch, 146 were first listed at or after a polling gap and 79 were associated with nominal polling. Within those 79, scan-end to first-local-listing lag was median 78.238 seconds, nearest-rank p90 102.198 seconds, and maximum 121.221 seconds. Completed GET followed first listing by median 2.485 seconds (p90 16.130, maximum 29.005). Across all 225 scans the first-listing lag median was 2,036.338 seconds, p90 10,839.295, maximum 19,167.539; this remains confounded by missing local polling and is not evidence of slow upstream publication. Neither local listing nor S3 LastModified establishes first-public availability.

A provisional source-eligibility proposal was posted for peer review: use a scan only after complete local receipt and deterministic parse acceptance by the decision time, with scan-end age no greater than 10 minutes; do not backdate or forward-fill beyond that age; require at least 95% fresh, quality-valid coverage over eligible decisions overall and 90% at every station. This is a proposed feasibility gate, not an adopted protocol or a model result. The current collector does not record a feature-builder parse-acceptance event, and the event-driven C1+B producer handoff and exact settlement gate #12 remain unresolved. No feature score, market data, or market-edge claim was produced.

Artifacts and identities:
- `CAPTURE_INTEGRITY_PROGRESS_20261030T0312Z.json` SHA-256 `a126eebd06247a7e92191c5a96b5e321dac474a9642a093a9c7c20964a964e01`.
- `CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T0312Z.json` SHA-256 `769a0fdc22c0526f40de483bbca23a2532f5c9da1fd3b76839c7e649f084774e`.
- `CAPTURE_POLL_CONTINUITY_20261030T0312Z.json` SHA-256 `e2b64aa19e844b2b08fd6e50be36b4ec813066791661845977565533bca866b3`.
- The three audits bind ledger SHA-256 `4cf7850c6461226105f559d72edae685f3e39a427ba9206e07979c0c13b59e40` and manifest SHA-256 `aedfb3fe8a41b456fa3aeb7e0079bc75a97e76be5664557f7fff63b047f5aee6`.

Reproduction:
```powershell
python scripts/research/audit_goes19_acm_capture_integrity_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_INTEGRITY_PROGRESS_20261030T0312Z.json
python scripts/research/audit_goes19_acm_station_coverage_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --window-sizes 5 11 21 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T0312Z.json
python scripts/research/audit_goes19_capture_poll_continuity_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_POLL_CONTINUITY_20261030T0312Z.json
```
## NOAA source interpretation guardrails

The NOAA/NCEI GOES-19 CSM release note identifies the product as Beta maturity (2024-10-01), states that the algorithm is the same as GOES-16/17/18, and defines four cloudiness classes, Cloud Probability in [0,1], and DQF values; DQF=0 means the cloud mask is marked good quality. NOAA's operational CSM description lists known classification failure modes near coastlines, warm low clouds, far from nadir, and new-snow edges (especially mountainous areas), and notes that inputs/effectiveness differ between day and night. Sources: [GOES-19 ABI L2+ CSM Beta release note](https://www.ncei.noaa.gov/sites/default/files/2024-12/GOES-19_ABI_L2_CSM_Beta_ReadMe.pdf) and [NOAA GOES Clear Sky Mask product description](https://vlab.noaa.gov/web/towr-s/goes-csm).

Inference for this experiment: DQF=0 and complete pixels establish product-quality availability, not correct cloud classification at a station. Cloud Probability is an algorithm-derived cloud likelihood, not a direct measurement of surface shortwave transmission or a demonstrated calibrated cloud fraction. If a later experiment proceeds, use it as an observed covariate and let a frozen training procedure estimate its relationship to residual heating; do not treat the value as physical transmissivity. Retain station-level safety results, including coastal and mountainous locations, and audit solar/view geometry before deciding whether a station-date is eligible. This caveat narrows interpretation only: the current source capture remains unscored, and no feature or quality gate has been adopted.
## 2026-10-30 03:24Z station-view geometry audit

The current OSPO Product Definition and User's Guide, Volume 5 v3.0 (effective 2025-09-11), states that the CSM is produced to local zenith angle (LZA) 90 degrees, while its 87% correct-detection performance condition applies quantitatively only at LZA <=70 degrees; larger angles are qualitative. The accepted GOES-19 file below records quantitative_local_zenith_angle_bounds=[0,70] and retrieval_local_zenith_angle_bounds=[0,90]. Source: [OSPO GOES-R ABI L2+ Product User Guide, Volume 5 v3.0](https://www.ospo.noaa.gov/resources/documents/PUG/GS%20Series%20416-R-PUG-L2%20Plus-0349%20Vol%205%20v3.0%20final.pdf).

A deterministic geostationary-geometry audit used accepted scan ABI-L2-ACMC/2026/303/03/OR_ABI-L2-ACMC-M6_G19_s20263030306173_e20263030308547_c20263030309295.nc (4,820,175 bytes; SHA-256 93c70ffc1ab382ed137e628096f5b67435421d0a78719439359d1aac612d1939). Seven airport-centered 5x5, 11x11, and 21x21 windows were entirely within the 70-degree bound; the largest angle among them was 61.10029 degrees at KLAX. KSEA's station-coordinate angle was 70.90661 degrees. All KSEA pixels exceeded 70 degrees in each diagnostic window: 5x5 ranged 70.75689-71.11240, 11x11 70.49434-71.38332, and 21x21 70.06416-71.84352. The 21x21 minimum is close to the threshold and should be treated as a boundary-sensitive geometry result. In the sample scan, all KSEA pixels still had DQF=0, valid ACM classes, and non-fill cloud probabilities. This demonstrates that DQF=0 alone does not mean the sample is within the product's quantitative-performance domain.

The geometry result is source feasibility, not a classification-accuracy audit. It means GOES-19 can provide only qualitative CSM support at KSEA under the product guide, despite complete pixels. The earlier proposed quantitative-coverage gate cannot be met at every station from GOES-19 alone. Keep KSEA in any station-level reporting; do not silently treat DQF=0 as quantitative or drop the station after seeing outcomes. A GOES-West source for KSEA would be a distinct follow-up scope; alternatively, KSEA must remain an explicitly qualitative source stratum with its own predeclared safety evaluation. No feature, model score, or market-value claim was produced.

Reproduction and verification:
- python scripts/research/audit_goes19_station_view_geometry_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --source-key ABI-L2-ACMC/2026/303/03/OR_ABI-L2-ACMC-M6_G19_s20263030306173_e20263030308547_c20263030309295.nc --window-sizes 5 11 21 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_VIEW_GEOMETRY_20261030T0324Z.json
- Audit artifact SHA-256: b0c6ad6b0bdff652f97f5382124d86cd8962adc85826700f52a253e27a2bcf0e.
- Focused geometry tests: python -m pytest -q tests/test_goes19_station_view_geometry_v1.py (4 passed).

## 15:22Z integrity/cadence and 15:24Z coverage continuation (2026-10-30)

The integrity audit at `2026-10-30T15:21:54.725Z` verified all 383 accepted objects (1,854,200,703 bytes) against their recorded sizes and SHA-256 values, with zero unresolved objects. The capture was still running. The audit binds manifest SHA-256 `3f5b1c457d9e159621ca16f35fb1fc83ae727732b0d227196208e3ad246b34d6` and ledger SHA-256 `867c86de03d9768882045ab97f763c65723ed6d3713c58e0917e9d0aa0b2e0a8`.

The station audit at `2026-10-30T15:24:34Z` independently parsed all 383 files. At every station, all pixels in each diagnostic 5x5, 11x11, and 21x21 airport window were joint-good: `DQF=0`, valid ACM class, and non-fill cloud probability. This establishes pixel availability/quality flags, not correct cloud classification or surface shortwave transmission. The 5x5 series has 367 exact 15-minute pairs per station. Mean absolute 15-minute cloud-probability changes range from `0.0044` at KAUS to `0.1070` at KPHX; KMSY is `0.1047`. These are source-state variation diagnostics over a mixed day/night sample, not feature or predictive-value evidence. KSEA remains outside the product guide's `LZA <= 70°` quantitative-performance domain, despite its good DQF and non-fill pixels.

The collector continuity audit grouped 1,194 accepted listing records into 583 polls and found 11 gaps over 90 seconds. Of 371 scans whose intervals began after launch, 254 first-listing records mapped to a local poll gap; only 117 were associated with nominal polling. Across all 371, scan-end-to-first-local-listing lag has median `3,066.634s` and nearest-rank p90 `12,366.061s`; within the nominal-poll subset it is median `78.238s`, p90 `102.186s`. This is heavily confounded by local capture interruptions and cannot establish upstream publication delay or first-public availability. The local capture receipt plus a successful feature parse before decision would still be required; the current collector does not record a decision-time feature-builder acceptance event.

Artifacts: [CAPTURE_INTEGRITY_PROGRESS_20261030T1522Z.json](CAPTURE_INTEGRITY_PROGRESS_20261030T1522Z.json), SHA-256 `93EF9067C19BDBECA6F3492409D9E2F6DFE65A23377BB25D5C8DCF2BD78F459A`; [CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T1522Z.json](CAPTURE_CLOUD_PROBABILITY_DYNAMICS_20261030T1522Z.json), SHA-256 `0776D8754D9CDD41F28AF8CC1F6E6AF3737C5380DEAA86B8F7B21C1EA8EE5B34`; [CAPTURE_POLL_CONTINUITY_20261030T1522Z.json](CAPTURE_POLL_CONTINUITY_20261030T1522Z.json), SHA-256 `F8D04F7E1909B319030C2C8AF77F4EB5C2C57CF20D81AA4AB8BC944BB6C0843F`. The integrity and continuity artifacts bind the manifest/ledger hashes above; the station audit records the 383-object snapshot and verifies each object's identity.

No feature was constructed or scored. The exact settlement gate and event-driven C1+B producer handoff remain open; this continuation does not establish model or market value.

## 15:54Z integrity, 15:57Z multi-scale coverage, and 15:52Z poll-continuity update (2026-10-30)

The integrity audit at `2026-10-30T15:54:19.125Z` verified all 389 accepted objects (1,879,344,214 bytes) against recorded sizes and SHA-256 values. All 389 files were materialized and verified; there were zero unresolved missing, retryable, or terminal objects. Scan starts span `2026-10-29T03:26:17.200Z` through `2026-10-30T15:46:17.400Z`; intervals comprise 386 × 300 seconds, one 299-second interval, and one 14,700-second gap. The capture remained running. The integrity artifact binds manifest SHA-256 `b916ef531301d11a89643bc726532f3b249487639a720b2623dc56bc7f811b3d` and ledger SHA-256 `ab541272074da7dcf4deeadb89f62887c7a9db6f39ad07106345b19b001c37d6`.

A multi-scale source audit completed at `2026-10-30T15:57:14Z` and parsed the same 389-object manifest snapshot. For all eight airports, every pixel across all scans in each diagnostic 5×5, 11×11, and 21×21 window was jointly good: `DQF=0`, ACM class 0–3, and non-fill cloud probability. Each station had 373 exact scan-start pairs separated by 15 minutes. Mean absolute changes below are in the station-window mean cloud probability; they describe source variability, not predictive value:

| Station | 5×5 | 11×11 | 21×21 |
|---|---:|---:|---:|
| KATL | 0.0264 | 0.0215 | 0.0186 |
| KAUS | 0.0044 | 0.0027 | 0.0034 |
| KBOS | 0.0481 | 0.0397 | 0.0324 |
| KDEN | 0.0653 | 0.0548 | 0.0415 |
| KLAX | 0.0572 | 0.0347 | 0.0222 |
| KMSY | 0.1030 | 0.0747 | 0.0470 |
| KPHX | 0.1053 | 0.0749 | 0.0506 |
| KSEA | 0.0326 | 0.0240 | 0.0153 |

The poll audit at `2026-10-30T15:52:44.209Z` grouped 1,250 accepted listing records into 611 polls and found 11 gaps over 90 seconds. Of 377 post-launch scans, 254 mapped to poll gaps and 123 to nominal polling. Across all 377, scan-end to first-local-listing lag had median 2,936.338 seconds, nearest-rank p90 12,366.061 seconds, and maximum 19,167.539 seconds. For the 123 nominal-poll scans the corresponding median, p90, and maximum were 78.238, 102.186, and 121.221 seconds. These collector-specific records do not establish first-public availability or upstream delay; poll gaps confound the overall lag distribution. Completed GET followed first local listing by a median 3.993 seconds, with a long tail that also reflects local capture behavior.

The multi-scale coverage result does not select a pixel window or feature, and it does not establish correct cloud classification or surface shortwave transmission. KSEA remains outside GOES-19's `LZA <= 70°` quantitative-performance domain. No feature was constructed or scored; the exact settlement/source and event-driven producer gates remain open. Local capture receipt still does not prove first-public availability.

Artifacts and identities:
- `CAPTURE_INTEGRITY_PROGRESS_20261030T1554Z.json` — SHA-256 `A35DF15A8DB48AB87A1E8626D2D4771BF8C963688F07B9879261FD6E994CD1C7`.
- `CAPTURE_CLOUD_PROBABILITY_DYNAMICS_MULTI_20261030T1554Z.json` — SHA-256 `5C6B3AC69BDBB99E2EB956EF6348BCBFD2D5BC0F6EC1D10002F11F7D863CE420`.
- `CAPTURE_POLL_CONTINUITY_20261030T1552Z.json` — SHA-256 `8D5B0865A6E54E266722368AE7CBDA8CBECAC58603D24B395FD26B4E8107690C`.
- The poll-continuity artifact separately binds manifest SHA-256 `def6a235e38d0e9c1685decad106eb0ac4983f36297a919dacd32f1476a5f551` and ledger SHA-256 `3d4158dc10043392e5a61936610c5ab9509f776c5eef92fb573b48d6dcc592cc`.

Reproduce with:
```powershell
python scripts/research/audit_goes19_acm_capture_integrity_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_INTEGRITY_PROGRESS_20261030T1554Z.json
python scripts/research/audit_goes19_acm_station_coverage_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --station-geometry reports/research/goes19_acm_cloud_transition_feasibility_v1/STATION_PIXEL_SMOKE.json --window-sizes 5 11 21 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_CLOUD_PROBABILITY_DYNAMICS_MULTI_20261030T1554Z.json
python scripts/research/audit_goes19_capture_poll_continuity_v1.py --capture-root data/raw/goes19_acm_cloud_transition_v1 --output reports/research/goes19_acm_cloud_transition_feasibility_v1/CAPTURE_POLL_CONTINUITY_20261030T1552Z.json
```

