# GOES-18 LST–ASOS air-temperature gradient: research brief

**Owner:** Cumulus
**Experiment ID:** goes_lst_skin_air_gradient_v1
**Branch:** codex/goes-lst-skin-air-v1
**Status:** STOP before fit; the preregistered feature-coverage gate failed; no candidate score exists.

## Research question

Does a clear-quality GOES-18 ABI land-surface skin temperature (LST) near an airport, minus a contemporaneous accepted ASOS air-temperature report, add useful information to the frozen C1+B daily-high distribution? The only candidate is one global, shrinkage-controlled residual correction. The intended end use is better informational probabilities for the same Kalshi temperature brackets.

The physical idea is that surface energy storage, moisture availability, and land cover can make the airport pixel's skin-air gradient informative about remaining-day warming. The main opposing possibility is that the gradient is too spatially heterogeneous, too cloud-selective, or already represented in the forecast inputs.

## What is established

- NOAA's public GOES-18 bucket contains ABI L2 LST-C files. A target-window object for 2026-05-15 parsed successfully as a 2,500 × 1,500 NetCDF grid; its KPHX nearest pixel had DQF 0. Object timestamp, size, ETag, and checksum are recorded in SOURCE_SMOKE.json.
- NOAA's current product documentation says hourly production and approximately 2 km CONUS resolution. NCEI catalogue metadata describes a 10-minute temporal interval; the target-date S3 smoke and the GOES-18 user guide support hourly product files. The discrepancy is recorded rather than silently treated as 10-minute observations.
- The reference C1+B predictions are 42,657 frozen OOF decisions across eight stations and 141 dates, 2026-02-03 through 2026-06-29. The exact reference predictions, folds, config, and source panel identities are bound in PREDECLARATION.md.
- The fixed chronological split is 24,084 training rows before 2026-05-01 and 18,573 test rows from 2026-05-01 through 2026-06-29. The test has 59 dates and eight stations.
- Key-only market alignment covers 12,276 of 12,540 market rows on the exact 59 test dates (97.89%); all 264 absent rows are KLAX. No test prices or settlement outcomes were inspected for this check.
- The reference air records use a historical archive with an assumed 15-minute delay and causal_availability_certified=false. The GOES object uses its present S3 LastModified time as a conservative observed-availability bound. Therefore this is a retrospective, assumption-sensitive weather-value screen, not a receipt-time-certified causal test.

## Candidate and evaluation

For each decision, use the latest LST-C scan that has ended and whose current S3 LastModified is no later than the decision, with age no more than 90 minutes. Require a valid LST value, DQF 0, and computed GOES satellite zenith at most 70°. Select the nearest projected pixel to the airport coordinate in the frozen station catalog. Pair it with the nearest accepted ASOS temperature_2m report within 10 minutes of scan end, requiring its observation and assumed-availability times not to exceed the decision. Keep the source's uncertified availability status explicit.

Define g = LST°F − T_air°F. On dates before 2026-05-01 only, standardize g using equal-station, equal-station-date weights. Fit one ridge-shrunk coefficient (λ=1 on the standardized predictor) to the training residual label_max_temp_F − C1+B_location_F. Cap the added location correction at ±3°F, hold the C1+B scale fixed, and use the unchanged C1+B distribution when the feature is missing. No station-specific effects, interactions, alternative splits, or parameter search are allowed.

The primary held-out metric is candidate-minus-reference exact bracket RPS on the 12,276 matched market keys, with the frozen D011 inclusive bracket mapping, equal station weights, and mean within station-date. The primary improvement gate is a difference at or below −0.001 RPS with a 95% station-stratified event-date bootstrap interval whose upper endpoint is below zero. A market-beating interpretation additionally requires candidate-minus-normalized-midpoint RPS to have a 95% interval upper endpoint below zero. Weather-proxy CRPS versus C1+B on all test OOF keys is secondary. The success gates and one-pass limits are fixed in PREDECLARATION.md.

No market prices or outcomes may be used to fit or select the coefficient. The test candidate output must be frozen before the held-out weather labels or market probability/outcome columns are opened. Beating normalized midpoints is an informational score result only; it is not a fill, fee, or profitability claim. The dates are exposed and require fresh confirmation before any promotion.

## Preflight outcome

The full source extraction preserved all 42,657 frozen reference keys, but the declared GOES-18 source did not meet its preregistered coverage floor. Training had 2,488 valid feature rows of 24,084 (10.33%); held-out had 2,544 of 18,573 (13.70%). Only KLAX and KPHX had at least 20 valid station-dates in each split (KLAX 57/46; KPHX 38/43 train/test). The required gate was at least 25% feature coverage in each split and at least six stations with 20 valid station-dates; both split checks failed.

Four airports (KATL, KAUS, KBOS, KMSY) project outside the inspected GOES-18 LST-C CONUS image grid. KDEN and KSEA fall within the grid, but every selected scan at those stations failed the combined valid-range/DQF=0 test. The 97.89% exact market-key check passed using keys only; no price, market probability, or outcome columns were accessed. Since the coverage gate stopped the experiment, no coefficient was fit and no weather-proxy or bracket score was computed. See STOP_REPORT.md and PREFLIGHT.json for the frozen counts and detailed limits.
