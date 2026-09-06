# Handoff: Full-History Daily Outcomes V1

Status: **PASS** for collection and independent validation.

Branch: `main`.

Collection source baseline: `23954d8`.

Frozen scope: exact ICAO stations KATL, KAUS, KBOS, KDCA, KDEN, KDFW, KHOU, KLAS, KLAX, KMDW, KMIA, KMSP, KMSY, KNYC, KOKC, KPHL, KPHX, KSAT, KSEA, KSFO; 2018-07-01 through 2026-06-30; 180 chunks; 58,440 explicit station-date rows.

Collection command:

```text
.venv\Scripts\python.exe scripts\research\collect_intraday_daily_outcomes_full_history_v1.py --config configs\intraday_daily_outcomes_full_history_v1.json --timeout 20 --attempts 2
```

Result: `PASS: 180/180 chunks; 58424 valid and 16 missing station-dates`. All chunks were first-attempt accepts. Missing rows are 16 ACIS `M` values: KHOU 2022-05-31 and 2025-01-24; KLAX 2020-06-09 and 2022-04-08; KMDW 2019-05-21; KSFO 2018-07-01 through 2018-07-11. No values were imputed or substituted.

Independent validation command:

```text
.venv\Scripts\python.exe .codex_tmp\outcome_audit_validate.py
```

Result: `PASS`. The audit independently rebuilt request identities, checked all evidence and raw hashes, checked returned station identity and coordinates, rebuilt every parsed row from raw JSON, and matched all 20 station CSVs and the generated manifest.

Tests:

```text
.venv\Scripts\python.exe -m pytest -q --basetemp .codex_tmp\outcome_audit_pytest tests/test_collect_intraday_daily_outcomes_full_history_v1.py
8 passed in 0.32s
```

Tracked result files for the focused milestone:

- `reports/research/intraday_daily_outcomes_full_history_v1/REPORT.md`
- `reports/research/intraday_daily_outcomes_full_history_v1/validation.json`
- `reports/research/intraday_daily_outcomes_full_history_v1/manifest.json`
- `reports/research/intraday_daily_outcomes_full_history_v1/HANDOFF.md`

Artifact pins: evidence SHA-256 `612929c6eb8cce9b588baeb53862028484df0a327032eb59fc9e527bd12ee17e` (234,586 bytes, 180 records); generated manifest SHA-256 `820e3c77032616119cdcfd51b4cbe91cf77ec0239cab3d9c423f11e59924f140` (61,943 bytes); 180 raw objects; station CSV hashes in `validation.json` and `manifest.json`.

Limitations: ACIS is a weather proxy only. Receipt timestamps are not historical label availability, and ACIS values can be revised. This handoff contains no model metrics, market data, settlement labels, or PnL claims. Keep missing statuses explicit in downstream work and preserve this proxy separately from exact captured payouts.

The parent agent should add the matching WORKFLOW status in the same results commit, stage only that workflow change plus the four listed report files, push immediately, and record the resulting commit hash here or in the parent handoff. Raw bulk output remains ignored under `data/external/intraday_daily_outcomes_full_history_v1/`.
