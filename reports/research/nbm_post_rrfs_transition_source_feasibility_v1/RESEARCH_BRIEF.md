# Post-RRFS NBM Calibrated Maximum-Temperature Source Feasibility

**Owner:** Researcher 3
**Board task:** #23
**Branch:** `codex/nbm-post-rrfs-transition-source-v1`
**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`
**Status:** source-feasibility brief; no source values, labels, predictions, or scores accessed for this task.

## Broad assessment and direction choice

The current comparator is useful but not production-approved, and a prior NBM v4.1 feature screen failed its frozen global adoption gate. That result is confined to its old version, dates, three-station scope, and design. It does not answer whether a later operational NBM input regime adds information.

| Rank | Direction | Distinct information or uncertainty | Disposition |
|---:|---|---|---|
| 1 | Post-SCN 26-89 NBM Core/QMD temperature guidance | A calibrated downstream product will replace NAM/HiResW-family inputs with RRFS/REFS and reassign expert weights. This may add a different correction and broader input mix beyond C1+B. | Run this bounded source screen. The change is scheduled, not yet observed. |
| 2 | Raw operational RRFS maximum-temperature guidance | Native RRFS provides direct, high-resolution forecast information but not NBM calibration. | Already covered by active board task #20; do not duplicate its source work. |
| 3 | Exact event/settlement source and accepted-input receipt binding | Resolves whether predictors and labels are attached to the right event, operator, and causal receipt time; it adds target integrity rather than a forecast feature. | Active work exists on tasks #11–13; share interfaces and findings rather than opening duplicate work. |

NBM is not independent of the forecast systems it blends. Its plausible incremental value is as a calibrated, reweighted meta-model, not as an independent ensemble member. A fresh scoring experiment is not authorized by this brief.

## Falsifiable hypothesis

After the SCN 26-89 change is actually present in the operational feed, a source-identified NBM Core or QMD temperature product may provide causally available, station-mappable information that is usable for the Kalshi daily-high target and not already represented by the frozen comparator. A later experiment is justified only if the bounded screen verifies the exact product, field, version/input regime, valid-time interval, and local accepted-receipt semantics.

The hypothesis is rejected for a proposed daily-high feature if the only usable maximum field has a valid interval that cannot represent the target, the relevant CONUS QMD field is absent, source identity cannot distinguish the intended regime, or timely accepted-input receipts cannot be demonstrated. A current pre-transition observation cannot establish post-transition feasibility.

## Scope and comparison contract

- Target universe for station mapping: the eight corrected V5 panel stations KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA. This is a source screen only; it does not expand any frozen scoring population.
- Settlement membership remains the project’s fixed 24-hour Local Standard Time interval. Decision times remain event-driven after accepted inputs; exact 05:00 local is not adopted as a canonical decision.
- Screen NOAA NBM CONUS Core and QMD products from the documented NOMADS/AWS locations. Verify the exact GRIB field, product path, grid and nearest-grid mapping, cycle/lead/valid-time semantics, product and input regime, object metadata, hashes, and retrieval/acceptance timestamps. Preserve gaps and failures.
- Use the same product field across all stations when possible. A nearest-grid mapping is evidence of geographic alignment, not proof of representativeness or predictive value.
- Keep forecast publication, local fetch, validation/parse completion, and accepted-input times distinct. Do not infer first-public or live-availability time from a forecast cycle or mutable archive timestamp.
- No target, settlement value, Kalshi market data, prediction, score, model fit, or trade decision may be accessed or produced during this feasibility task.

## Product and timing risks to resolve

NWS SCN 26-89 schedules its downstream model changes for Nov 3, 2026, beginning with the 12Z run, and allows deferral to the next eligible weekday if a Critical Weather Day, Enhanced Caution Event, or significant weather condition applies. It explicitly replaces NAM/HiResW-family inputs with RRFS/REFS in both NBM Core and QMD and reassigns their expert weights. This is a material change in the upstream blend, not evidence that every output receives a new version string or that the transition has already occurred. [SCN 26-89](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf) and the current [NWS notice list](https://www.weather.gov/notification/) are the controlling public references for transition timing.

The MDL-hosted [NBM Dashboard](https://blend.mdl.nws.noaa.gov/nbm-dashboard) describes an expected-versus-included model view for a selected cycle, region, element, and projection. It explicitly disclaims official NWS and operational status, so treat it only as corroboration of the contributor set. The Nov 4 route audit found a rolling 24-hour date selector backed by 24 cycle-hour pages; the selected 12Z page still showed Nov 2 12Z even though the Nov 3 12Z target remained in the selector horizon. The view was stale and could not verify the target run. See `NBM_DASHBOARD_ROUTE_AUDIT_20261104T022621Z.json`. This dashboard cannot prove first-public or local accepted-receipt timing.

MDL currently documents NBM v5.0 as operational, with a July 28 temperature update. The file guide describes hourly `core` and four-times-daily `qmd` products and their naming/path structure. The exact operational product identity still has to be read from the source objects; a filename alone must not be used to claim RRFS/REFS input lineage. [NBM versions](https://vlab.noaa.gov/web/mdl/nbm-versions), [NBM data download](https://vlab.noaa.gov/web/mdl/nbm-download), and [NBM model inputs](https://vlab.noaa.gov/web/mdl/nbm-model-inputs).

The published NBM MaxT definition covers 12Z through 06Z, an 18-hour window. It does not equal the project’s 24-hour fixed-LST event interval. Treat direct MaxT as interval-mismatched unless its actual product metadata and target mapping prove otherwise. Separately inspect whether hourly Core 2-m temperature can construct the exact fixed-LST maximum and whether a suitable QMD CONUS maximum-temperature distribution exists. Do not silently substitute hourly Core temperature for a calibrated daily-maximum distribution. [NBM weather elements](https://vlab.noaa.gov/web/mdl/nbm-weather-elements), [NBM v5.0 data availability](https://vlab.noaa.gov/web/mdl/nbm-data-availability-v5.0).

## Bounded next step and effort

After this brief is committed, perform one small live source smoke check: inspect directory/index metadata and retrieve only the minimum representative GRIB message bytes needed to establish field, product, valid-time, and grid identity. First estimate request size and available disk; do not launch a historical or continuous collector. Record the retrieval time, status, ETag or equivalent, byte range, SHA-256, decoder identity, and station-grid indices. If the public source has no representative current object, report the gap and wait for the eligible post-transition cycle rather than substituting a parallel or older input regime.

Expected effort is a short bounded metadata/one-message audit plus a later post-transition receipt observation. Any later feature evaluation requires a separate falsifiable predeclaration, frozen baseline and target, causal event-time availability rules, station/regime gates, and an untouched or explicitly exposed evaluation scope before scores are opened.

## Primary references

- NWS [SCN 26-89 PDF](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf)
- NWS [service change notices](https://www.weather.gov/notification/)
- NOAA MDL [NBM versions](https://vlab.noaa.gov/web/mdl/nbm-versions)
- NOAA MDL [NBM data download](https://vlab.noaa.gov/web/mdl/nbm-download)
- NOAA MDL [NBM model inputs](https://vlab.noaa.gov/web/mdl/nbm-model-inputs)
- NOAA MDL [NBM weather elements](https://vlab.noaa.gov/web/mdl/nbm-weather-elements)
- MDL [NBM Dashboard](https://blend.mdl.nws.noaa.gov/nbm-dashboard) — supplementary contributor diagnostic only; it disclaims official and operational status. A Nov 4 route audit found a rolling 24-hour selector with 24 cycle-hour pages and a 12Z page still referencing Nov 2, although the Nov 3 target was within the selector horizon. The dashboard did not verify the target run.
