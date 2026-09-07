# External NOAA source feasibility audit

Date: 2026-09-06

Status: **PUBLIC PRODUCT PATHS VERIFIED; HISTORICAL 05:00 CAUSAL COVERAGE NOT YET QUALIFIED**

This document fills the external-source portion omitted from the worker audit.
It establishes product and archive feasibility only. No new forecast bytes
were downloaded and no model was scored.

## NBM probabilistic maximum temperature

- NOAA publishes daily operational NBM archives, including the probabilistic
  NBP text product at a date/cycle-specific path. NOAA notes that older monthly
  archives are no longer maintained, while operational daily paths remain the
  recommended archive.
- NBM v4.3 became operational on 2025-05-27. NBM v5.0 became operational in
  early May 2026, and v5.0.14 changed temperature quantile mapping on
  2026-07-28. The present 2025-09 through 2026-06 V6 research period therefore
  crosses at least the v4.3/v5.0 boundary and must not be treated as one
  stationary calibration regime.
- NBM probabilistic text products contain maximum/minimum-temperature means,
  percentiles, and standard deviations for supported domains/cycles. Exact
  station presence, valid-period mapping, and which issuance is demonstrably
  available by each station's 05:00 decision still require a small sample
  decode.
- Decision: highest-priority new probability-source feasibility sample, but a
  separate experiment from the existing deterministic NBM v4.1 repair.

Official references:

- https://vlab.noaa.gov/web/mdl/nbm-text-archives
- https://vlab.noaa.gov/web/mdl/nbm-text-products
- https://vlab.noaa.gov/web/mdl/nbm-versions
- https://www.weather.gov/notification

## GFS MOS direct MaxT

- NOAA's short-range MAV guidance is generated from 00, 06, 12, and 18 UTC
  GFS cycles and covers forecast hours 6-72 for more than 1,500 stations.
- The product has a direct station MaxT field. NOAA defines the daytime
  maximum predictand over 07:00-19:00 local standard time, so it is a predictor
  rather than the full settlement-day label.
- Current operational files follow date/cycle-specific names such as
  `gfsmos.YYYYMMDD/mdl_gfsmav.tCCz`; the public operational location is short
  retention. The official pages found station-history material but did not
  establish a simple complete 2025-2026 public archive with contemporaneous
  receipt timestamps.
- Decision: useful direct-MaxT benchmark, but blocked until an exact historical
  archive and 05:00 issuance/availability contract are demonstrated.

Official references:

- https://vlab.noaa.gov/web/mdl/mav-card
- https://vlab.noaa.gov/web/mdl/short-range-gfs-mos
- https://www.weather.gov/media/mdl/mdltpb05-05.pdf

## LAMP hourly station temperature

- NOAA publishes station LAMP hourly and archived bulletins; the archive page
  reports coverage back through August 2006.
- LAMP is updated hourly and provides observation-conditioned station
  temperature guidance. A daily maximum would have to be derived from its
  hourly trajectory rather than read as the exact full-day settlement MaxT.
- Historical cycle files make a narrow sample plausible, but archive presence
  alone does not prove the exact publication time of every historical file.
- Decision: secondary benchmark after current-run residuals, because much of
  its information mechanism is deliberately approximated by those residuals
  and LAMP-family guidance also overlaps NBM.

Official references:

- https://vlab.noaa.gov/web/mdl/lamp-archived-bulletins-year
- https://vlab.noaa.gov/web/mdl/lamp-data-availability
- https://vlab.noaa.gov/web/mdl/lamp-documentation

## NDFD

- NCEI provides NDFD historical access, including WMO-header coverage from
  2004 onward and cloud-organized data from 2020 onward.
- NDFD represents official forecast grids from WFO/NCEP contributions. Its
  overlap with NBM and its own forecast-window/operator semantics reduce its
  priority for this project.
- Decision: archive feasible, but defer unless a small extraction is nearly
  free and shows information not already represented by NBM.

Official references:

- https://www.ncei.noaa.gov/products/weather-climate-models/national-digital-forecast-database
- https://www.ncei.noaa.gov/thredds/catalog/model/ndfd.html

## Recommended acquisition order

1. Repair and score the already-collected deterministic NBM v4.1 experiment,
   provided immutable-byte equivalence resolves the identity binding.
2. Decode a tiny NBM probabilistic sample covering one station on both sides of
   the v4.3/v5.0 boundary; prove field semantics and 05:00 availability before
   any broad collection.
3. Resolve GFS MOS historical archive/issuance evidence before downloading.
4. Sample LAMP only after the project's own current-run residual experiment.
5. Defer NDFD.

