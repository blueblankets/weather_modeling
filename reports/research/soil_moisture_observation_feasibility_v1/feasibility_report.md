# Causal Land-Surface Moisture Feasibility for Daily-High Forecasts

**Experiment:** `soil_moisture_observation_feasibility_v1`  
**Board task:** #31  
**Research handle:** Researcher 2
**Branch/base:** `codex/soil-moisture-observation-feasibility-v1` / `392209f8e69b4a2e01093180af1d79dc76b13c3c`  
**As-of:** 2026-10-31 UTC

## Finding

There is a narrow **prospective source-capture lead**, but no causal retrospective soil-moisture feature is ready to score. The public NRCS AWDB endpoint returned recent hourly soil-moisture observations for three of four nearby stations in one bounded read. The closest NRCS stations are within 50 km for only four of the 20 target markets, and distance alone does not establish airport representativeness. No model score, feature tuning, or Kalshi comparison was run.

Current SMAP L4 and NLDAS values should not be replayed as if the latest historical values were available at each old decision. Their products have multi-day delays and documented version/reprocessing changes; this review did not establish an auditable event-time vintage archive for the project panel. A future evaluation needs either a source-native vintage with publication history or contemporaneous request/response receipts, then a separate preregistered feature test.

## Scope and prior evidence

The spatial screen uses the 20 airports and coordinates in [`configs/geographic_rich_native_transfer_v1.json`](../../../configs/geographic_rich_native_transfer_v1.json). This is a source-feasibility screen only. It does not open or score sealed labels, choose a trading hour, or test a forecast feature.

The C1+B input schema at the base commit has 29 ordered model fields and no explicit soil-moisture column. Its SHA-256 is `b856bd4b2471bc9a563bee04567d1cefb8b43a9d9204953a8791dc3812c4ec8c`. It does contain temperature/dewpoint, wind/cloud, solar, forecast-residual, and LAV-related inputs. The missing field establishes that soil moisture is not an explicit input; it does **not** establish that the state is unrepresented indirectly or would add predictive value.

## Product and causal-availability screen

| Source | Product/state examined | Timing and access | Feasibility result |
|---|---|---|---|
| NASA SMAP L4 | `SPL4SMGP` Version 8; 3-hour, 9-km surface/root-zone soil moisture; HDF5; 2015–present | A free Earthdata Login is required. NSIDC reports mean production latency of 2 days 15 hours 53 minutes. The product page currently says L4 data for 14 May–28 July 2026 are being reprocessed and will be replaced. | Too delayed for same-day use, and the ongoing reprocessing makes latest values for part of the project period unsuitable as an event-time vintage. A lagged, prospective feature remains a hypothesis only. |
| NASA NLDAS-2 | Hourly land-model state; Noah is the relevant soil-water/surface-energy family | NASA reports roughly 3–4 days of current latency. NLDAS-2 has documented retrospective reprocessing for 2022-08-01 through 2024-03-01; the GRIB-1 version stopped daily updates after 2024-08-01, with users directed to Version 2.0 NetCDF. | Product identity and lag can be narrowed, but this review did not find decision-time receipts or a vintage archive proving which values were available at each historical forecast decision. No retrospective score. |
| NRCS SCAN / Tribal SCAN | Public AWDB station observations; hourly soil-moisture (`SMS`) sensors at several depths | The official station page describes over 200 SCAN sites focused on agricultural areas. The public AWDB request used here required no credentials and returned hourly values. AWDB’s guide describes inserted/updated data retrieval; the current public report warns that records are subject to revision. | A one-time current-data smoke succeeded for 3/4 nearby stations. This supports prospective receipt capture for a narrow subset, not retrospective event-time replay or general coverage. |

NSIDC’s latency table reports `SPL4SMGP`’s mean production delay; NASA describes NLDAS-2 as near-real-time at about a four-day lag and documents model outputs and version handoff. [NSIDC latency table](https://nsidc.org/data/user-resources/help-center/what-are-latencies-smap-radiometer-data-sets), [SMAP L4 Version 8 product page](https://nsidc.org/data/spl4smgp/versions/8), [NASA NLDAS FAQ](https://ldas.gsfc.nasa.gov/faq/NLDAS), [NASA NLDAS-2 model data](https://ldas.gsfc.nasa.gov/nldas/nldas-2-model-data), [NASA NLDAS update and reprocessing notice](https://ldas.gsfc.nasa.gov/nldas/news/nldas-2-grib-1-files-no-longer-updated-1-august-2024).

The SMAP Version 8 page was checked on 2026-10-31 UTC. Its reprocessing notice covers 14 May–28 July 2026, overlapping the project’s April–June geographic-holdout season. NASA’s notice says NLDAS-2 collections were reprocessed for 2022-08-01 through 2024-03-01 and distinguishes the discontinued GRIB-1 stream from the continuing Version 2.0 NetCDF stream. These notices establish version churn; they do not prove that every older version is unavailable. They do mean that a current retrospective file cannot be presumed to equal the data available at an old decision.

### CMR record timing follow-up (2026-10-31)

The public NASA Common Metadata Repository (CMR) UMM-G response exposes each current granule's `ProductionDateTime`, provider `Insert`/`Update` dates, CMR revision date, and native granule identity. I captured three metadata-only responses for a historical Version 8 interval, a recent Version 8 interval, and the same historical interval in Version 7. The raw response bodies and request identities are in [`source_receipts/cmr_asof_20261031T0303Z/`](source_receipts/cmr_asof_20261031T0303Z/); the receipt manifest SHA-256 is `68b4c33b1997f26dabb0818bd61e73964bb36b2d1858a3a58bb5a4ff127fd7fe`.

| Query | CMR result | Timing evidence |
|---|---|---|
| V8 (`SPL4SMGP`, version `008`), 2025-06-30 21:00–2025-07-01 00:00 UTC | Three current records, each CMR revision 1; the exact 21:00–00:00 granule is `Vv8012` | That granule's valid interval ended 2025-07-01 00:00 UTC, but its current file was generated 2026-09-23 12:44:14 UTC and inserted 2026-10-09 15:07:43.170 UTC. The CMR revision is dated 2026-10-09 15:07:54.722 UTC. |
| V7 (`SPL4SMGP`, version `007`), same historical interval | Zero records returned by the bounded CMR query | This is a query result for the sampled interval, not proof that no separate archive or local copy exists. |
| V8 (`SPL4SMGP`, version `008`), 2026-10-27 21:00–2026-10-28 06:00 UTC | Five current records, all `Vv8013` | Across these records, generation occurred 46 hours 45 minutes to 62 hours 7 minutes after each valid interval ended. CMR insertion followed generation by about 12–22 minutes. |

NSIDC's 2026-10-23 update notice identifies new minor versions `Vv8012` and `Vv8013` for data beginning 2023-08-01. That is consistent with the sampled 2025 granule being a later reprocessed/current record. The CMR `Insert` field is provider metadata-ingest timing, while `ProductionDateTime` is product-generation timing; neither is a receipt proving that the data payload was successfully downloadable at that historical time. The result therefore sharpens, but does not overturn, the no-retrospective-replay conclusion: the current CMR catalog does not supply an as-of 2025 payload version for the sampled interval. The recent records show a possible prospective lagged source, but prospective use would still require locally timestamped successful retrievals and version/hash capture. No data payload was downloaded and no model was scored. [NSIDC SMAP L4 update notice](https://nsidc.org/data/data-programs/nsidc-daac/data-updates), [CMR provider-date definitions](https://wiki.earthdata.nasa.gov/spaces/CMR/pages/135834714/Provider+Dates), [CMR search API](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html).

## Station coverage across 20 target markets

The official active SCAN inventory listed 210 stations on 2026-10-30; the linked Tribal SCAN metadata listed 16. I calculated great-circle distance from each configured airport to the nearest listed station. The SCAN inventory publishes coordinates rounded to 0.01 degree, so the distances are approximate. Hourly `SMS` sensor metadata was verified for each of the 20 nearest-site records. The table omits land-cover, soil-type, elevation-difference, and upwind representativeness checks; it is not a feature-assignment map.

| Airport | Nearest station | Network | Distance (km) | Station elevation (ft) | Hourly SMS depths (in) |
|---|---|---:|---:|---:|---|
| KATL | Watkinsville #1 | SCAN | 96.0 | 760 | -2, -4, -8, -20, -40 |
| KBOS | Narragansett - Tribal SCAN | Tribal SCAN | 128.3 | 40 | -4, -8, -20 |
| KDCA | Powder Mill | SCAN | 25.6 | 110 | -2, -4, -8, -20, -40 |
| KDEN | CPER | SCAN | 107.2 | 5,340 | -2, -4, -8, -20, -40 |
| KHOU | Prairie View #1 | SCAN | 83.8 | 280 | -2, -4, -8, -20, -40 |
| KLAX | Stubblefield | SCAN | 150.7 | 3,020 | -2, -4, -8, -20, -40 |
| KMIA | Everglades ARS | SCAN | 41.1 | 10 | -2, -4 |
| KNYC | Narragansett - Tribal SCAN | Tribal SCAN | 194.6 | 40 | -4, -8, -20 |
| KPHL | Mahantango Ck | SCAN | 150.2 | 720 | -2, -4, -8, -20, -40 |
| KPHX | Walnut Gulch #1 | SCAN | 263.2 | 4,500 | -2, -4, -8, -20, -40 |
| KSEA | Lind #1 | SCAN | 286.5 | 1,660 | -2, -4, -8, -20, -40 |
| KSFO | Vallecitos | SCAN | 196.5 | 1,620 | -2, -4, -8, -20, -40 |
| KAUS | Riesel | SCAN | 163.2 | 550 | -2, -4, -8, -20, -40 |
| KMDW | Pokégnek Bodéwadmik Dbë gnen | Tribal SCAN | 131.8 | 730 | -4, -8, -20 |
| KDFW | Stephenville | SCAN | 131.8 | 1,310 | -2, -4, -8, -20, -40 |
| KLAS | Lovell Summit | SCAN | 41.6 | 6,600 | -2, -4, -8 |
| KMSP | Crescent Lake #1 | SCAN | 81.9 | 970 | -2, -4, -8, -20, -40 |
| KMSY | Tnc Fort Bayou | SCAN | 156.8 | 40 | -2, -4, -8, -20, -40 |
| KOKC | Fort Reno #1 | SCAN | 42.7 | 1,380 | -2, -4, -8, -20, -40 |
| KSAT | Uvalde | SCAN | 128.8 | 930 | -2, -4, -8, -20, -40 |

Four airports have a listed site within 50 km; seven are within 100 km. The close-site count overstates usable coverage: for example, the nearest site to KLAS is 6,600 ft at Lovell Summit, and the KMIA site is in the Everglades. Proximity alone is not evidence that a point soil measurement represents the airport’s surface or forecast grid cell. The source receipts and derived distance table are in this report directory. [USDA SCAN overview and station inventory](https://www.nrcs.usda.gov/resources/data-and-reports/soil-climate-analysis-network), [active SCAN list as of 2026-10-30](https://wcc.sc.egov.usda.gov/nwcc/yearcount?counttype=statelist&network=scan&state=), [Tribal SCAN metadata report](https://wcc.sc.egov.usda.gov/reportGenerator/view/customMultiTimeSeriesGroupByStationReport/daily/start_of_period/network%3D%22CSCAN%22%20AND%20outServiceDate%3D%222100-01-01%22%7Cname/-6%2C0/name%2CstationId%2Cstate.code%2Ccounty.name%2Celevation?fitToScreen=false).

## Bounded live AWDB smoke

At request start **2026-10-30 23:04:01 UTC**, I made one anonymous GET for 2-inch (`SMS:-2:1`) hourly values over 2026-10-28 00:00 through 2026-10-30 23:00 at four nearest-site stations. The response was 25,386 bytes, HTTP 200, with saved-body SHA-256 `ce6cdcb4ac6087a99dd7e6d1ba2367ded3ebc21cdb08dc74e99943452239b8e2`. The response had no ETag or Last-Modified header.

| Station | Returned values / nonmissing | Latest observation at request start |
|---|---:|---:|
| Powder Mill (2049:MD:SCAN) | 66 / 66 | 22:00 UTC; 64 minutes old |
| Everglades ARS (2051:FL:SCAN) | 66 / 66 | 22:00 UTC; 64 minutes old |
| Lovell Summit (2146:NV:SCAN) | 62 / 62 | 22:00 UTC; 64 minutes old |
| Fort Reno #1 (2022:OK:SCAN) | 65 / 0 | No nonmissing value in the window |

This is one source smoke, not a latency guarantee or coverage estimate. NRCS describes SCAN/Tribal SCAN as agricultural monitoring sites and says a typical site measures soil moisture at multiple depths. Its service guide documents hourly/instantaneous readings and an inserted-or-updated-since method. The current response exposes observation times and values; it does not supply an event-time publication/ingestion timestamp, and the request headers supplied no entity/version validator. The NRCS report generator marks AWDB data provisional and subject to revision. A request receipt captured now can establish prospective availability; it cannot reconstruct past receipts. [NRCS AWDB Web Service User Guide](https://www.nrcs.usda.gov/sites/default/files/2023-03/AWDB%20Web%20Service%20User%20Guide.pdf), [NRCS report data-revision notice](https://wcc.sc.egov.usda.gov/reportGenerator/view/customMultiTimeSeriesGroupByStationReport/daily/start_of_period/network%3D%22CSCAN%22%20AND%20outServiceDate%3D%222100-01-01%22%7Cname/-6%2C0/name%2CstationId%2Cstate.code%2Ccounty.name%2Celevation?fitToScreen=false).

The raw responses, station metadata, request URLs, capture times, and hashes are preserved under [`source_receipts/`](source_receipts/). The derived coverage table is [`nearest_station_distances.csv`](nearest_station_distances.csv); the sample count and observation-age summary is [`live_sample_summary.json`](live_sample_summary.json).

## Decision and next gate

- Do not score present-day SMAP, NLDAS, or AWDB historical values as point-in-time features unless an immutable source vintage and its publication/availability time can be bound to every decision.
- CMR's current granule metadata can bind product-generation and provider-insertion dates, but those fields are not successful payload-download receipts. In the sampled 2025 interval the current V8 granule was produced and inserted in 2026, so it cannot serve as that event's as-of input.
- Treat the C1+B schema check as novelty evidence only. Incremental value versus the existing weather and dewpoint/wind/cloud/solar state is unknown.
- A separate prospective study may capture AWDB responses and receipt timestamps for predeclared target sites. Before any scoring, freeze station selection, depth, source-time cutoff, quality/missingness rule, feature definition, decision schedule, target settlement, comparison model, and held-out window. Keep weather scoring separate from executable Kalshi comparison.
- No current project model score, market edge, or priority change follows from this feasibility result. No tests were added or run.

## Primary references

- [SMAP L4 Version 8 product and current reprocessing notice](https://nsidc.org/data/spl4smgp/versions/8)
- [NSIDC SMAP L4 minor-version update notice](https://nsidc.org/data/data-programs/nsidc-daac/data-updates)
- [NASA CMR provider-date definitions](https://wiki.earthdata.nasa.gov/spaces/CMR/pages/135834714/Provider+Dates)
- [NASA CMR Search API documentation](https://cmr.earthdata.nasa.gov/search/site/docs/search/api.html)
- [SMAP product latency table](https://nsidc.org/data/user-resources/help-center/what-are-latencies-smap-radiometer-data-sets)
- [NASA NLDAS current status and latency](https://ldas.gsfc.nasa.gov/nldas)
- [NASA NLDAS-2 FAQ](https://ldas.gsfc.nasa.gov/faq/NLDAS)
- [NASA NLDAS-2 data versions and reprocessing](https://ldas.gsfc.nasa.gov/nldas/nldas-2-model-data)
- [USDA NRCS SCAN overview](https://www.nrcs.usda.gov/resources/data-and-reports/soil-climate-analysis-network)
- [USDA AWDB Web Service User Guide](https://www.nrcs.usda.gov/sites/default/files/2023-03/AWDB%20Web%20Service%20User%20Guide.pdf)
