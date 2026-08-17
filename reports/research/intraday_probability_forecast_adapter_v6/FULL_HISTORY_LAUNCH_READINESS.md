# V6 Full-History Launch Readiness

Status date: 2026-08-16.

This report covers only the V6 full-history launch-readiness package. No VM,
full-history materialization, cloud IAM provisioning, forecast-quality claim,
alpha claim, PnL claim, or live trading claim is made.

## Verdicts

| Gate | Verdict | Reason |
|---|---|---|
| Package engineering | GO | Evidence capture, preflight, independent validator, month runner, bundle validator, startup, and launch helper now fail closed around the reviewed package boundaries. |
| Source-data readiness | NO-GO | The live checkpoint evidence proves stale/incomplete terminal ledgers and unresolved required cycles across all four required source families. |
| IAM/runtime readiness | NO-GO | The config requires a dedicated least-privilege service account, but no verified service account identity is supplied. A read-only `gcsfuse` mount does not prevent broad API writes by itself. |
| Execution authorization | NO-GO | The separate execution-authorization artifact remains absent by design. A GO data manifest alone is not sufficient to create a VM. |
| Overall launch | NO-GO | Source data, IAM/runtime, and execution authorization are not all GO. |

## Live Metadata Evidence

Capture command:

```powershell
.\.venv\Scripts\python.exe scripts\research\capture_v6_full_history_gcs_evidence.py `
  --config configs\intraday_probability_forecast_adapter_v6_full_history_launch.json `
  --output-dir reports\research\intraday_probability_forecast_adapter_v6\full_history_launch_evidence_20260816 `
  --gcloud E:\Projects\google-cloud-sdk\bin\gcloud.cmd
```

The capture fetched exactly eight checkpoint metadata objects: four progress
objects and four terminal ledgers. It performed zero forecast-payload reads.
The captured ledger directory is 219,640,267 bytes and is intentionally kept as
local evidence rather than committed as large Git history.

Transfer manifest SHA-256:
`476f20cdf1ef4b0c4ebf4a4c01db81eff2a11eaa5fa0a6e094224e7594208cdc`

| Family | Role | GCS generation | Bytes | SHA-256 prefix |
|---|---|---:|---:|---|
| GEFS operational | progress | 1785440434592313 | 730 | `9cf8da5023f0` |
| GEFS operational | terminal | 1785440436711509 | 11,711,053 | `a04677e7393d` |
| GFS GDEX | progress | 1785366376346212 | 1,620 | `5e88c8746b77` |
| GFS GDEX | terminal | 1785366378873826 | 11,452,826 | `c3c5d78e6bab` |
| HRRR supplemental | progress | 1786840749003612 | 3,912,841 | `6d831b3de014` |
| HRRR supplemental | terminal | 1786840404455970 | 102,637,238 | `70f12da4b9bf` |
| HRRR temperature | progress | 1785382158616685 | 14,168 | `a38cb83f1f9c` |
| HRRR temperature | terminal | 1785382168165778 | 89,890,268 | `e90bb042a71d` |

## Preflight And Validator

Two clean preflight runs produced byte-identical launch manifests:

- `reports/research/intraday_probability_forecast_adapter_v6/full_history_launch_preflight_20260816_a/launch_manifest.json`
- `reports/research/intraday_probability_forecast_adapter_v6/full_history_launch_preflight_20260816_b/launch_manifest.json`

Launch manifest SHA-256:
`7a109d8f04362eb09ffb360e1e0a8834f146da02dfd3304e570de2eb0dca1eb8`

Independent validator result: PASS, with overall `launch_readiness: NO-GO`.

The raw-free review bundle validated with SHA-256:
`5e3ef58fb0b2c646ebbc8a7c6e128342356e3bbc73cf2c56f4591048d544b5a9`

## Source Blockers

The all-station interval remains 2018-07-13 through 2026-06-29 local date.
The union UTC window is 2018-07-13T04:00:00Z through
2026-06-30T07:00:00Z.

| Family | Window cycles | OK cycles | Blocked cycle evidence |
|---|---:|---:|---:|
| GEFS operational | 11,637 | 11,619 | 22 |
| GFS GDEX | 11,637 | 11,600 | 77 |
| HRRR supplemental | 69,819 | 69,052 | 1,540 |
| HRRR temperature | 69,819 | 69,053 | 1,355 |

Evidence details:

- GEFS: progress terminal count is stale (`12,411` vs terminal rows `12,414`), progress status counts are stale, progress missing-cycle partition is stale, one pending cycle is in-window, and 18 in-window terminal rows are non-OK (`source_not_listed` or `index_selection_failed`).
- GFS: progress terminal count is stale (`12,371` vs terminal rows `13,916`), progress status counts are stale, progress missing-cycle partition is stale, 37 in-window cycles are pending, and 37 in-window terminal rows are non-OK (`decode_failed`, `source_identity_invalid`, or `source_request_failed`).
- HRRR supplemental: the terminal ledger contains 4 duplicate JSONL rows, progress terminal count is stale (`69,084` vs terminal rows `75,254`), progress missing-cycle partition is stale, 767 in-window cycles are failed, and 767 in-window terminal rows are non-OK (`source_identity_invalid`, `source_not_listed`, or `source_payload_invalid`).
- HRRR temperature: progress terminal count is stale (`69,265` vs terminal rows `71,023`), progress status counts are stale, progress missing-cycle partition is stale, 586 in-window cycles are pending, and 766 in-window terminal rows are non-OK (`source_identity_invalid`, `source_not_listed`, or `source_payload_invalid`).

No source gap is accepted by inference. The frozen contract currently allows no
terminal gap statuses.

## Engineering Changes

The package now has:

- A bounded GCS evidence capture CLI that fetches only exact pinned progress and terminal objects and records generation, size, retrieval UTC, SHA-256, and metadata sidecars.
- A preflight that consumes only the verified transfer manifest, streams terminal JSONL, derives last status by cycle, and separates engineering validity from source-data NO-GO blockers.
- A stdlib-only independent validator that imports none of the preflight, runner, or V6 builder modules.
- A month runner that clamps first/interior/last month dates, restores remote checkpoints before work, verifies uploaded manifests/lineage/shards by readback before deletion, and publishes versioned checkpoints plus a current pointer.
- A raw-free deterministic bundle builder and independent ZIP validator.
- A startup script that checks runtime commands/imports, validates the ZIP, verifies the package, mounts raw input read-only, and refuses execution unless both launch readiness and separate execution authorization are GO.
- A PowerShell helper that requires a verified service account and separate authorization artifact before VM creation, pins the VM image identity, sets boot disk size, and preserves stop-not-delete semantics.

## Verification

Commands run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_intraday_probability_forecast_adapter_v6_full_history_launch.py -q
.\.venv\Scripts\python.exe -m ruff check scripts\research\capture_v6_full_history_gcs_evidence.py scripts\research\preflight_intraday_probability_forecast_adapter_v6_full_history.py scripts\research\validate_intraday_probability_forecast_adapter_v6_full_history_launch.py scripts\research\run_v6_full_history_months.py scripts\research\build_v6_full_history_launch_bundle.py scripts\research\validate_v6_full_history_launch_bundle.py tests\test_intraday_probability_forecast_adapter_v6_full_history_launch.py
powershell -NoProfile -ExecutionPolicy Bypass -Command '$tokens=$null; $errors=$null; [System.Management.Automation.Language.Parser]::ParseFile("scripts/research/launch_v6_full_history_vm.ps1",[ref]$tokens,[ref]$errors) > $null; if ($errors.Count) { exit 1 }'
& 'C:\Program Files\Git\bin\bash.exe' -n scripts/research/gcp_v6_full_history_startup.sh
git diff --check -- configs\intraday_probability_forecast_adapter_v6_full_history_launch.json scripts\research\capture_v6_full_history_gcs_evidence.py scripts\research\preflight_intraday_probability_forecast_adapter_v6_full_history.py scripts\research\validate_intraday_probability_forecast_adapter_v6_full_history_launch.py scripts\research\run_v6_full_history_months.py scripts\research\build_v6_full_history_launch_bundle.py scripts\research\validate_v6_full_history_launch_bundle.py scripts\research\gcp_v6_full_history_startup.sh scripts\research\launch_v6_full_history_vm.ps1 tests\test_intraday_probability_forecast_adapter_v6_full_history_launch.py
```

Focused tests: 7 passed. Ruff: passed. PowerShell parse: passed. Bash syntax:
passed using Git Bash. Diff check: passed with line-ending warnings only.

Accepted canonical V6 and April-canary artifacts were checked by scoped diff
against commit `36e851d`; no differences were present.
