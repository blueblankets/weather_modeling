# V1 Source Remediation Report

## Scope And Verdict

**Retry-plan engineering: GO.** The package verifies the immutable eight-object
evidence set, reconciles append-only ledgers to final cycle states, and emits
only final non-OK cycles as targeted retry jobs.

**Source coverage: NO-GO.** Coverage remains blocked until an approved targeted
retry is run against the existing checkpoints and an independent post-retry
audit verifies the resulting terminal ledgers. This package did not launch a
VM, restart a collector, bulk-collect data, modify IAM, or execute a retry.

## Immutable Inputs

- Evidence lock: `configs/intraday_probability_forecast_adapter_v6_full_history_evidence_lock.json`
  - canonical SHA-256: `fe76358a24cbf58f24910613431872d02cbb6f8630f8df19e98dddaa02fec06e`
- Transfer manifest: `../full_history_launch_evidence_20260816/transfer_manifest.json`
  - canonical SHA-256: `476f20cdf1ef4b0c4ebf4a4c01db81eff2a11eaa5fa0a6e094224e7594208cdc`
- Evidence objects: exactly eight, one `progress` and one append-only
  `terminal` ledger for each of GEFS, GFS, HRRR supplemental, and HRRR
  temperature. URI, GCS generation, size, content SHA, metadata SHA, and
  metadata sidecar identity are checked before any ledger is parsed.

The retry window is independently pinned here rather than inferred from the
launch configuration: hourly HRRR `2018-07-13T05Z` through `2026-06-30T07Z`,
and six-hour GFS/GEFS `2018-07-13T06Z` through `2026-06-30T06Z`.

## Final-Cycle Reconciliation

Only the last row per `model_cycle_utc` is used. Raw append-only row counts are
recorded for provenance but never used as cycle counts.

| Family | Expected final cycles | Final non-OK | Classification |
| --- | ---: | ---: | --- |
| `gefs_operational_v1` | 11,637 | 18 | 17 unresolved pending live probe; 1 retry candidate |
| `gfs_gdex_v1` | 11,637 | 37 | 22 retry candidates; 15 unresolved pending live probe |
| `hrrr_supp_v1` | 69,819 | 767 | unresolved pending live probe |
| `hrrr_temp_v1` | 69,819 | 766 | unresolved pending live probe |

There are 1,588 distinct family/cycle retry jobs. The 766 shared HRRR cycle
timestamps remain **two separate jobs** where both families are missing; no
cross-family deduplication can erase either required data product.

No row is classified as `permanent_gap`. A historical 404, invalid identity,
or payload failure is insufficient evidence of permanent archive absence.

## Outputs

All JSON and JSONL output is canonical JSON with sorted keys and a trailing
newline.

| Artifact | SHA-256 | Bytes |
| --- | --- | ---: |
| `final_non_ok_cycles.jsonl` | `2f33ab64e17754e0d049222c7ccb42f41eff93542eb914ca06eb44c4b6225e79` | 1,647,307 |
| `cross_family_cycle_summary.jsonl` | `6741cfd2e59c538471227d88c4e6e3dac9dc7725021cf3ae8bf8c5d7fa885dcf` | 113,563 |
| `retry_manifest_gefs_operational_v1.json` | `49e814c108c64653890d48c2272ddd1466366f7cb519a1eaba107ee2d15caa81` | 17,904 |
| `retry_manifest_gfs_gdex_v1.json` | `188b7ce945b49a0467ab28ed3e86a62a0abfa1555158e1d7d00c02c3a9e93cba` | 36,634 |
| `retry_manifest_hrrr_supp_v1.json` | `360b7f9fa7fc3262634807f2c73c22337aa2ec852ffd07443b9460575df520f7` | 894,460 |
| `retry_manifest_hrrr_temp_v1.json` | `0f2c2326ffd24708f304ec62104de98ee7d9bbc00d038b07d97a93bc0eeeedf2` | 699,093 |
| `summary.json` | `4f11b15d89536f1b2512f747dc4bbfef1aa4f9cb1c5b7adc5b84d5af805ca8b4` | 3,592 |
| `live_probe_results.jsonl` | `7f4150b5683b2d3e42dfa746ee3f8584c1627106f6954de307d57d851ce9d69a` | 1,979 |

`targeted_retry_package_specification.json` explicitly specifies checkpoint
restore and schedules only the listed final non-OK cycles. It is a
non-executable specification, not a launch command.

## Bounded Live Smoke

Four representative final failures were probed once each with metadata/index
requests only. The configured cap was eight probes and 10 MiB; the measured
body transfer was **0 bytes**.

| Family | Cycle | Request | Response | Conclusion |
| --- | --- | --- | ---: | --- |
| GEFS | `2018-10-24T00Z` | 64 KiB-range `.idx` GET | 404 | unresolved pending live probe |
| GFS | `2018-09-02T12Z` | NCSS metadata HEAD | 400 | unresolved pending live probe |
| HRRR supplemental | `2018-07-21T18Z` | `.zmetadata` range GET | 404 | unresolved pending live probe |
| HRRR temperature | `2018-07-21T18Z` | `.zmetadata` range GET | 404 | unresolved pending live probe |

These four observations do not establish permanence for any individual cycle
or failure class. They merely show that the representative source objects are
still not available through the previously used small metadata/index request.

## Verification

```powershell
.\.venv\Scripts\pytest.exe tests\test_intraday_probability_forecast_source_remediation_v1.py -q
# 4 passed (one unrelated pytest-cache permission warning)

.\.venv\Scripts\ruff.exe check scripts\research\build_intraday_probability_forecast_source_remediation_v1.py scripts\research\validate_intraday_probability_forecast_source_remediation_v1.py tests\test_intraday_probability_forecast_source_remediation_v1.py
# All checks passed

.\.venv\Scripts\python.exe scripts\research\build_intraday_probability_forecast_source_remediation_v1.py
.\.venv\Scripts\python.exe scripts\research\validate_intraday_probability_forecast_source_remediation_v1.py
# PASS, 1,588 rows
```

Two clean offline builds and independent validations produced identical
`final_non_ok_cycles.jsonl` SHA-256 values and identical build-manifest
SHA-256 values. The validator is stdlib-only and imports neither the builder
nor any collector code.

## Remaining Decisions

1. Approve a targeted retry implementation only after it restores each
   immutable checkpoint lineage and accepts the four family manifests without
   enumerating successful cycles.
2. Decide per source family whether the next investigation should use a
   different documented metadata/index endpoint before treating any failure as
   an archive gap.
3. Require an independent post-retry terminal-ledger audit before changing
   the source-coverage verdict.
