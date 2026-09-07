# Additional forecast source inventory v1

Date: 2026-09-07

## Scope

This inventory is a local-only implementation decision. No gcloud commands, paid
cloud compute, paid Wethr endpoint, Open-Meteo historical reconstruction, or
retrospective reanalysis is an acceptable substitute for an archived operational
forecast.

The canonical project catalog is the 20-station file
`configs/intraday_data_foundation_v1_stations.txt`. The canonical full-history
weather-label interval is 2018-07-01 through 2026-06-30. The current production
research path gives special importance to the 05:00 station-local decision.

## Decision

The first tranche is NOAA GFS LAMP/LAV station guidance. NOAA/MDL's official
archive states that hourly all-station LAMP files are available back through
August 2006. Real archive downloads were inspected from July 2018 and June 2025.
The full temperature-bearing archive object is the `HH30z` LAV file. A July 2018
object contains all 20 canonical stations and 25 hourly `TMP` values per station
run. The same compact station product therefore covers the full project period
without downloading a national grid.

For the smallest useful causal tranche, freeze archive hours 08:30, 09:30,
10:30, 11:30, and 12:30 UTC for every month from 2018-07 through 2026-06. This
five-hour union covers the UTC neighborhood needed to select guidance available
before a 05:00 local decision across the project time zones while retaining the
source run itself rather than a preselected downstream feature. That is 480
monthly source objects. Exact source bytes and runtime must be measured by the
frozen-plan inventory before any full collection starts.

Historical archive `Last-Modified` values are metadata about the archived
object, not a certificate of when the operational guidance was first available.
The collector must preserve archive nominal time, parsed model header time,
forecast valid time, HTTP identity, and capture time separately and mark
historical publication availability as uncertified. No downstream backtest may
promote archive mtime to causal receipt time.

## Other candidates

NCEI NAM Grid 218 is a genuine public archive from 2006 to the retirement era
and remains a technically viable second source, provided station/NCSS subsetting
is used. It is not the first tranche because it is much heavier and more similar
to raw NWP already in the project.

Historical GFS MOS and NAM MOS would be attractive compact station-calibrated
sources, but the first-party archive route encountered during this audit required
VLab authentication and no unauthenticated historical listing was proven. They
remain blocked rather than being replaced by current bulletins.

ECCC GDPS/HRDPS do not expose the required full history free online; ECMWF Open
Data retains only a small rolling set of recent runs; and DWD's verified ICON
forecast tree is rolling/current. ICON-DREAM is retrospective and therefore
not an operational-forecast archive. These families are not acceptable
historical substitutes for this task.

## Official sources checked

- NOAA/MDL LAMP archived bulletins: https://vlab.noaa.gov/web/mdl/lamp-archived-bulletins
- NOAA/MDL LAMP archive data: https://lamp.mdl.nws.noaa.gov/lamp/Data/archives/
- NOAA/MDL LAMP documentation: https://vlab.noaa.gov/web/mdl/lamp
- NOAA/NCEI NAM: https://www.ncei.noaa.gov/products/weather-climate-models/north-american-mesoscale
- NOAA NAM public cloud registry: https://registry.opendata.aws/noaa-nam/
- ECMWF Open Data: https://www.ecmwf.int/en/forecasts/datasets/open-data
- ECMWF Open Data files: https://data.ecmwf.int/forecasts/
- ECCC GDPS: https://eccc-msc.github.io/open-data/msc-data/nwp_gem_global/readme_gem_global_en/
- ECCC HRDPS: https://eccc-msc.github.io/open-data/msc-data/nwp_hrdps/readme_hrdps_en/
- DWD ICON operational tree: https://opendata.dwd.de/weather/nwp/icon/
- DWD ICON-DREAM description: https://opendata.dwd.de/climate_environment/REA/ICON-DREAM-EU/Readme_intro_ICON.pdf

