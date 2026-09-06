# Geographic-v2 timestamp readiness V1 handoff

## Status

- **Integrity result:** PASS for the audited source subset and emitted evidence.
- **Experiment result:** **NO-GO** for the full geographic-v2 experiment.
- **Validated subset:** qualified for source characterization only.
- **Fresh live recheck:** not performed; the offline mirror has no fresh
  `noaa_source_recheck_manifest.json`.
- **Branch:** `main`.
- **Starting commit:** `2a548bbb81d076fe813e9437318e11805435af29`.
- **Implementation commits:** `07661ab`, `5d9a93d`, `16268af`.
- **Current local commit before the results refresh commit:**
  `744922bef98cd704b4faa7c3ce55fa34d8ed79bb`.

## Scope and inputs

The audit reads only the exact mirrored attempt named in `TASK.md`, with source
manifest SHA-256
`f765ab159e2a47362345232a543d75e961af334c0548fae8c57cf4fb6ca718ab`.
It validates all 42 manifest-listed files and uses the locked v2 policy:

- policy raw/normalized SHA-256:
  `f6e03cb2438922b4b2b7b8f41044603e285dd612cbf8274c498b556e757a1b53`
- policy canonical SHA-256:
  `6cd7b6aba1a2da9f8161c132cc8c891a14d43d5531f052714a55e2cf87089f6c`
- collector normalized SHA-256:
  `c66598738d968ea2661bfb95772863056f836bf295c7bc3d7bdf4f4ccc36b2bd`
- station catalog normalized SHA-256:
  `3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c`
- V6 lineage SHA-256:
  `6c89c04fba924e927aabffd673e37578ef04304b8edef036975debb7b5a688dc`

The code commit recorded in `validation.json` and `manifest.json` is
`744922bef98cd704b4faa7c3ce55fa34d8ed79bb`; its normalized/raw SHA-256 is
`4e3f8f3dffd62736dd3e19f6dd7c6d68b797ca8aba918f6a05515fc1a2d460b1`.

## Coverage and findings

- Source window: 2025-09-01 through 2026-06-30, 303 dates.
- Target stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Families: `hrrr_conus`, `gfs_025`.
- Summary inventory: 48,528 rows; 48,475 complete and 53 explicit errors;
  48,480 unique keys; 5 unresolved; 44 failed-then-recovered keys.
- Coverage inventory: 12,120 rows and 48,475 / 48,480 complete candidates.
- Target snapshots: 1,163,400 rows; selected evidence is 116,352 rows.
- Candidate ledger: 19,392 rows (4 candidate cycles for each of 4,848 slots);
  4,848 selected, 14,512 eligible older candidates, 32 excluded.
- Selected trajectories: 4,848 / 4,848 slots, with 4,820 24-hour, 14 23-hour,
  and 14 25-hour DST-aware trajectories.
- V6 joins: 1,949 station-date decisions, 7,796 four-family lineage rows,
  3,898 HRRR/GFS family joins; GFS run matches 1,144 / 1,945 nonempty V6
  cycles, HRRR run matches 0 / 1,949. The eight explicit V6 missing-cycle
  rows remain in the four-row decision groups.

The source rows retain historical NOAA GRIB/index Last-Modified, ETag, payload,
byte-range, URL, station/grid, and retrieval chronology certificates. Source
availability is the maximum GRIB/index Last-Modified over the selected full-day
trajectory, compared with the 05:00-local decision minus 15 minutes. These
metadata timestamps are not contemporaneous receipt proof. The global
`dataset_complete=false` state remains a blocking NO-GO. The collection covers
HRRR/GFS only and makes no GEFS or every-cycle V6 claim. No values were merged
into V6, and no model, market data, evaluator, or live NOAA request was run.

## Versioned outputs and SHA-256

- `REPORT.md`: `12e7169936e7a5843cd4166219e1ad89c9d8fadfffd3507dbee256b288b2aa3d`
- `validation.json`: `52c797483d97c3f63e748c2a3d233b5fc9c9642eab4a9ad699a87339cdbba011`
- `manifest.json`: `ac94fd94b2472752d3b37f41aa08b5d059c81f25395fe4ec3b97d5f703e94fcb`
- `candidate_ledger.csv.gz`: `e60f1090645fc300fdf62c0de0df1e51d0e50263f8e1d463b55633dad1079f90`
- `selected_daily_forecasts.csv.gz`: `97be4dc143862c0a8e175283e1b0d006da61a5045d0ab094c9acfd481ee2746c`
- `selected_source_rows.csv.gz`: `59e79b8ab3750014f83608f4cbc177a4a9bf7ad9e07df3a667bb7df00a06e4c0`

## Reproduction and verification

Commands run:

```text
.venv/Scripts/python.exe -m pytest -q tests/test_audit_geographic_v2_timestamp_readiness_v1.py
.venv/Scripts/python.exe -m ruff check scripts/research/audit_geographic_v2_timestamp_readiness_v1.py tests/test_audit_geographic_v2_timestamp_readiness_v1.py
.venv/Scripts/python.exe -m py_compile scripts/research/audit_geographic_v2_timestamp_readiness_v1.py tests/test_audit_geographic_v2_timestamp_readiness_v1.py
.venv/Scripts/python.exe scripts/research/audit_geographic_v2_timestamp_readiness_v1.py
```

Focused tests: **9 passed**. The independent row scan validated all 116,352
selected source rows with zero certificate failures. The independent selected
key comparison matched all 4,848 runs, trajectory availabilities, maxima, and
valid-hour counts against the lead reconstruction.

## Remote and next action

The exact remote is
`https://github.com/blueblankets/kalshi_weather_agent_loops.git`, branch
`main`. The implementation push was attempted and rejected by automatic review
as a high-impact direct default-branch publication. Read-only proof recorded
the exact remote, branch, commit payload, and clean local status; no workaround
or alternate publication path was used. Before this results refresh commit the
local branch was four commits ahead of `origin/main` at the baseline above.

Root should independently audit the generated files and then publish the
focused implementation/results commits through the authorized repository path.
Keep the full-experiment NO-GO, incomplete manifest, historical error history,
and freshness limitation intact.
