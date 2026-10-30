# Post-RRFS NBM Source Feasibility — Pre-Transition Screen

**Date:** 2026-10-29
**Researcher:** Researcher 3
**Board task:** #23
**Branch:** `codex/nbm-post-rrfs-transition-source-v1`
**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`
**Verdict:** **Conditional source-feasibility pass for a post-transition receipt check; no-go for scoring or claiming RRFS/REFS lineage now.**

## Question and decision

Does the publicly archived NBM Core/QMD route contain a source-identifiable, station-mappable maximum-temperature product that is plausible to consider after the scheduled RRFS/REFS input transition?

One bounded October 28, 2026 12Z archive smoke confirms the Core and QMD object paths, their GRIB indexes, a QMD 2-m maximum-temperature percentile message, and nearest-grid mapping for the eight corrected V5 stations. The QMD message is explicitly an **18-hour** maximum. It is not an exact match for the project’s fixed-LST 24-hour settlement interval. Its post-transition input lineage and causal local accepted-receipt timing remain unverified.

This is a new source regime relative to the rejected NBM v4.1 screen, not a reversal of that experiment. It is not a model result, market comparison, or trading edge.

## Source smoke

The source was NOAA’s public NBM GRIB2 archive, with the documented product paths:

```text
blend.20261028/12/core/blend.t12z.core.fXXX.co.grib2[.idx]
blend.20261028/12/qmd/blend.t12z.qmd.fXXX.co.grib2[.idx]
```

All four inspected object/index pairs returned HTTP 200 to HEAD. Four index text files totaling 79,766 bytes were saved and hashed. The full GRIB objects ranged from 200,523,029 to 622,146,216 bytes; none was downloaded in full. Two single-message QMD ranges were fetched with HTTP 206, totaling 4,447,790 bytes. The first range request used the following index offset by one record and was the 55th percentile; it is preserved as `qmd_f018_tmax_p55_superseded.grib2` and was not used for field selection. The corrected 50th-percentile range is `380204317-382428682` (2,224,366 bytes). Both `Content-Range` values matched their requests and the object size; the range ETags matched the HEAD ETag.

The QMD f018 index entry is:

```text
222:380204317:d=2026102812:TMP:2 m above ground:0-18 hour max fcst:50% level
```

The next index entry begins at byte 382,428,683, defining the selected message end; it is the 55th-percentile record. The corrected 50th-percentile range returned HTTP 206 for bytes `380204317-382428682/622146216` and has SHA-256 `95d78b19a2701964fae16ff6af9cf63eab99a06d1b9da1d95afd43eade03b9c9`. The decoded field metadata identifies `Time-maximum 2 metre temperature`, `max_2t`, `stepType=max`, Kelvin units, a 12Z initialization, an 18-hour step, and valid time 2026-10-29 06Z. The NBM Lambert grid is 2,345 by 1,597 at 2,539.703 m spacing. No forecast temperature values were extracted into this report or used in an evaluation.

The Core f012 index contains deterministic `TMAX:2 m above ground:0-12 hour max fcst` at byte 65,777,590; a separate adjacent message is explicitly `ens std dev`. The Core f018 index contains hourly `TMP:2 m above ground:18 hour fcst`, but no TMAX record. The QMD f018 index contains percentile and exceedance fields for `TMP:2 m above ground:0-18 hour max fcst`. Therefore Core and QMD are distinct: the observed QMD maximum has percentile information; the inspected Core f018 field is instantaneous temperature.

The eight nearest-grid mappings were computed with the same coordinate-distance rule used by the existing NBM collector, using the station coordinates in `configs/geographic_rich_native_transfer_v1.json`. The exact y/x indices and grid coordinates are in `STATION_GRID_MAPPING.json`. This establishes extraction geometry for this sampled CONUS grid; it does not establish station representativeness or forecast skill.

## Distributional metadata in the pinned QMD index

A reproducible metadata-only audit of the same pre-transition f018 QMD index
finds 21 percentile messages for the `0-18 hour max fcst` field, at 0%, 5%, …,
100%, plus eight threshold-probability messages. The complete ladder is more
informative for a later distributional feature hypothesis than the p50-only
message decoded in the initial smoke. It is schema evidence only: no grid values
were read, no post-transition input lineage is established, and the 18-hour
interval still does not cover the full fixed-LST 24-hour target. The pinned index
SHA-256 is `e4aa79ccbe777e01ef4a3c47b629a1801aaaf354f408286eb3766187b87b7a73`.
See `QMD_QUANTILE_INDEX_AUDIT.json` and
`scripts/research/audit_nbm_qmd_quantile_index_v1.py`.

## Nominal overlap with fixed-LST settlement windows

The pinned QMD f018 p50 message is issued at 12Z on 2026-10-28 and valid at
06Z on 2026-10-29. A header-only parse of GRIB Sections 0–4 confirms PDT 4.10,
percentile 50, forecast time 0, one statistical time range, processing code 2
(maximum), an 18-hour range length, and zero time increment. The reference time
and forecast time encode the period start; Section 4 encodes its end. The parser
stopped at byte 177, before Sections 5–7, and read no data representation,
bitmap, or forecast values. NCEP's template reference notes that PDT 4.10 was
preliminary and should be used with caution; this is bounded to message identity
and interval metadata. [NCEP PDT 4.10](https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_temp4-10.shtml),
[NCEP statistical-processing code table](https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_table4-10.shtml).

For overlap arithmetic only, I model the encoded clock span as [start, end) and
compare it with the canonical fixed-LST target interval [event-date 00:00 LST,
next-event-date 00:00 LST). The encoded period boundaries do not prove that
exact endpoint-instant inclusion is equivalent to the settlement operator.

| Stations | Fixed offset | Settlement interval UTC | Nominal overlap | Target before QMD | Target after QMD | QMD after target |
|---|---:|---|---:|---:|---:|---:|
| KATL, KBOS | UTC-5 | Oct 28 05Z–Oct 29 05Z | 17 h | 7 h | 0 h | 1 h |
| KAUS, KMSY | UTC-6 | Oct 28 06Z–Oct 29 06Z | 18 h | 6 h | 0 h | 0 h |
| KDEN, KPHX | UTC-7 | Oct 28 07Z–Oct 29 07Z | 18 h | 5 h | 1 h | 0 h |
| KLAX, KSEA | UTC-8 | Oct 28 08Z–Oct 29 08Z | 18 h | 4 h | 2 h | 0 h |

Every station has a target interval mismatch. The QMD period misses 4–7 hours
at the beginning of the fixed-LST day; it also extends one hour past the
Eastern target and ends one or two hours before the Mountain/Pacific target.
Thus even an accepted 12Z cycle could be considered only as partial
remaining-window guidance, not as the full 24-hour daily-high distribution.
Whether combining it with an observed maximum-so-far is valid depends on
causal receipt, endpoint, operator, and revision rules that this audit does not
establish.

The reproducible output is
QMD_TARGET_OVERLAP_AUDIT.json (SHA-256
d0cd986699f9cc3847bd0ad03135999b8b3c6681564fd5134cfc14b63bfd7890),
generated by scripts/research/audit_nbm_qmd_target_overlap_v1.py. It binds
the settlement configuration, source-smoke record, and QMD index identities.
Four focused tests cover the station overlap matrix, PDT 4.10 metadata,
half-open boundary behavior, and UTC timestamp validation.

## Transition and causal availability

NWS SCN 26-89 says the NBM Core and QMD systems will replace NAM/HiResW-family inputs with RRFS/REFS and reassign expert weights beginning with the Nov 3, 2026 12Z run. On an Oct 29 refresh, the official NWS notice index still lists the updated SCN 26-48 and SCN 26-89 for Nov 3; no implementation is observed here. [NWS notice index](https://www.weather.gov/notification/). If a Critical Weather Day, Enhanced Caution Event, or significant weather condition applies, implementation moves to 12Z on the next eligible weekday. NWS currently identifies NBM v5.0 as operational and documents a July 28 temperature update. SCN 26-89 changes upstream inputs; it does not prove an on-wire version-string change. [SCN 26-89](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf), [NWS notices](https://www.weather.gov/notification/), [NBM versions](https://vlab.noaa.gov/web/mdl/nbm-versions).

The Oct 2 primary notice gives the replacement families more precisely: NAM 12/3-km, HiResW ARW/ARW2, and HRW FV3 inputs are replaced by RRFS and all RRFS-based REFS ensemble configurations in both Core and QMD. It says these inputs take the role previously held by HiResW, with the old NAM/HiResW expert weights reassigned, across CONUS, Alaska, Hawaii, and Puerto Rico. This is planned lineage, not run-level proof: the notice does not identify an NBM version string, which configurations are included in a specific run, the delivered grid contents, or a local accepted-input receipt. On Oct 30, the official NWS notice index still lists Nov 3; the date remains conditional on the CWD/ECE/significant-weather deferral rule. [NWS SCN 26-89](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf), [NWS notice index](https://www.weather.gov/notification/).

MDL's [NBM Dashboard](https://blend.mdl.nws.noaa.gov/nbm-dashboard) describes a run-specific view by date/cycle, region, element, and projection. It says the view distinguishes models expected and included in the selected NBM run from expected-but-absent models. This is a useful candidate cross-check for the actual contributor set after transition, but the page explicitly says it is not an official NWS product and should not be used operationally. I inspected the live page on Oct 29, 2026, but did not capture a run-specific contributor table; it is not evidence that the transition has occurred. Any later capture must bind its exact selectors and retrieval time and remain corroborative to the SCN and the NBM product receipt. It cannot establish first-public time or local accepted-input time.

The sampled October 28 cycle predates the scheduled transition. Its GRIB bytes and metadata do not identify the upstream contributor set, so this sample is labeled **pre-transition by issue date and schedule only**. The S3 `Last-Modified` headers describe the current public mirror objects; they are not first-public times or evidence that a local production consumer accepted the input at a decision. The byte-range smoke was retrieved locally at 2026-10-29 19:55:04Z, after the sampled message’s 06Z valid time. No accepted-input event receipt was tested.

The NBM MaxT product definition is a 12Z–06Z, 18-hour window. It cannot be treated as the exact fixed-LST 24-hour settlement maximum. A future event-time feature might use the overlapping portion of a contemporaneously available QMD maximum, but only after its target-window overlap and receipt timestamp are explicitly bound. Hourly Core temperature could be assessed separately for reconstructing the exact fixed-LST maximum; the current smoke does not prove 24-hour completeness, availability at decisions, or a calibrated daily-maximum distribution from Core.

## Gates and next action

**Pass:** public Core/QMD paths resolve; the QMD maximum-temperature field and 0–18-hour interval decode; exact range integrity is verified; nearest-grid indices are available for all eight corrected-panel stations.

**Still open:** the scheduled RRFS/REFS change has not occurred; actual production input identity is not observable in this pre-transition sample; first-public and accepted-receipt times are unproved; the 18-hour MaxT interval differs from the full settlement window; no predictive value has been tested.

**Decision:** proceed only to a bounded live identity-and-receipt check at the actual implementation or deferred date. Record product identity, source headers, local fetch and parse-complete times, accepted-input time, cycle/lead/valid interval, hashes, and all missing/late cases. If no post-transition identity can be established or the feed misses the intended decision, stop. If the source passes, write and commit a separate predeclaration before any target values or scoring are opened. Do not reuse the NBM v4.1 design’s dates, gates, or outcomes as confirmation.

No labels, settlement values, prices, quotes, outcomes, predictions, or scores were accessed for this source screen. No collector or production integration was implemented.

## Artifacts

- `RESEARCH_BRIEF.md` — pre-capture direction comparison and frozen source-screen scope.
- `SOURCE_SMOKE.json` — object metadata, byte-range receipt, parser identity, and hashes.
- `STATION_GRID_MAPPING.json` — station-to-grid mapping for the sampled NBM CONUS grid.
- `source_smoke/` — four small index files, the corrected 2.2 MB QMD 50th-percentile message used for field/grid metadata, and the superseded 55th-percentile range retained with its actual identity.
- `QMD_QUANTILE_INDEX_AUDIT.json` — hash-bound 21-level QMD maximum-temperature percentile inventory; no forecast grid values.
- `QMD_TARGET_OVERLAP_AUDIT.json` — per-station nominal overlap of the QMD 0–18h period with the fixed-LST target; no forecast grid values.
- `scripts/research/audit_nbm_qmd_target_overlap_v1.py` and `tests/test_nbm_qmd_target_overlap_v1.py` — reproducible interval arithmetic and focused regression tests.
- `scripts/research/audit_nbm_qmd_quantile_index_v1.py` and `tests/test_nbm_qmd_quantile_index_v1.py` — reproducible parser and focused regression tests.
