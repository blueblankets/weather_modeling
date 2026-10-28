# MADIS Historical METAR Archive Feasibility

Status: **SOURCE ACCESS AND TIMING FEASIBILITY ONLY**

Audit date: **2026-10-28** · Experiment: `aviation_neighbor_metar_v1`

## Finding

NOAA's Meteorological Assimilation Data Ingest System (MADIS) is a plausible
secondary historical METAR source. Its documentation describes a saved
real-time archive dating to 2001, including U.S. METAR observations, and
real-time METAR processing every five minutes. However, the published METAR
surface schema lists observation time, report type, raw METAR, weather values,
and QC fields without a per-report receipt-time variable. The public viewer
labels receipt-time filtering as real-time only. The reviewed documentation
therefore does not establish historical first-availability lineage.

This is a feasibility screen, not a confirmation that MADIS archive files are
available for the frozen graph or that they preserve original receipt times.
No account request, archive download, feature construction, score, or market
comparison was performed.

## First-ingest archive claim and unresolved interface

The MADIS meteorological-surface overview adds an important qualification: it
says reports arriving more than two hours after observation time are processed
in daily recovery, and that users can retrieve a dataset from the time it was
first ingested by MADIS. The public surface viewer, however, labels
receipt-time filtering as real-time only and requires nominal time `0` for that
filter. Its historical mode selects by nominal time, and its documented output
columns contain observation time but no receipt/first-ingest timestamp. The
MADIS API overview likewise documents selecting datasets by nominal year/day/
hour, but does not explain a historical first-ingest query.

These statements leave a potentially useful archive capability that still
needs a small, direct verification. The documentation does not establish that
a saved METAR can be queried as-of a past ingest time, that its original
ingest timestamp is returned, or that daily recovery revisions can be
distinguished from the first version. Until those details are demonstrated
against an authorized sample, historical first-availability remains
unresolved and the source must not be scored as if its record timestamps were
availability times.

The official v4.7 release notes describe receipt-time filtering as a
real-time-data feature, while the package README describes archive access as
available to registered MADIS users by request. These materials strengthen the
conclusion that the public viewer/API documentation does not provide a
historical as-of query. The surface overview's first-ingest statement remains
an unresolved archive capability, not evidence that historical receipt times
are exposed to this experiment.

## Timing implications

MADIS says observations arrive asynchronously and its current and previous
hour are processed every five minutes. Its documentation describes late reports
arriving more than two hours after observation time as entering a daily recovery
process. These are system processing rules; they do not prove the receipt time
of any historical report or that a given report was present in a live decision
feed by a selected cutoff.

The archive can only become a permissible development source if an inspected
sample demonstrates the needed station coverage, report/source identity, QC
fields, and historical receipt-time or other approved availability lineage.
If it does not, the owning experiment must keep its existing causal gate and
record `NO_SCORE` unless it freezes another defensible development mapping.

## Suggested bounded next check

If the experiment owner already has authorized MADIS archive access, inspect a
small sample covering the eight target airports and a few frozen neighbors.
Verify whether the sample can be queried at an earlier ingest cutoff, which
timestamps survive in archived records, and how late-recovery rows are
represented. Without that access and evidence, MADIS is not ready for
retrospective point-in-time development and the existing `NO_SCORE` gate
applies. Do not request new access or download the full development interval as
part of this feasibility audit.

## Sources

- [MADIS METAR data and processing schedule](https://madis.ncep.noaa.gov/madis_metar.shtml)
- [MADIS meteorological-surface schedule and first-ingest archive statement](https://madis.ncep.noaa.gov/madis_sfc.shtml)
- [MADIS saved-real-time database description](https://madis.ncep.noaa.gov/madis_database.shtml)
- [MADIS METAR variables and fields](https://madis.ncep.noaa.gov/sfc_metar_variable_list.shtml)
- [MADIS public surface viewer](https://madis-data.ncep.noaa.gov/public/sfcdumpguest.html)
- [MADIS surface viewer help and receipt-time filter constraints](https://madis-data.ncep.noaa.gov/sfcdump_help.html)
- [MADIS API system description](https://madis-data.ncep.noaa.gov/madis_api_descrip.shtml)
- [MADIS v4.7 release notes](https://madis-data.ncep.noaa.gov/doc/RELEASE_NOTES)
- [MADIS v4.7 package README and archive access requirements](https://madis-data.ncep.noaa.gov/doc/README)
- [MADIS data access application](https://madis.ncep.noaa.gov/data_application.shtml)
