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

If the owner chooses to pursue MADIS, request access to the saved-real-time
METAR archive and inspect a small sample covering the eight target airports
and a few frozen neighbors. First verify which timestamps survive in archived
records and how late-recovery rows are represented. Do not download the full
development interval until that check answers the timing question.

## Sources

- [MADIS METAR data and processing schedule](https://madis.ncep.noaa.gov/madis_metar.shtml)
- [MADIS saved-real-time database description](https://madis.ncep.noaa.gov/madis_database.shtml)
- [MADIS METAR variables and fields](https://madis.ncep.noaa.gov/sfc_metar_variable_list.shtml)
- [MADIS public surface viewer](https://madis-data.ncep.noaa.gov/public/sfcdumpguest.html)
- [MADIS data access application](https://madis.ncep.noaa.gov/data_application.shtml)
