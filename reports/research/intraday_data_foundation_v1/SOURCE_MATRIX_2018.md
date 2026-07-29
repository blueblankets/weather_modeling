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
| HRRR | NOAA HRRR AWS archive | Available; operational hourly archive begins in 2014 | Every run, relevant forecast leads, station-grid values, GRIB byte ranges, archive metadata and hashes | Existing collector handles source-certified HRRR but only 00/06/12/18 cycles and a short date range |
| RAP | NOAA RAP AWS/NCEI archive | RAP period begins in 2012; historical object layout must be probed by date/version | Every run, relevant leads, station-grid values and source lineage | Not implemented |
| GFS | NOAA NCEI operational model archive plus NOAA cloud where present | GFS exists, but representative 2018 objects are absent from the current NOAA GFS cloud path | Four daily runs, relevant leads, station-grid values and source lineage | Existing collector works for recent NOAA cloud objects; 2018 NCEI path not implemented |
| GEFS operational | NOAA operational GEFS archive | A uniform four-daily operational member archive back to 2018 is not yet established | Member-level station trajectories with operational run identity | Not implemented; must not be silently replaced |
| GEFSv12 reforecast | NOAA GEFS retrospective archive | Available for 2000-2019; once-daily 00Z, normally five members, weekly eleven members | Separate reforecast dataset with explicit non-operational identity | Not implemented; valid for weather-model training, not a substitute for intraday operational snapshots |
| ASOS Page 1/Page 2/five-minute | Direct NOAA NCEI station-month archive | Available with station/product-specific gaps | Immutable compressed source payload and terminal record per station/product/month | 2018-01 through 2026-06 collected for settlement stations; 5,852 source files, 267 source-not-listed keys, and one source-invalid key |
| Full METAR/SPECI | NOAA LCD annual CSV `HourlyRemarks`/report type; MADIS as a second raw-message source where needed | Available | Raw message, report type, observation time, source revision identity and ingest time | Not implemented |
| Nearby airports | Frozen graph derived from NOAA LCD station list and HOMR history | Available | Versioned settlement-to-neighbor mapping plus the same ASOS/METAR bronze records | Graph and collection not implemented |
| GOES cloud | NOAA GOES-16/17/18 ABI cloud and radiance archives | GOES-16 archive spans early 2018 onward; GOES-West satellite changes must be explicit | Regional source-object lineage plus cropped arrays and versioned cloud features | Not implemented |
| LAX NDBC | NOAA NDBC historical files, including 46025 and 46221 where variables and dates exist | 46025 has 2018 standard meteorological history | Raw annual/monthly files and parsed water/air/wind observations with QC flags | Not implemented for LAX |
| LAX PORTS | NOAA CO-OPS Data API and Los Angeles/Long Beach PORTS station catalog | Product-specific availability must be inventoried, not assumed | Raw API response, station/product/date identity and QC flags | Not implemented |
| LCD labels | NOAA NCEI LCDv2 annual station files | Available | Raw annual files, exact daily maximum label, report lineage and revision audit | Existing source-certified collector is limited to three stations and a frozen short panel |
| NWS CLI | NCEI SRRS/AIRS text-product archive | Available through archive requests; revisions and issue times must be retained | Original CLI products and revision chain | Not implemented as a complete automated backfill |
| HOMR | NOAA NCEI HOMR JSON web service with `date=all` | Available | Full identifier, location, equipment and reporting-history response per station | Not implemented |

## Verified Archive Facts

1. HRRR is hourly and NOAA documents cloud archive coverage since 2014.
2. RAP is hourly, but the current NOAA RAP cloud object's historical naming
   cannot be inferred from the recent layout; date/version probes are required.
3. Representative 2018 GFS objects return HTTP 404 in both the old-looking and
   current NOAA cloud layouts. Historical GFS must use NCEI's operational model
   archive where the cloud bucket has no object.
4. NOAA's GEFSv12 retrospective archive is not the historical operational
   intraday feed: it is once daily and has fewer members.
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

1. Generalize the NOAA model collector to every archived HRRR issuance and add
   RAP, then implement NCEI historical GFS fallback.
2. Generalize the LCD collector to all settlement stations and freeze nearby
   airport mappings from official station metadata.
3. Collect full METAR/SPECI and HOMR in the same observation VM family.
4. Implement LAX NDBC/PORTS as an independent coastal collection.
5. Implement GOES regional crops last because it has the largest object count
   and requires versioned satellite/product transitions.
6. Keep operational GEFS and GEFSv12 reforecast in separate namespaces and
   separate model features.
