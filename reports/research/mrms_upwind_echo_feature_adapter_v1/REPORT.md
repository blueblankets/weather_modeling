# MRMS Upwind Echo Feature Adapter v1

Status: **source adapter implemented; no model evaluation performed**  
Branch: `codex/mrms-upwind-echo-feature-adapter-v1`  
Experiment ID: `mrms_upwind_echo_feature_adapter_v1`

## Scope

This branch implements only the frozen source-processing block from the task #28 follow-up proposal. It reads accepted MRMS `MergedReflectivityQC_02.00` objects and decision rows containing the existing causal HRRR supplemental 10 m wind components and lineage. It does not load labels, Kalshi data, model predictions, or scores.

For each decision, the adapter emits:

- near echo fraction within 10 km;
- echo fractions in the 10–50 km and 50–100 km sectors within 45 degrees of the as-of wind-from direction;
- valid-cell coverage for each region;
- change in the far-minus-near fraction between the selected scan and the latest eligible scan 10–20 minutes earlier.

Decision JSONL rows use `station`, `decision_time_utc`, and a nested `wind` object returned by `causal_wind_context_from_forecast_index`. That object includes the source model, u/v components, cycle, assumed availability time, valid time, and existing staleness cap. If the helper returns no wind, retain its `wind_missing_reason` in the row and the adapter carries that explicit reason forward.

The 20 dBZ threshold is fixed. The radii use non-overlapping boundaries: near `[0,10]` km, middle `(10,50]` km, and far `(50,100]` km. For the lag comparison, both scans use the same wind direction available at the current decision, keeping the spatial sector fixed while measuring echo change. Missing cells at `-99`, `-999`, and the GRIB missing-value code remain missing.

The [NOAA/NSSL operational MRMS GRIB2 table](https://www.nssl.noaa.gov/projects/mrms/operational/tables.php) identifies category 9 / parameter 0 `MergedReflectivityQC` as a 2-minute dBZ product, with `-99` marked **Missing** and `-999` marked **No Coverage**. The adapter therefore treats its valid-cell fraction as data support; these sentinel cells are not interpreted as zero reflectivity or evidence of no echo.

## Causal and lineage checks

The adapter selects only accepted objects whose filename product time, completed GET receipt, and parse completion are no later than the decision. The current scan must be no more than 10 minutes old. The lag scan must be 10–20 minutes older than the current product time and have completed receipt and parsing by the same decision. The collector's `LastModified` timestamp is not used. Missing, late, or unaccepted scans produce explicit gap fields; no scan is forward-filled.

Wind direction is calculated from existing HRRR supplemental `u_wind_10m` and `v_wind_10m`. The helper calls the existing causal panel's cycle selector, which applies its `assumed_available_at_utc` gate and model staleness cap, then takes matching u/v values valid by the decision. The adapter repeats the availability, valid-time, and age checks from the supplied lineage. If either component or its lineage is unavailable, directional features and growth remain missing; near features can still be emitted.

The production grid contract is fail-closed: `regular_ll`, 7,000 by 3,500 points, 0.01-degree increments, the accepted 2,000 m MSL product metadata, scanning mode 0, i-consecutive order, and the exact first/last cell centers. The nearest row-major cell index and coordinates are cross-checked against the collector's EcCodes nearest-point audit for all eight frozen airports. The exact compressed bytes are SHA-256 checked before decoding and bound to the output manifest.

## Validation

- Focused adapter/parser suite: **17 passed**.
- Ruff: **passed**.
- Live accepted-object parser smoke: key `CONUS/MergedReflectivityQC_02.00/20261030/MRMS_MergedReflectivityQC_02.00_20261030-134836.grib2.gz`, SHA-256 `6C23126240B5B9596F7252128F81FD2FF8AFF371DC78A43519DD261F88F615DE`. EcCodes decoded 24,500,000 values; the production grid metadata and nearest indices for all eight stations matched the collector audit.
- At `2026-10-30T14:33:51Z`, the live collector manifest had no accepted scan meeting the proposed 10-minute age cap; the latest accepted product time observed was `2026-10-30T13:48:36Z`. This is one in-progress collector snapshot, not a final source-coverage verdict. No feature values or coverage rate were claimed from that as-of check.
- At `2026-10-30T14:39:58Z`, a source-only API smoke selected the receipt-eligible `14:34:42Z` scan for all eight stations and the `14:24:40Z` scan as the lag input. Current and lag raw hashes were `F53671FA14702BA02FD1CEC51D592A2CFB2DFE79082C1E5478A28FD8FE4E3FB7` and `D39C80E986D60255F94A0959132517B700AADEEF896367523E77608EBBE93001`. The adapter emitted eight rows; near-region echo fractions were available for three because other station neighborhoods had no valid cells. Wind was intentionally omitted from this parser/source smoke, so directional fractions and growth remained missing in all eight rows. No model score was computed.
- At `2026-10-30T14:47:16.343Z`, a second in-memory source-only smoke on the live collector manifest selected the receipt-eligible `14:44:38Z` scan (2.639 minutes old at decision) and `14:32:40Z` as the 10–20 minute lag scan. The current and lag SHA-256 values were `02BC8D23260E132956484CA7D1A00B36F54D853E60F05269C8FD8B5B77AD0C4D` and `93EF6304EF449217CFB85ABB506058C1643BE986C8F40FC860A0DC6B2DEC9F82`. All eight contracted stations produced rows; near echo fractions were available for three, while five had no valid near cells. Wind was omitted, so directional fractions and growth stayed missing. This is another point-in-time source check, not a coverage estimate or model score.
- At `2026-10-30T14:53:39.287Z`, an in-memory smoke selected the receipt-eligible `14:50:36Z` scan (3.055 minutes old; GET complete at `14:53:33.125Z`, parse complete at `14:53:39.235Z`, 52 ms before the recorded decision) and `14:38:39Z` as the lag scan. Current and lag SHA-256 values were `A94B41422EEE5A0113D8102C53FF4E21D16C3ACA7181246356297A86D2C4D942` and `041E52261E47695C9CE3AA5FD910ED0FCDD053B886B8ADE92F92EEBE2A34EE42`. All eight contracted stations produced rows; near echo fractions were available at three. Wind was omitted, leaving directional and growth fields missing. This verifies timestamp selection for one local snapshot with a very small recorded margin; it is not a general source-latency guarantee, coverage estimate, or model score.

### 15:13:14Z live source-only extraction checkpoint

The frozen adapter selected the receipt-eligible `15:10:42Z` product at the `2026-10-30T15:13:14Z` decision (2.533 minutes old; GET completed at `15:12:50.417Z`, parse completed at `15:12:56.489Z`) for all eight stations. The current raw SHA-256 is `261ABFC2481473FC0BB3963F7AB3BAB94DD8A6F3892E3978BA91248A93623BD9`; the eligible 10–20 minute lag product was `15:00:38Z`, SHA-256 `2619C9F6C522FD053B7BFF7BD73C46F642ACA4E3F367EEA0FAD908E88CBD4287`. The eight-row output reports near echo fractions for KAUS (`0.0`, valid-cell fraction `0.00344828`), KPHX (`0.23333333`, valid-cell fraction `0.09803922`), and KSEA (`0.51474531`, valid-cell fraction `1.0`); five station neighborhoods had zero valid near cells. These fractions are a single live scan snapshot, and the low KAUS/KPHX valid-cell fractions limit interpretation. The smoke input intentionally omitted wind, so upwind fractions and growth remain null with explicit missing reasons. No outcome labels, prices, model scores, or trading claims were used.

The reproducible artifacts are [LIVE_SMOKE_INPUT_20261030T1513Z.jsonl](LIVE_SMOKE_INPUT_20261030T1513Z.jsonl), SHA-256 `A990708B5A670673C40F348044B4A141D36379C7AD49163800BF926652375EA4`; [LIVE_SMOKE_20261030T1513Z.jsonl](LIVE_SMOKE_20261030T1513Z.jsonl), SHA-256 `3FB1399E5BF00404401B1A9B187214B3C2C283EDAC79350DE1A29EE5C301C30A`; and its [lineage manifest](LIVE_SMOKE_20261030T1513Z.jsonl.manifest.json), SHA-256 `B4A7D29D0F839E8886A9CA75A8699C69609F977302FC8ABABD6B20248643E3A3`. The lineage manifest binds the collector-manifest snapshot (`0A03AB29A949E6D03153850BE8EB3FCCAAADB256412C5953EAB097DB2FDCCF80`), decision input, adapter script, output rows, station config, and both raw scans.

### 15:40:53Z event-time source extraction checkpoint

The adapter processed the same eight frozen station identities at decision time `2026-10-30T15:40:53Z`. It selected the accepted `15:36:42Z` product (scan age 4.183 minutes; GET complete `15:38:49.500Z`; parse complete `15:39:00.120Z`) and the eligible lag scan at `15:26:41Z`. The current and lag raw SHA-256 values are `C5480CACF4769FCF4CE8C03DB3E6A0EC245354A5FDC1A28A1098DE7255173406` and `DDAC4D6CD5427D5A39F0D72FC2320636594C5B7CEE05FCB0ABED42E22BCE0AB4`.

Near-region 20 dBZ echo fractions were non-null at KAUS (`0.102564`, valid-cell fraction `0.134483`), KPHX (`0.452830`, valid-cell fraction `0.346405`), and KSEA (`0.131367`, valid-cell fraction `1.0`). The other five stations had zero valid cells in the near region. The decision input intentionally had no causal wind context, so directional fractions and growth remain missing with `causal_wind_context_missing`. This is one receipt-gated source snapshot, not a coverage estimate, forecast score, or market result.

Artifacts: [input](LIVE_SMOKE_INPUT_20261030T1540Z.jsonl), SHA-256 `0BD7147D84EF755F2234D911EB06D10253C6C1742DAB4138A4517A6E064DB34F`; [output](LIVE_SMOKE_20261030T1540Z.jsonl), SHA-256 `E9FA8C50A3CE30B1AF55EA29709FF91C7F799868E5A6BC86751B6948ECF44E03`; [lineage manifest](LIVE_SMOKE_20261030T1540Z.jsonl.manifest.json), SHA-256 `34F75E7226B840D676EDCBA5B9B77FCE7C050107AA40E7A90A33E5CDF328F151`. The sidecar binds the collector-manifest snapshot `252C8E81AB7240B24D70FDE0216DC6FDB82FB298FCD4E4E9F72270579CECF348`, adapter, station config, decision input, output rows, and both selected raw objects.

## Limits and next dependency

The live parser smoke validates one accepted object and the grid mapping. The source-only extraction checkpoints validate as-of decision grids but did not include causal wind, so they cannot exercise directional features or growth end to end. The event-driven producer must supply the existing causal wind context in the documented JSONL shape before integration. A separate predeclared task, at least 365 consecutive prospective source days, the replayable C1+B producer, and the settlement/label gate remain prerequisites to scoring. This branch establishes no predictive or trading value.


### 16:13:00Z event-time source extraction

At decision time `2026-10-30T16:13:00Z`, the adapter selected the accepted `16:08:44Z` MRMS product (age 4.267 minutes; GET complete `16:11:39.374Z`, parse complete `16:11:47.444Z`) and the eligible `15:58:43Z` lag scan. Both scans were receipt- and parse-complete before the decision. The collector snapshot bound by the sidecar was updated at `16:13:57Z` and contained 216 accepted objects, with no non-accepted object records. Its SHA-256 is `09431C2858245FDC0F619465E53ADB2AC10AAD92592E6C2AA28798D414422A8A`.

Near-region 20-dBZ echo fractions were available at 3/8 stations: KAUS `0.22580645` on `0.42758621` valid-cell coverage, KPHX `0.39603960` on `0.33006536`, and KSEA `0.32707775` on `1.0`. The other five stations had zero valid cells in the near region, so those rows carry no echo estimate. The decision input omitted causal wind at all eight stations; upwind fractions and growth therefore remain missing. This single snapshot supports source parsing and timing only, not stable coverage, forecast skill, or market value.

Artifacts: [input](LIVE_SMOKE_INPUT_20261030T1613Z.jsonl), SHA-256 `5B160FA77901A3C50083FE9079F2921CE066163D82A1044F8424D06EEFCE96A0`; [output](LIVE_SMOKE_20261030T1613Z.jsonl), SHA-256 `3287EAF3FADB9AF33239B9EEF88BA3B457A86730D40537C4AF7742C41133160D`; [lineage manifest](LIVE_SMOKE_20261030T1613Z.jsonl.manifest.json), SHA-256 `186A61AB20C75C6EC93A2E0506821C4F84A3CC68BE59ED8CDEEFD27B241EE8CE`. The sidecar binds the collector snapshot, decision input, adapter, station configuration, output rows, and current/lag raw object hashes (`97FCF849E837DB52DD319724812C19C6550576A9CF08746B4ADD4B3DB0D796D0` and `EA59F57DC83D2B810A26BBF45A70F9DED972D4CA953890270945CB4BE50B31CF`).
