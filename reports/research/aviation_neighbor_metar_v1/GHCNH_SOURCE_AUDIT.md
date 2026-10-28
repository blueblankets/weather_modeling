# GHCNh Identity and Coverage Audit

Status: **SOURCE AND COVERAGE DIAGNOSTICS ONLY**

Audit date: **2026-10-28** · Experiment: `aviation_neighbor_metar_v1`
Branch: `codex/aviation-neighbor-metar-v1`

## Finding

The frozen graph can be cross-checked against GHCNh observation records for 61
of its 71 station IDs. The remaining ten are not usable in the checked 2026
files: eight candidate station-year files returned 404, one station file had
no temperature, dewpoint, or wind values, and K1YT has no credible station
match. Do not substitute another station for K1YT.

The eight settlement targets are independently identified by their GHCNh
station IDs in NCEI's TMY station appendix, and each target file also contains
records whose source-station ID is its exact `ICAO-<code>` value. Fourteen of
the 17 coordinate matches in the 0.5–2 km review band also have an exact ICAO
source-station ID in the checked observations. The other three have no 2026
file. This resolves station identity for the 61 files with usable matching
reports; it does not establish first-availability time.

No feature sidecar, weather score, Kalshi comparison, or trading result was
created. The archive has no local first-capture timestamps, and this audit's
coverage interval is filtered by UTC calendar date rather than the frozen
station-local event dates. It therefore cannot satisfy the prospective
confirmation gate or establish that an archived report was available by a
historical decision.

## Identity method and limits

The official station-list download contained 38,870 unique rows and
3,459,429 bytes. The captured records are 88 characters long and end with the
country code in columns 87–88. The linked GHCNh PDF describes an ICAO field in
columns 87–90, which does not match these downloaded bytes. The audit followed
the captured file layout rather than interpreting the country code as an
ICAO. For network-I records, the station ID itself ends in the ICAO code.

Initial matching against the frozen AWC graph produced:

| Match evidence | Graph IDs | Interpretation |
|---|---:|---|
| Unique network-I station-ID suffix | 6 | Exact ICAO identity; still checked against coordinates |
| Nearest station within 0.5 km | 47 | Coordinate candidate; not treated as the only identity evidence |
| Nearest station 0.5–2 km away | 17 | Review band; no substitution based on distance alone |
| No candidate within 2 km | 1 | K1YT; nearest inventory row is USW00024243 (Yakima AP), 13.02 km away; left unmatched |

NCEI observation files expose per-element source-station IDs. Among records in
the audit window, 61 graph IDs have at least one exact `ICAO-<graph ID>` source
value. This provides direct identity evidence for the 61 usable files, including
the 14 reviewed-distance sites with data. Eight candidate annual files have no
2026 object; KAUD's candidate file exists but contains no target element
values. K1YT remains unmatched. The missing-file IDs are K1L0, K7N0, KBXM,
KFHM, KGXF, KGYR, KMQE, and KNZW.

NCEI's TMY appendix identifies these target files, consistent with the frozen
graph coordinates:

| Target | GHCNh ID | Target | GHCNh ID |
|---|---|---|---|
| KATL | USW00013874 | KBOS | USW00014739 |
| KAUS | USW00013904 | KDEN | USW00003017 |
| KLAX | USW00023174 | KMSY | USW00012916 |
| KPHX | USW00023183 | KSEA | USW00024233 |

## Neighbor archive presence by target

The source-ID audit also permits a scoped presence count over each frozen
target's neighbor list. The numerator is the number of graph neighbors with at
least one exact ICAO source-station observation in the 2026 UTC audit window;
the denominator is the frozen neighbor count for that target. This is not a
complete-case or per-decision coverage rate.

| Target | Exact-source neighbors | Neighbors without confirmed data in this archive | Reason |
|---|---:|---|---|
| KATL | 8/8 | — | — |
| KAUS | 8/8 | — | — |
| KBOS | 4/7 | KBXM, KMQE, KNZW | 2026 files returned 404 |
| KDEN | 8/8 | — | — |
| KLAX | 7/8 | KFHM | 2026 file returned 404 |
| KMSY | 5/8 | K1L0, K7N0, KAUD | K1L0/K7N0 returned 404; KAUD had no target-element rows |
| KPHX | 6/8 | KGXF, KGYR | 2026 files returned 404 |
| KSEA | 7/8 | K1YT | No credible GHCNh identity candidate; no substitute used |

All eight target airports themselves have exact source-station IDs. Every
target therefore has multiple neighbors represented in this archive, but the
per-decision feature coverage, source/QC acceptance, and first-availability
rule remain unresolved.

## 2026 archive preflight and raw coverage

The preflight checked 70 candidate station-year objects with at most four
concurrent HEAD requests. Sixty-two returned HTTP 200 and eight returned 404.
The successful objects advertised 57,767,484 bytes total; workspace free space
was about 353.7 GB at preflight. All 62 downloads matched their advertised
content lengths and were SHA-256 recorded. Raw files remain in the ignored
local cache at `data/external/aviation_neighbor_metar_v1/ghcnh/2026/`.

The coverage script read each Parquet file and counted observations whose
`DATE` string was on a UTC calendar date from 2026-02-03 through 2026-06-29.
It did not convert these timestamps to fixed-LST event dates, remove duplicate
reports, apply QC filters, or fit any features. Across 62 files, this produced
1,213,568 rows in the UTC date interval; one file (KAUD / USL000CARL1) had no
temperature, dewpoint, or wind values.

For rows with an exact ICAO source-station ID and report type FM15 or FM16, the
raw value counts were:

| Element | Non-null rows |
|---|---:|
| Temperature | 366,958 |
| Dewpoint | 366,864 |
| Wind direction | 344,501 |
| Wind speed | 360,508 |

FM15 is the routine METAR report type and FM16 is SPECI in NCEI's report-type
table. These are row counts, not unique timestamps, complete feature cases, or
causally available inputs. The files also carry source codes 223/413 and
quality-code fields that are often blank. No code was treated as an acceptance
filter in this audit; source-specific QC and any permitted report/source
selection still need to be resolved before a candidate score.

### Source/QC cross-tab for a conservative archive candidate

The joint counts cross-tab exact ICAO source ID, source code, report type, and
quality code. NCEI's LCDv2 documentation maps source code 223 to USAF SWO. For
GHCNh's legacy source family that includes 223, the GHCNh documentation defines
quality code `1` as Good, `2` as Suspect, and `4` as Calculated. I did not find a
source-413-specific quality-code mapping in the GHCNh documentation reviewed
here; its blank quality codes and the observed code `3` therefore remain
uninterpreted and are not treated as passed QC.

| Element | Source 223 QC 1 | Source 223 QC 2 | Source 223 QC 4 | Source 223 QC blank | Source 413 QC blank | Source 413 QC 3 |
|---|---:|---:|---:|---:|---:|---:|
| Temperature | 131,835 | 445 | 55 | 0 | 234,622 | 1 |
| Dew point | 131,733 | 458 | 55 | 0 | 234,618 | 0 |
| Wind direction | 93,415 | 0 | 0 | 35,043 | 216,042 | 1 |
| Wind speed | 128,454 | 1 | 3 | 0 | 232,050 | 0 |

The exact-source `FM15`/`FM16`, source-223, quality-1 subset has at least one
archive row at every element for the following frozen-neighbor counts:

| Target | Temperature | Dew point | Wind direction | Wind speed |
|---|---:|---:|---:|---:|
| KATL | 8/8 | 8/8 | 8/8 | 8/8 |
| KAUS | 8/8 | 8/8 | 7/8 | 7/8 |
| KBOS | 4/7 | 4/7 | 4/7 | 4/7 |
| KDEN | 8/8 | 8/8 | 8/8 | 8/8 |
| KLAX | 7/8 | 7/8 | 7/8 | 7/8 |
| KMSY | 5/8 | 5/8 | 5/8 | 5/8 |
| KPHX | 6/8 | 6/8 | 6/8 | 6/8 |
| KSEA | 7/8 | 7/8 | 7/8 | 7/8 |

Denominators are selected neighbor stations in the frozen graph; KBOS has
seven selected stations and one empty sector.

This is a promising conservative **archive-presence candidate** for the owner
to consider freezing. It is not an adopted source/QC policy or complete-case
coverage: it counts any matching row in a broad UTC window, without duplicate
resolution, fixed-LST event-day mapping, local first-capture time, or
per-decision availability. It does not authorize feature construction or
scoring.

All eight target files have exact ICAO-source observations in the window. The
exact-source FM15/FM16 counts by target are in
`GHCNH_DEV_WINDOW_COVERAGE.json`; the complete per-station and per-element
counts, QC/report/source-code distributions, and crosswalk are retained there.

## Timing and experiment gate

NCEI's GHCNh product contains hourly and synoptic observations and is updated
daily. Its station/year Parquet files provide observation `DATE` and source
identity, but not this collector's local first-capture timestamp. The AWC
collector's local capture ledger remains the only prospective availability
evidence. Retrospective GHCNh rows may support coverage diagnostics; they do
not establish first availability and cannot count toward the 75-date
confirmation.

Do not score these archive rows until the owning experiment branch freezes a
permissible development-time availability rule and report/source/QC selection.
If that cannot be established without relaxing the predeclared causal contract,
record `NO_SCORE`. No market prices or outcomes were accessed.

## Reproducibility

The audit scripts are:

- `scripts/data/audit_ghcnh_station_identity.py`
- `scripts/data/audit_ghcnh_parquet_coverage.py`

Machine-readable outputs:

- `GHCNH_STATION_IDENTITY_AUDIT.json` — graph-to-inventory candidates and
  exact network-I IDs.
- `GHCNH_2026_PARQUET_PREFLIGHT.json` — HEAD statuses, advertised sizes,
  ETags, Last-Modified values, and storage estimate.
- `GHCNH_2026_PARQUET_MANIFEST.json` — verified download sizes and hashes.
- `GHCNH_DEV_WINDOW_COVERAGE.json` — raw coverage, source identity checks,
  report/QC/source-code counts, and UTC date-window limits.

The downloaded station-list SHA-256 is
`ff451fafc8f251560029e9ed31ebf0f4d12a2ddd492516c0b166c3744cad182a`;
its ETag is `"91d2ad780d97721aedee591367c00a05"`, and Last-Modified is
`2026-10-21 08:51:08 UTC`. The frozen graph SHA-256 is
`6453789bc0c06776e21e05cc638920b5690763b85675b9f70b9612e95e014686`.

## Sources

- [NCEI GHCNh product page](https://www.ncei.noaa.gov/products/global-historical-climatology-network-hourly)
- [NCEI GHCNh documentation](https://www.ncei.noaa.gov/oa/global-historical-climatology-network/hourly/doc/ghcnh_DOCUMENTATION.pdf)
- [NCEI LCDv2 documentation](https://www.ncei.noaa.gov/oa/local-climatological-data/v2/doc/lcdv2_DOCUMENTATION.pdf)
- [NCEI TMY technical appendix with station IDs and coordinates](https://www.ncei.noaa.gov/sites/default/files/2025-11/TMY%20Appendix%20to%20User%20Guide%20-%2010.30.25.pdf)
