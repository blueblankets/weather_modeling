# Post-RRFS NBM Source Feasibility — Pre-Transition Screen

**Date:** 2026-11-04
**Researcher:** Researcher 3
**Board task:** #23
**Branch:** `codex/nbm-post-rrfs-transition-source-v1`
**Base:** `392209f8e69b4a2e01093180af1d79dc76b13c3c`
**Verdict:** **One post-scheduled-transition production QMD field identity and public receipt verified; run-specific RRFS/REFS contributor lineage and downstream accepted-input timing remain unverified. No-go for scoring.**

## Question and decision

Does the publicly archived NBM Core/QMD route contain a source-identifiable, station-mappable maximum-temperature product after the scheduled RRFS/REFS input transition, and can its availability and contributor identity be verified?

The October 28, 2026 12Z archive smoke confirms Core and QMD paths, indexes, a QMD 2-m maximum-temperature percentile message, and nearest-grid mapping for the eight corrected V5 stations. A second bounded capture verifies the exact indexed bytes and metadata for the November 3, 2026 12Z QMD f018 p50 field from NOMADS and the NOAA S3 mirror. The source period is explicitly **18 hours**, not the project’s fixed-LST 24-hour settlement interval. The capture records when this audit retrieved the bytes; it does not establish first-public time or downstream accepted-input time. The scheduled RRFS/REFS contributor change is expected for this run, but the specific run’s contributor set is not proven by its GRIB identity or by the stale dashboard snapshot.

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

NWS SCN 26-89 schedules replacing NAM/HiResW-family inputs with RRFS/REFS and reassigning expert weights in NBM Core and QMD beginning with the Nov 3, 2026 12Z run, subject to the stated Critical Weather Day, Enhanced Caution Event, or significant-weather deferral rule. Current MDL NBM documentation identifies v5.1 as current from Nov 3. These are schedule and documentation claims; neither alone identifies the contributors to a specific delivered field. [SCN 26-89](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf), [NWS notices](https://www.weather.gov/notification/), [NBM documentation](https://vlab.noaa.gov/web/mdl/nbm-documentation), [NBM versions](https://vlab.noaa.gov/web/mdl/nbm-versions).

The notice specifies replacement of NAM 12/3-km, HiResW ARW/ARW2, and HRW FV3 inputs with RRFS and RRFS-based REFS ensemble configurations in both Core and QMD; it does not prove which configurations contributed to this field. A contemporaneous NCO SDM administrative message issued at 15:46Z on Nov 3 states that RRFS/REFS were implemented effective at 12Z that day. This confirms the upstream operational go-live, but not that the specific NBM 12Z Core/QMD run used those inputs or when its output was accepted. The message excerpt and its limits are recorded in `NCO_RRFS_REFS_OPERATIONAL_NOTICE_20261103.json`. [NWS SCN 26-89](https://www.weather.gov/media/notification/pdf_2026/scn26-89_RRFS_Downstream.pdf), [NWS NCO SDM administrative messages](https://www.nco.ncep.noaa.gov/status/messages/).

MDL's current [NBM v5.1 NWP Matrix](https://vlab.noaa.gov/web/mdl/nbm-v5.1-nwp-matrix) gives a schedule-level input-cycle row for each NBM issuance. Its 12Z row lists RRFS 09Z, RRFSX 06Z, and REFS 06Z. This narrows which source cycles a future run-specific audit should seek, but it does not establish that those inputs were received, included in the Nov 3 12Z QMD maximum-temperature field, or accepted downstream. The matrix is not element-specific run provenance.

MDL's [NBM Dashboard](https://blend.mdl.nws.noaa.gov/nbm-dashboard) describes a run-specific view by date/cycle, region, element, and projection. It distinguishes expected and included models from expected-but-absent models, but says it is not an official NWS product. A route audit at 2026-11-04 02:26Z found that the page generates a rolling 24-hour selector with UTC date/hour labels, but its element IDs and table filenames contain only the cycle hour. At capture, the target Nov 3 12Z cycle was 14h26 old and within that selector horizon; the selected `Max_Temperature_12.html` page nevertheless displayed **NBM v5.0, reference 2026-11-02 12Z** (38h26 old, outside the horizon), with the same response hash as the earlier capture. A second bounded route audit at 07:09:50Z found the target still inside the selector horizon (19h10 old), while the same cycle-hour page still displayed the Nov 2 12Z reference (43h10 old); the response remained non-date-specific, and no Nov 3 target page appeared in the directory index. This repeated stale response rules out that dashboard page as run-specific evidence for this target, though it does not establish why the dashboard failed to refresh. Request times, response hashes, selector source, 24-page inventory, target/page ages, and selected-page identity are bound in `NBM_DASHBOARD_ROUTE_AUDIT_20261104T022621Z.json` and `NBM_DASHBOARD_ROUTE_AUDIT_20261104T070950Z.json` (SHA-256 `658eec998c93051eaa071ab3eb9b7c7f5fb79b37c3d594876104eb21ac28df89`); neither establishes first-public time or downstream accepted-input time.

## Post-scheduled-transition production sample

The bounded audit selected the exact `TMP:2 m above ground:0-18 hour max fcst:50% level` message from the NBM QMD CONUS f018 GRIB object for cycle **2026-11-03 12Z**, nominally valid through **2026-11-04 06Z**. The index has 21 percentile messages (0–100 by 5) and eight exceedance-probability messages for this interval. The p50 index entry is `222:380317929:d=2026110312:TMP:2 m above ground:0-18 hour max fcst:50% level`.

Both NOAA NOMADS and the NOAA S3 mirror returned HTTP 200 for their indexes and HTTP 206 for the requested range. The indexes were byte-identical (24,433 bytes; SHA-256 `fe5fc845c9ab803d758c9549f73741c3358eac3fa1932288eb23ad1e6bcad19a`). Both range responses matched `Content-Range: bytes 380317929-382539923/624314210` and were byte-identical (2,221,995 bytes; SHA-256 `99bbfba535443c5d100af1b36ee47456223861db0402dee25ad79dfa9369e61a`). The public object HEAD reported size 624,314,210 bytes and `Last-Modified: Tue, 03 Nov 2026 19:14:28 GMT`; this header is not first-public evidence.

The local audit requested the index at 2026-11-04 02:04:54.556788Z and completed the exact range receipt at 02:04:55.651627Z, 844.928 minutes after cycle initialization and 235.072 minutes before the nominal valid-time endpoint. This is a successful research-side retrieval only. No first-public time, production consumer, schema acceptance, parse-complete event, or downstream accepted-input timestamp was available, so causal availability to the model is not established.

GRIB metadata identifies `max_2t`, `Time-maximum 2 metre temperature`, percentile 50, 2 m above ground, Kelvin, `stepType=max`, start/end steps 0–18, and a Lambert grid of 2,345 × 1,597 points at 2,539.703 m spacing. The bounded PDT 4.10 header parse read Sections 0–4 only and stopped at byte 177; ecCodes metadata access did not read Section 7 forecast values. The GRIB object does not encode its RRFS/REFS contributor set. Accordingly, this is a verified post-*scheduled-transition* production-path object identity, not proof of the field's per-run input lineage.

A second metadata-only comparison of the October 28 and November 3 p50 messages finds the same checked standard process fields: NCEP center `kwbc`, subcenter 14, master/local tables versions 1/1, operational forecast type, generating process 104, and no local GRIB Section 2. MDL's [NBM v4.0 GRIB encoding documentation](https://vlab.noaa.gov/web/mdl/nbm-grib2-v4.0) maps process identifier 104 to the generic label “National Blend GRIB”; it is not an NBM release or contributor identifier. Thus the examined GRIB process metadata do not distinguish the scheduled transition or its exact source contributors. The byte hashes, ecCodes version, compared keys, and result are in `GRIB_PROCESS_METADATA_AUDIT.json`; no grid values were accessed.

For event date Nov 3 under the fixed-LST rules (configuration SHA-256 `0d009c36e645d915f0e9e9d96787b138c36f7ec7f1108d39e5cdc66120e056bb`), the source interval overlaps the target by 17 h at KATL/KBOS and 18 h at KAUS/KMSY/KDEN/KPHX/KLAX/KSEA. It misses the first 4–7 h of every target day; at KDEN/KPHX it also misses the last hour, and at KLAX/KSEA the last two hours. At KATL/KBOS it extends one hour beyond the target. No station receives exact 24-hour interval alignment or full target coverage. The half-open overlap calculation is nominal and does not establish equivalence of endpoint inclusion to the settlement operator.

The NBM MaxT product definition is a 12Z–06Z, 18-hour window. It cannot be treated as the exact fixed-LST 24-hour settlement maximum. A future event-time feature might use the overlapping portion of a contemporaneously available QMD maximum, but only after its target-window overlap and receipt timestamp are explicitly bound. Hourly Core temperature could be assessed separately for reconstructing the exact fixed-LST maximum; the current smoke does not prove 24-hour completeness, availability at decisions, or a calibrated daily-maximum distribution from Core.

## Gates and next action

**Pass:** public Core/QMD paths resolve; the QMD maximum-temperature field and 0–18-hour interval decode; exact range integrity is verified; nearest-grid indices are available for all eight corrected-panel stations; NCO confirms RRFS/REFS operational implementation effective at 12Z on Nov 3.

**Still open:** actual QMD run contributors, first-public time, and downstream accepted-input time are unproved. The NCO notice confirms upstream RRFS/REFS go-live but does not provide NBM element-level lineage. The dashboard snapshot is stale; the static NBM v5.1 matrix only lists expected cycle assignments (RRFS 09Z, RRFSX 06Z, REFS 06Z for a 12Z blend issue); the 18-hour MaxT interval differs from the fixed-LST settlement window; no predictive value has been tested.

**Decision:** this closes the one-object identity and exact public range-receipt check. Before any feature or scoring work, obtain non-stale run-specific contributor evidence and a production-side accepted-input/parse-complete receipt; preserve the known target-window mismatch and quantify missing/late cases. If those source gates pass, write and commit a separate preregistration before opening target values or scoring. Do not reuse the NBM v4.1 design’s dates, gates, or outcomes as confirmation. This exploratory work remains behind board P0 tasks #21 and #11.

No labels, settlement values, prices, quotes, outcomes, predictions, or scores were accessed for this source screen. No collector or production integration was implemented.

## Artifacts

- `RESEARCH_BRIEF.md` — pre-capture direction comparison and frozen source-screen scope.
- `SOURCE_SMOKE.json` — object metadata, byte-range receipt, parser identity, and hashes.
- `STATION_GRID_MAPPING.json` — station-to-grid mapping for the sampled NBM CONUS grid.
- `source_smoke/` — four small index files, the corrected 2.2 MB QMD 50th-percentile message used for field/grid metadata, and the superseded 55th-percentile range retained with its actual identity.
- `QMD_QUANTILE_INDEX_AUDIT.json` — hash-bound 21-level QMD maximum-temperature percentile inventory; no forecast grid values.
- `QMD_TARGET_OVERLAP_AUDIT.json` — per-station nominal overlap of the QMD 0–18h period with the fixed-LST target; no forecast grid values.
- `POST_TRANSITION_CAPTURE_20261103T12Z.json` — bounded NOMADS/S3 object, index, exact-range, metadata, dashboard, receipt-time, and target-overlap evidence for the Nov 3 12Z QMD f018 p50 field; no forecast values, targets, market data, or scores.
- `GRIB_PROCESS_METADATA_AUDIT.json` — metadata-only comparison of pre-transition and post-scheduled-transition p50 GRIB process fingerprints; the checked generic fields are identical and no local-use section is present.
- `NCO_RRFS_REFS_OPERATIONAL_NOTICE_20261103.json` — preserves the NCO SDM message confirming the upstream RRFS/REFS operational go-live at 12Z Nov 3; it does not prove the NBM QMD contributor set or accepted-input time.
- `NBM_DASHBOARD_ROUTE_AUDIT_20261104T022621Z.json` and `NBM_DASHBOARD_ROUTE_AUDIT_20261104T070950Z.json` — bounded dashboard HTML/selector/index audits. At both captures the Nov 3 12Z target was within the 24-hour selector, but the 12Z page still displayed Nov 2 12Z (38h26 old, then 43h10 old); the route has no date-specific target page and cannot prove run contributors. The second manifest SHA-256 is `658eec998c93051eaa071ab3eb9b7c7f5fb79b37c3d594876104eb21ac28df89`.
- `scripts/research/audit_nbm_post_transition_capture_v1.py` and `tests/test_nbm_post_transition_capture_v1.py` — reproducible one-cycle source capture and focused validation tests.
- `scripts/research/audit_nbm_grib_process_metadata_v1.py` and `tests/test_nbm_grib_process_metadata_v1.py` — reproducible, hash-bound non-value GRIB process metadata comparison.
- `scripts/research/audit_nbm_dashboard_route_v1.py` and `tests/test_nbm_dashboard_route_audit_v1.py` — reproducible dashboard route/index capture and parser tests.
- `scripts/research/audit_nbm_qmd_target_overlap_v1.py` and `tests/test_nbm_qmd_target_overlap_v1.py` — reproducible interval arithmetic and focused regression tests.
- `scripts/research/audit_nbm_qmd_quantile_index_v1.py` and `tests/test_nbm_qmd_quantile_index_v1.py` — reproducible parser and focused regression tests.
