# Full-History Daily Outcome Collection V1

Status: **PASS for the frozen ACIS weather-proxy collection and independent artifact validation.** This milestone makes no model, calibration, market, settlement, or PnL claim.

## Scope

The run used the frozen contract in `configs/intraday_daily_outcomes_full_history_v1.json`:

- source: ACIS `StnData`, daily `maxt`, exact ICAO type-5 station identity;
- dates: 2018-07-01 through 2026-06-30 inclusive, 2,922 dates per station;
- stations: KATL, KAUS, KBOS, KDCA, KDEN, KDFW, KHOU, KLAS, KLAX, KMDW, KMIA, KMSP, KMSY, KNYC, KOKC, KPHL, KPHX, KSAT, KSEA, KSFO;
- surface: 20 stations, 58,440 station dates, 180 calendar-year chunks;
- policy: preserve ACIS `M`, blank, and unreturned dates as explicit missing statuses; never impute or substitute.

The checked-in input pins are config SHA-256 `85cacc6e70ee8016ac4a707d253c2e03fad3a3b36108c1bba255a07e72a1ccd8`, station-catalog SHA-256 `3eb7638563f288fc6f593ba727b7400cb0e70abc8916ee0c58fe96154758073c`, and collector SHA-256 `1f3113c0a5b612020fcc1e17c07c7f9d398ed234305de7014e4f7fe5e7770c10`.

## Execution

The collection ran on branch `main` from source baseline `23954d8` with:

```text
.venv\Scripts\python.exe scripts\research\collect_intraday_daily_outcomes_full_history_v1.py --config configs\intraday_daily_outcomes_full_history_v1.json --timeout 20 --attempts 2
```

It returned:

```text
PASS: 180/180 chunks; 58424 valid and 16 missing station-dates
```

All 180 chunks were accepted on their first attempt (`resumed=false` for every chunk). Evidence retrieval timestamps span `2026-09-06T05:51:01.281168+00:00` through `2026-09-06T05:51:25.855797+00:00`. These are collection receipt timestamps and do not establish historical label availability at any decision time.

## Coverage

The final station tables contain 58,424 valid rows and 16 missing rows. Every missing row is an ACIS source value with status `missing_source_value`; there are zero `missing_not_returned` rows.

| Station | Rows | Valid | Missing | Missing dates |
| --- | ---: | ---: | ---: | --- |
| KATL | 2,922 | 2,922 | 0 | — |
| KAUS | 2,922 | 2,922 | 0 | — |
| KBOS | 2,922 | 2,922 | 0 | — |
| KDCA | 2,922 | 2,922 | 0 | — |
| KDEN | 2,922 | 2,922 | 0 | — |
| KDFW | 2,922 | 2,922 | 0 | — |
| KHOU | 2,922 | 2,920 | 2 | 2022-05-31, 2025-01-24 |
| KLAS | 2,922 | 2,922 | 0 | — |
| KLAX | 2,922 | 2,920 | 2 | 2020-06-09, 2022-04-08 |
| KMDW | 2,922 | 2,921 | 1 | 2019-05-21 |
| KMIA | 2,922 | 2,922 | 0 | — |
| KMSP | 2,922 | 2,922 | 0 | — |
| KMSY | 2,922 | 2,922 | 0 | — |
| KNYC | 2,922 | 2,922 | 0 | — |
| KOKC | 2,922 | 2,922 | 0 | — |
| KPHL | 2,922 | 2,922 | 0 | — |
| KPHX | 2,922 | 2,922 | 0 | — |
| KSAT | 2,922 | 2,922 | 0 | — |
| KSEA | 2,922 | 2,922 | 0 | — |
| KSFO | 2,922 | 2,911 | 11 | 2018-07-01 through 2018-07-11 |

## Independent validation

The independent reconstruction in `.codex_tmp/outcome_audit_validate.py` did not import the collector. It passed all of the following:

- 180 append-only evidence record hashes;
- 180 content-addressed raw object hashes and byte counts;
- 180 reconstructed request bodies and request SHA-256 identities;
- returned station identifiers and coordinates against the locked catalog with the 0.15-degree tolerance;
- exact chunk date surfaces and parsed raw values/statuses;
- every parsed row and missing status against its raw JSON response;
- all 20 station CSVs, including row identity, value, status, raw-source hash, receipt timestamp, byte count, and SHA-256;
- the generated manifest against the independently checked artifacts and coverage.

The complete machine-readable result and all station artifact hashes are in [validation.json](validation.json). The copied generated manifest is in [manifest.json](manifest.json).

## Artifact pins

The ignored canonical output contains 180 raw JSON objects under `data/external/intraday_daily_outcomes_full_history_v1/raw/sha256/`, 180 evidence records, and 20 station CSVs. The evidence file is 234,586 bytes with SHA-256 `612929c6eb8cce9b588baeb53862028484df0a327032eb59fc9e527bd12ee17e`. The generated manifest is 61,943 bytes with SHA-256 `820e3c77032616119cdcfd51b4cbe91cf77ec0239cab3d9c423f11e59924f140`. The 20 station CSV byte counts and hashes are recorded in both `validation.json` and `manifest.json`; raw bulk data remains ignored and is not committed.

## Verification commands

The collector contract tests passed with a workspace-local pytest base directory because the host temp directory denied enumeration:

```text
.venv\Scripts\python.exe -m pytest -q --basetemp .codex_tmp\outcome_audit_pytest tests/test_collect_intraday_daily_outcomes_full_history_v1.py
........                                                                 [100%]
8 passed in 0.32s
```

The independent audit passed with:

```text
.venv\Scripts\python.exe .codex_tmp\outcome_audit_validate.py
```

The initial default pytest invocation produced 7 passes and one setup error from `C:\Users\foodg\AppData\Local\Temp\pytest-of-foodg` (`WinError 5`); rerunning with the workspace-local basetemp produced the complete 8/8 result.

## Interpretation and limitations

This is an ACIS weather-training proxy collection. It is not an authoritative Kalshi settlement layer, and it contains no market data or model evaluation. ACIS daily maxima can be revised after retrieval; the recorded receipt timestamp is not a historical availability certification. Downstream causal features must keep these labels separate from exact captured payouts and must retain the explicit missing rows rather than fill them.

The next useful step is to normalize the separately collected observation bronze over this exact station/date surface, then assemble and independently validate causal decision rows. Model execution remains outside this milestone.
