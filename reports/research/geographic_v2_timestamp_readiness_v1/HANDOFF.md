# Geographic-v2 timestamp readiness V1 handoff

The final lead acceptance and repairs are recorded in `AUDIT.md`.

## Status

- **Integrity result:** PASS for the audited source subset and emitted evidence.
- **Experiment result:** **NO-GO** for the full geographic-v2 experiment.
- **Validated subset:** qualified for source characterization only.
- **Fresh live recheck:** not performed; the offline mirror has no fresh
  `noaa_source_recheck_manifest.json`.
- **Branch:** `main`.
- **Starting commit:** `2a548bbb81d076fe813e9437318e11805435af29`.
- **Implementation commits:** `07661ab`, `5d9a93d`, `16268af`.
- **Lead repair commit published before final evidence regeneration:**
  `1d081250f578c865f9390783e0d97540408c3d12`.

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
`1d081250f578c865f9390783e0d97540408c3d12`; its normalized/raw SHA-256 is
`478c9549359279d434076333fa6b033e0beba86510d61b940788766aeee05bbb`.

## Coverage and findings

- Source window: 2025-09-01 through 2026-06-30, 303 dates.
- Target stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Families: `hrrr_conus`, `gfs_025`.
- Summary inventory: 48,528 rows; 48,475 complete and 53 explicit errors;
  48,480 unique keys; 5 unresolved; 44 failed-then-recovered keys.
- Coverage inventory: 12,120 rows and 48,475 / 48,480 complete candidates.
- Target snapshots: 465,360 rows; selected evidence is 116,352 rows.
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

- `REPORT.md`: `39bf6557c7a1232ba7058f700bf2b852fc30277d33523454d3b1898bfaee704d`
- `validation.json`: `2d9309467b567f0384ba4944c9135bcc561c93fdb0263bfa0619e74725043a09`
- `manifest.json`: `1d7c603bfff0b94e721329f9862c1d784a353f0b04ba4f991630c777a699d594`
- `candidate_ledger.csv.gz`: `e60f1090645fc300fdf62c0de0df1e51d0e50263f8e1d463b55633dad1079f90`
- `selected_daily_forecasts.csv.gz`: `6d853ca74557db7b1c86cd152062719d6b194544a531378f64b8effab866b3d5`
- `selected_source_rows.csv.gz`: `59e79b8ab3750014f83608f4cbc177a4a9bf7ad9e07df3a667bb7df00a06e4c0`

## Reproduction and verification

Commands run:

```text
.venv/Scripts/python.exe -m pytest -q tests/test_audit_geographic_v2_timestamp_readiness_v1.py
.venv/Scripts/python.exe -m ruff check scripts/research/audit_geographic_v2_timestamp_readiness_v1.py tests/test_audit_geographic_v2_timestamp_readiness_v1.py
.venv/Scripts/python.exe -m py_compile scripts/research/audit_geographic_v2_timestamp_readiness_v1.py tests/test_audit_geographic_v2_timestamp_readiness_v1.py
.venv/Scripts/python.exe scripts/research/audit_geographic_v2_timestamp_readiness_v1.py
```

Focused tests after lead repair: **12 passed**. The independent row scan validated all 116,352
selected source rows with zero certificate failures. The independent selected
key comparison matched all 4,848 runs, trajectory availabilities, maxima, and
valid-hour counts against the lead reconstruction.

## Remote and next action

The exact remote is
`https://github.com/blueblankets/kalshi_weather_agent_loops.git`, branch `main`.
Luna's initial pushes were rejected by automatic review. Lead verified the
explicit user authorization and exact payload, then successfully pushed the
worker history and repair as `1d08125` before regenerating final evidence.
See `AUDIT.md` for the process deviation and completed independent checks.
The full-experiment NO-GO, historical error history, and freshness limitation
remain explicit. No model-performance conclusion follows from this audit.
