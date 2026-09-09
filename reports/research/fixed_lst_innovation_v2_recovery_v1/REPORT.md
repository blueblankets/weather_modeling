# Fixed-LST Innovation V2 exact-source recovery and complete rerun

Status: **COMPLETE AND INDEPENDENTLY AUDITED**

Scope: frozen exact-05 July–August 2026 evaluation; 393 original row keys

Decision: **INCONCLUSIVE primary H arm; do not promote. Reject G and HG.**

## Outcome

All 32 missing source records were recovered from first-party NOAA Open Data
Dissemination archives. The complete corrected fixed-LST evaluation contains all
393 frozen row keys exactly once. No feature, arm, model fit rule, date, station,
bootstrap seed, gate, threshold, observation, decision timestamp, label, or
previously accepted source identity changed.

The complete primary H result remains inconclusive. G and HG degrade CRPS and
are rejected. Completion therefore removes the source-coverage blocker but does
not justify promotion.

## Exact source recovery

The authoritative scope is the 32-request list already frozen in
`intraday_settlement_window_alignment_v1/innovation_v2/SOURCE_WINDOW_AUDIT.json`:

- cycle `2026-07-16 06:00 UTC`;
- forecast hour 24, valid `2026-07-17 06:00 UTC`;
- one GFS `TMP:2 m above ground` record on the 0.25-degree grid;
- GEFS control `c00` and perturbations `p01` through `p30`, each
  `TMP:2 m above ground` on the 0.50-degree `pgrb2a` grid.

The GFS object is
`noaa-gfs-bdp-pds/gfs.20260716/06/atmos/gfs.t06z.pgrb2.0p25.f024`.
The GEFS objects are under
`noaa-gefs-pds/gefs.20260716/06/atmos/pgrb2ap5/`, named
`gec00.t06z.pgrb2a.0p50.f024` and `gep01` through `gep30` with the same suffix.

Every accepted record binds its full URL, strong S3 ETag, Last-Modified time,
object length, index URL/ETag/hash, exact selected index line, byte range,
range SHA-256, retrieval time, embedded GRIB identity, ecCodes version,
extractor commit/hash, station coordinates, native grid point and extracted
Kelvin/Fahrenheit values. `SOURCE_RECOVERY_MANIFEST.json` enumerates all 32
record identities and hashes.

The new ignored raw layer contains 64 immutable files (32 indexes plus 32 GRIB
ranges), 5,164,845 bytes total, with no `.part` files. The 32 compact accepted
source records and their manifest are versioned in Git. A network-disabled
rerun validated and reused all accepted records without downloading or
duplicating them.

Independent absence checks found none of the 32 paths in the previous local
experiment cache. The identity-bound downloaded project-cloud GFS and GEFS
terminal ledgers contain no target cycle and have a declared collection horizon
ending `2026-06-30 18:00 UTC`. The live private-bucket listing endpoint returned
HTTP 401 without project credentials; the audit therefore relies on the locally
preserved project-cloud ledger identities and records that limitation explicitly.

## Complete 393-row results

Scores are equal-station means of station-date values on the frozen 40–110°F
survival grid. Confidence intervals use the frozen grouped bootstrap with
10,000 resamples and seed 20260907.

| Arm | CRPS | Difference vs C0 (95% CI) | MAE °F | Gate |
|---|---:|---:|---:|---|
| C0 | 1.085625 | — | 1.754489 | comparator |
| H | 1.085148 | -0.000477 [-0.001516, 0.000569] | 1.753686 | **INCONCLUSIVE** |
| G | 1.103567 | +0.017942 [0.011718, 0.024094] | 1.780176 | **REJECT** |
| HG | 1.108847 | +0.023222 [0.015396, 0.031174] | 1.787001 | **REJECT** |

H improves point estimates at six stations, but its pooled interval crosses
zero. KSEA improves significantly; KLAX degrades significantly. G improves only
KMSY, while G and HG have positive pooled intervals and fail their gates.

| Station (dates) | H−C0 | G−C0 | HG−C0 |
|---|---:|---:|---:|
| KATL (55) | -0.001974 | +0.069789 | +0.086654 |
| KAUS (37) | -0.001084 | +0.009930 | +0.007882 |
| KBOS (55) | -0.001384 | +0.002966 | -0.000028 |
| KDEN (59) | +0.000415 | +0.014602 | +0.021731 |
| KLAX (33) | +0.004618 | +0.015068 | +0.045061 |
| KMSY (53) | -0.000604 | -0.008034 | -0.013313 |
| KPHX (51) | -0.000630 | +0.020622 | +0.027484 |
| KSEA (50) | -0.003170 | +0.018593 | +0.010306 |

All leave-one-station-out G and HG differences remain positive. All H
leave-one-station-out differences remain negative but small, which does not
overcome the grouped interval crossing zero.

## Exact comparison with the prior 392-row diagnostic

The prior matched-source diagnostic is reproduced separately and remains
descriptive. The 392 shared audited score rows match exactly; the maximum
absolute difference across C0, H, G and HG CRPS/MAE/coverage fields is zero.

| Arm | Prior 392 difference (95% CI) | Complete 393 difference (95% CI) |
|---|---:|---:|
| H | -0.000474 [-0.001514, 0.000583] | -0.000477 [-0.001516, 0.000569] |
| G | +0.017969 [0.011794, 0.024248] | +0.017942 [0.011718, 0.024094] |
| HG | +0.023271 [0.015441, 0.031217] | +0.023222 [0.015396, 0.031174] |

The added KDEN 2026-07-16 row has C0/H/G/HG CRPS of
0.263547/0.262794/0.265690/0.262391. It does not change any gate. Unlike the
prior diagnostic, the 393-row result is complete and decisive for this frozen
experiment.

## Audit and limitations

The independent audit verifies:

- exactly 32 unique recovery requests and all requested members;
- embedded cycle, lead, valid time, variable, level and grid identities;
- raw-byte hashes and station/grid extraction binding;
- 29,233 previously accepted source records unchanged;
- 29,265/29,265 planned source records present;
- 393 unique ledger, prediction and audited-score keys;
- 393 unchanged labels and 5,895 unchanged current-observation/cycle/source fields;
- exact reproduction of the prior 392 shared rows;
- fail-closed 31/32 behavior, corruption rejection, atomic resume and no partials.

The result uses exposed July–August dates and is not fresh confirmation. Exact
05:00 is an experiment-specific slice, not the canonical intraday decision
schedule. The ACIS/settlement measurement-operator and revision limitations are
unchanged. The ignored 5.16 MB raw layer is local rather than pushed to Git;
the versioned accepted records preserve the exact URLs, byte ranges, hashes and
extractions needed to reacquire and verify it.

Primary artifacts are `SOURCE_RECOVERY_MANIFEST.json`, `FINAL_AUDIT.json`,
`MATCHED_392_COMPARISON.json`, and `evaluation/AUDIT.json` in this directory.
