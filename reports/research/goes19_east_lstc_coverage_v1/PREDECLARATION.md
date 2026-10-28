# GOES-19 East LST-C coverage feasibility V1 — frozen predeclaration

**Experiment:** `goes19_east_lstc_coverage_v1`  
**Owner:** Researcher 3  
**Board task:** #10  
**Branch/base:** `codex/goes19-east-lstc-coverage-v1` / `392209f8e69b4a2e01093180af1d79dc76b13c3c`  
**Status:** coverage-only; no model fit, candidate score, market probabilities, or trading evaluation.

## Question and mechanism

Can NOAA's East-view GOES-19 LST-C product provide valid, decision-time-compatible station pixels for enough of the existing C1+B research panel to pass the exact source-coverage gate that GOES-18 failed?

The potential new information is an airport-scale land-surface skin temperature paired with nearby air temperature. Surface heating and moisture can differ from the forecasted air-temperature state. GOES-18's fixed CONUS grid excluded KATL, KAUS, KBOS, and KMSY, while KDEN and KSEA had no scan passing the raw-range/DQF gate; only KLAX and KPHX met the minimum station-date count. An East-view satellite may correct the source geometry for eastern and central airports. This is a source hypothesis only: the feature may remain cloud-selective, spatially noisy, redundant with C1+B, or unavailable early enough.

## Current source evidence and limits

NOAA NCEI lists ABI L2 Land Surface Temperature as a 2-km CONUS product and marks GOES-19 LST public from 2024-10-01; NOAA currently lists the GOES-19 LST maturity as provisional. The NOAA Open Data registry identifies the public `noaa-goes19` S3 bucket, and NOAA's current GOES operations page places GOES-19 in the East role at 75.2°W since April 2025. The frozen decision dates are in 2026, after that transition.

Primary source references, checked 2026-10-28:

- NCEI GOES-R product table and LST description: https://www.ncei.noaa.gov/products/goes-terrestrial-weather-abi-glm
- NOAA Open Data registry, GOES buckets and GOES-19 transition notice: https://registry.opendata.aws/noaa-goes/
- NOAA GOES-R Series operations and satellite positions: https://www.goes-r.gov/
- NOAA LST product metadata: https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ncdc%3AC01521

A public archive and a provisional product are sufficient for a bounded coverage screen, but they do not certify historical receipt time or final operational quality.

## Frozen inputs and population

- C1+B OOF predictions: `reports/research/full_history_feature_mechanisms_v1/scored/B/predictions.csv.gz`, SHA-256 `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- B manifest: `reports/research/full_history_feature_mechanisms_v1/scored/B/manifest.json`, SHA-256 `b651294a6e1419d5ab540318df4844b778a8b08d30d9e3d0c32178ddcf9fd292`.
- B folds: `reports/research/full_history_feature_mechanisms_v1/scored/B/folds.json`, SHA-256 `d94869495c355d1e736d022aead51bb009be9d7df72e0e030e06c87779a69211`.
- Stage-1 panel manifest: `data/processed/full_history_causal_training_panel_v1/PANEL_MANIFEST.json`, SHA-256 `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325`.
- Airport coordinates: `configs/geographic_rich_native_transfer_v1.json`, SHA-256 `3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c`.

Keep all 42,657 unique B prediction keys across eight stations and 141 event dates. Training coverage partition: dates before 2026-05-01, 24,084 decisions over 82 station-dates. Held-out coverage partition: 2026-05-01 through 2026-06-29, 18,573 decisions over 59 station-dates. Do not drop keys with missing GOES or ASOS values. The held-out labels, prices, payouts, and settlement outcomes remain unopened.

## Fixed feature eligibility

For each key, select only the latest GOES-19 ABI-L2-LSTC Mode 6 CONUS object satisfying:

1. NetCDF scan end is no later than the decision time.
2. The currently observed S3 `LastModified` time is no later than the decision time.
3. Scan age is between 0 and 90 minutes inclusive.
4. The frozen airport coordinate lies inside the file's GOES fixed-grid image. Compute the satellite view zenith from the per-file projection metadata and require <=70°.
5. Decode LST using the file's own scale/offset; reject fill and values outside that file's `valid_range`; require DQF=0. Preserve PQI and the exact source quality metadata in outputs.
6. Pair with the nearest accepted Stage-1 `temperature_2m` report within +/-10 minutes of scan end, with both observation time and the archive's assumed availability time no later than the decision. Ties select the earlier observation timestamp.

Use the same retrieval and quality rules for train and test. For any selected object, bind its key, scan start/end, current LastModified, ETag, size, SHA-256, and parser version. Current LastModified is not a historical object-version or first-receipt ledger. Stage-1 ASOS availability is the project's assumed +15-minute rule with certification false. Do not call this timing proven.

## Frozen feasibility gates

The source passes only if all of the following hold:

- Exact 42,657/42,657 unique key parity with the frozen C1+B predictions.
- At least 25% valid GOES-19-plus-ASOS features across all rows in **each** fixed split.
- At least 20 valid station-dates in **at least six of eight stations** in **each** fixed split.
- Object sizes, ETags, checksums, NetCDF parsing, key uniqueness, and exact row counts reconcile.

Report the full eight-station coverage breakdown, including missing reasons. Do not tune thresholds, replace GOES-19 with GOES-18 or another platform, change the decision grid, or use market keys to rescue the gate.

A failure is a source-coverage rejection before model fitting or scoring. A pass means only that GOES-19 is feasible for a later, separately declared predictive experiment; it does not establish weather skill, exact settlement accuracy, a market edge, executable value, or production readiness.

## Collection and resource bound

The C: volume had approximately 350 GB free when this protocol was written. First list the exact eligible object set and estimate bytes before downloading. The maximum raw-data budget is 8 GB. Any collection beyond a trivial smoke must be single-instance, resumable, idempotent, atomic, integrity-checked, rate-limited, and backed by an append-only ledger. Perform a live representative-object smoke that validates the NetCDF parser, source identity, rerun skip, corruption detection, and restart behavior before full acquisition.

## Locked scope

This experiment searches one source, one scan-selection rule, and one frozen feature definition. It uses no market prices, probabilities, contract outcomes, or weather labels. It cannot be changed into a predictive score after inspecting source coverage. Any follow-up model must receive a new experiment ID, new predeclaration, and its own untouched or explicitly development-only evaluation scope.