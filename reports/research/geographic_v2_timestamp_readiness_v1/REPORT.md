# Geographic-v2 Timestamp Readiness V1

This is an offline source qualification of one exact mirrored geographic-v2 NOAA attempt.
It does not run a model, market evaluator, or live NOAA recheck.

## Verdict

- Experiment readiness: **NO-GO** for the full geographic-v2 experiment.
- Validated subset: **qualified for source characterization only**.
- Global mirrored dataset: **incomplete** (`48,475 / 48,480`; `dataset_complete=false`).
- Fresh live NOAA recheck: **not performed** in this offline milestone.

The eight target stations retain source rows with exact run/lead/valid-time, ETag,
Last-Modified, payload, byte-range, and station/grid lineage. A selected trajectory is
accepted only when every DST-aware local-day hour is present and the maximum GRIB/index
Last-Modified is at least 15 minutes before the independently derived 05:00 local decision.
These certificates record NOAA object metadata; later retrieval timestamps are not
contemporaneous receipt proof.

## Source and completeness

- Mirrored source manifest SHA-256: `f765ab159e2a47362345232a543d75e961af334c0548fae8c57cf4fb6ca718ab`
- Source files hash-checked: 42 (all declared files)
- Summary rows: 48528 (48475 complete, 53 explicit error rows)
- Unique summary keys: 48480 / 48480
- Unresolved summary keys: 5
- Failed-then-recovered summary keys: 44
- Coverage rows: 12120 (expected 12,120)
- Coverage complete candidates: 48475 / 48480

The five incomplete jobs and all historical retry errors remain in the inventory. Error
rows are never treated as accepted trajectories; a later complete row for the same key
is retained as a recovered candidate with its error history preserved.

## 05:00 candidate qualification

- Source window: 2025-09-01 through 2026-06-30 (303 dates)
- Target slots: 4848 (8 stations × 303 dates × 2 families)
- Selected full-day trajectories: 4848
- Missing selections: 0
- Selected source rows: 116352

Candidate cycles are the four originally declared extended 00/06/12/18 UTC cycles
from the locked geographic-v2 rule. Selection uses initialization time after the whole
trajectory passes the 05:00-local minus 15-minute source-availability cutoff.

## Earlier V6 joins

- V6 lineage gzip SHA-256: `6c89c04fba924e927aabffd673e37578ef04304b8edef036975debb7b5a688dc`
- Retained V6 05:00 decisions: 1949
- Exact station-date joins: 1949
- V6 family rows joined: 3898
- Decision timestamp matches: 3898
- V2 family cycle matches: {"gfs_025": {"joins": 1949, "run_matches": 1144, "v6_nonmissing": 1945}, "hrrr_conus": {"joins": 1949, "run_matches": 0, "v6_nonmissing": 1949}}

The V6-derived views use assumed publication delays and remain a separate lineage. No
values are merged into V6. This collection certifies HRRR/GFS only; it does not certify
GEFS or every-cycle V6 HRRR/GFS behavior by implication.

## Freshness and limitations

- The original collection's immediate re-HEAD fields are validated as row lineage.
- The required immediate re-HEAD before evaluation is a new live operation and is not
  satisfied by this offline audit; `noaa_source_recheck_manifest.json` is absent from the mirror.
- The global `dataset_complete=false` verdict is preserved and blocks a full experiment.
- This is a geographic replication after prior repository exposure, not pristine confirmation.
- No model fitting, scoring, market data, GEFS qualification, or live source request was run.

## Output hashes

- `candidate_ledger.csv.gz`: `e60f1090645fc300fdf62c0de0df1e51d0e50263f8e1d463b55633dad1079f90`
- `selected_daily_forecasts.csv.gz`: `97be4dc143862c0a8e175283e1b0d006da61a5045d0ab094c9acfd481ee2746c`
- `selected_source_rows.csv.gz`: `59e79b8ab3750014f83608f4cbc177a4a9bf7ad9e07df3a667bb7df00a06e4c0`

Detailed row evidence is in `selected_source_rows.csv.gz`; all candidate reasons are in `candidate_ledger.csv.gz`.
