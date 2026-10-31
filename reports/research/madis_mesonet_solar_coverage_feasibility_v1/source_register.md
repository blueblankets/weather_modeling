# Source Register

| Source | Observed content | Use and limitation |
|---|---|---|
| [MADIS meteorological surface providers](https://madis.ncep.noaa.gov/mesonet_providers.shtml) | Provider-level total and active-site counts; restriction categories; a timestamp for the active-site column. Page says provider table last updated 20 Apr 2021; displayed active-site column timestamp was 29 Oct 2026 13:10 UTC. | Confirms provider-level activity and access categories only. No station coordinates or solar-sensor-by-site mapping. |
| [MADIS dataset restrictions](https://madis.ncep.noaa.gov/madis_restrictions.shtml) | Categories 2, 2*, 3, and 4; National Mesonet and UrbaNet are among datasets with restrictions. Page last updated 24 May 2017. | Confirms restrictions exist; not a current site-level access crosswalk. |
| [MADIS National Mesonet/UrbaNet solar inventory](https://madis.ncep.noaa.gov/nmesonet_solar_radiation.shtml) | Provider-level solar type/cadence rows; page last updated 15 Mar 2017. | Stale provider metadata; no site IDs, coordinates, or current sensor status. |
| [MADIS weekly station-table changes](https://madis-data.ncep.noaa.gov/madisPublic1/data/stations/station.changes) | Text change log for additions, removals, and edits in several decoder station tables. | A delta log, not a complete station inventory; no solar variable flag. |
| [MADIS Integrated Mesonet solar inventory](https://madis.ncep.noaa.gov/mesonet_solar_radiation.shtml) | Provider-level inventory was seen during pre-registration discovery; it is also dated 22 Mar 2017. | Discovery context only. Not used to infer site-level coverage or to pass the preregistered gate. |

## Excluded discovery snippets

General web searches before preregistration returned result snippets with current radiation values from these Iowa Environmental Mesonet pages:

- https://mesonet.agron.iastate.edu/sites/current.php?network=CO_DCP&station=BAWC2
- https://mesonet.agron.iastate.edu/sites/current.php?network=NE_DCP&station=MTRN1
- https://mesonet.agron.iastate.edu/sites/current.php?network=CO_DCP&station=AENC2

The snippets are quarantined and were excluded from all station mapping, gate decisions, and evidence. No direct requests were made to those pages for this experiment.
The post-registration fourth request followed the provider page's weekly station-table link; this substituted the delta log for the registered Integrated Mesonet solar inventory page, which had been viewed during discovery. Request cap and feasibility gate were unchanged.
