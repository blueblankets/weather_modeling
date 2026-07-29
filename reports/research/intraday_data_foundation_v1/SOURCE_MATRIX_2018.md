# Intraday Data Foundation: 2018 Source Matrix

Updated: 2026-07-29

## Scope

The requested foundation spans January 2018 through June 2026 for the 20
versioned settlement stations. "Every model issuance" means every archived
operational run needed to reconstruct station-level intraday forecast state.
It does not mean retaining every full CONUS or global GRIB object.

Every collector must retain source URL/object identity, HTTP metadata when
available, retrieval time, raw SHA-256, requested and embedded station/time
identity, parser version, status, and a machine-readable missing reason.

## Exact Source Matrix

| Layer | Intended archive | 2018 availability | Canonical output | Current state |
|---|---|---|---|---|
| HRRR | NOAA native HRRR archive plus University of Utah HRRR-Zarr | Native archive begins in 2014; compact Zarr forecast runs begin 2018-07-12 13Z | Every hourly run, all archived leads, station-grid values, source metadata and payload hashes | Compact 20-station every-cycle collector is validated and running in cloud for 2018-07-12 through 2026-06-30; January through 2018-07-12 12Z still requires NOAA-native extraction |
| RAP | NOAA RAP AWS Grid 130, NCEI THREDDS Grid 130, and NCEI HAS tape bundles | RAP forecasts are inventoried by NCEI back to 2012; AWS begins partially in 2021 | Every hourly run, its version-correct 0-21/0-39/0-51h leads, 20 station-grid values and source lineage | Exact union-source route inventory and resumable AWS Grid-130 collector are implemented. A real 22-lead/20-station cycle passed end-to-end decode and resume tests. The corrected 2018-2026 inventory is running; pre-cloud tape orders remain gated on its final exact byte count |
| GFS | NCAR/NSF GDEX d084001 operational GFS archive | Available from 2018 | Four daily runs, 0-48h three-hourly leads, 20 station-grid values and source lineage | GDEX collector is validated and running in cloud; 2,877/12,412 cycles were terminal and all were successful at the 2026-07-29 20:42Z checkpoint |
| GEFS operational | NOAA operational GEFS AWS archive | Four daily operational cycles are available back to 2018 with versioned layouts | All control/perturbed members and native 0-48h leads at 20 station-grid points, with index/range/object lineage | Collector validated on legacy and GEFSv12 cycles and launched in cloud: 12,412 cycles and 5,193,856 member-lead projections |
| GEFSv12 reforecast | NOAA GEFS retrospective archive | Available for 2000-2019; once-daily 00Z, normally five members, weekly eleven members | Separate reforecast dataset with explicit non-operational identity | Not implemented; valid for weather-model training, not a substitute for intraday operational snapshots |
| ASOS Page 1/Page 2/five-minute | Direct NOAA NCEI station-month archive | Available with station/product-specific gaps | Immutable compressed source payload and terminal record per station/product/month | 2018-01 through 2026-06 collected for settlement stations; 5,852 source files, 267 source-not-listed keys, and one source-invalid key |
| Full METAR/SPECI | NOAA LCD annual CSV `HourlyRemarks`/report type; MADIS as a second raw-message source where needed | Available | Raw message, report type, observation time, source revision identity and ingest time | NOAA LCD annual payload collection is complete for the frozen settlement/neighbor catalog: 714 successful station-year payloads and six explicit source-not-listed keys |
| Nearby airports | Frozen graph derived from NOAA LCD station list and HOMR history | Available | Versioned settlement-to-neighbor mapping plus the same ASOS/METAR bronze records | Three long-lived NOAA LCD neighbors per settlement station are frozen; HOMR returned 68 complete histories and 12 explicit source-no-data records |
| GOES cloud | NOAA GOES-16/17/18 ABI cloud and radiance archives | GOES-16 archive spans early 2018 onward; GOES-West satellite changes must be explicit | Regional source-object lineage plus cropped arrays and versioned cloud features | Not implemented |
| LAX NDBC | NOAA NDBC historical files, including 46025 and 46221 where variables and dates exist | 46025 has 2018 standard meteorological history | Raw annual/monthly files and parsed water/air/wind observations with QC flags | Source collection is complete: 16 successful objects and two explicit source-not-listed keys |
| LAX PORTS | NOAA CO-OPS Data API and Los Angeles/Long Beach PORTS station catalog | Product-specific availability is explicitly inventoried | Raw API response, station/product/date identity and QC flags | Source collection is complete: 332 successful station/product/month responses, 76 explicit source-no-data keys, and one successful catalog object |
| LCD labels | NOAA NCEI LCDv2 annual station files | Available | Raw annual files, exact daily maximum label, report lineage and revision audit | Annual source payload collection is complete; parsed-label and revision-chain audit remains |
| NWS CLI | NCEI SRRS/AIRS text-product archive | Available through archive requests; revisions and issue times must be retained | Original CLI products and revision chain | Not implemented as a complete automated backfill |
| HOMR | NOAA NCEI HOMR JSON web service with `date=all` | Available | Full identifier, location, equipment and reporting-history response per station | Implemented for the frozen settlement and neighbor station catalog in the active auxiliary collection |

## Verified Archive Facts

1. HRRR is hourly and NOAA documents cloud archive coverage since 2014.
2. RAP is hourly. Standard cycles end at f21; 03/09/15/21Z cycles changed
   from f21 to f39 at 2018-07-11 12Z and to f51 at 2020-12-02 12Z. The AWS
   `wrfprs` product uses an ecCodes-unsupported local grid template, so the
   collector uses the official `awp130pgrb` Grid-130 product instead.
3. Representative 2018 GFS objects are absent from the current NOAA cloud
   layout, but GDEX d084001 supplies the operational archive and a working
   station-subset service.
4. NOAA's operational GEFS archive has three relevant layouts: a flat
   1-degree/21-member layout through 2018-07-26, a foldered
   1-degree/21-member layout through 2020-09-23 06Z, and the
   0.5-degree/31-member GEFSv12 layout from 2020-09-23 12Z. The separate
   GEFSv12 reforecast archive remains non-operational and is not substituted.
5. NCEI LCD documents that `HourlyRemarks` retains the original
   ICAO-standardized METAR text and identifies report type.
6. GOES satellite identity must be time-varying. GOES-16 covers early 2018
   onward, while GOES-17 and GOES-18 cover later western operations.
7. LAX marine sources are product-specific. NDBC 46025 has 2018 historical
   standard meteorological data; no PORTS variable is considered available
   until the CO-OPS inventory confirms its station/product period.
8. NCEI's object named `asos-1min-pg2-KSEA-202111.dat` contains November 2020
   rows in its payload prefix. It is retained as an explicit source-invalid
   November 2021 gap and must never be accepted or relabeled as 2021 data.

## Next Execution Boundary

1. Finish and audit the active HRRR-Zarr, GDEX GFS, and operational GEFS
   cloud checkpoints; retain explicit source gaps rather than imputing them.
2. Add NOAA-native HRRR extraction for 2018-01-01 through the first Zarr
   forecast cycle.
3. Finish the exact RAP union-source inventory, launch the validated AWS
   Grid-130 collector when VM quota frees, and submit only the residual NCEI
   HAS tape orders after explicit authorization.
4. Implement GOES regional crops/features with explicit GOES-16/17/18
   transitions and source-object lineage.
5. Parse and revision-audit settlement labels from the collected LCD payloads,
   then run the final cross-layer coverage and package-size audit.
6. Keep operational GEFS and GEFSv12 reforecast in separate namespaces and
   separate model features.
