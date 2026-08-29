# V6 Full-History Launch Readiness

Status date: 2026-08-28.

This report covers only the V6 full-history launch-readiness package. A bounded
canary VM and dedicated cloud IAM identity were provisioned and verified; no
full-history materialization, forecast-quality claim, alpha claim, PnL claim,
or live trading claim is made.

## Verdicts

| Gate | Verdict | Reason |
|---|---|---|
| Evidence/source engineering | GO | The committed reviewed eight-object lock binds exact unversioned and versioned URIs, generations, sizes, content hashes, metadata hashes, and update times. A local transfer-manifest rewrite cannot change that trust root. |
| Package/resume/upload engineering | GO | The runner uses semantic terminal reconciliation, immutable semantic lineage, strict remote read/list errors, exact object-set verification, versioned checkpoint states, and compare-and-swap CURRENT publication. |
| Source-data readiness | GO | A generation-pinned recovery overlay supplies 1,522 recovered cycles, while exact-cycle evidence accounts for the remaining 66 terminal source gaps without a broad status allowlist. |
| IAM/runtime readiness | GO | The dedicated runtime identity has no project-level roles, can read the source namespace, can create only under the V6 derived namespace, and cannot create in the raw area or overwrite/delete derived objects. The successful canary runtime is frozen as an immutable reviewed image. |
| Execution authorization | NO-GO | The separate execution-authorization artifact remains absent by design. A GO data manifest alone is not sufficient to create a VM. |
| Overall launch | NO-GO | Only the separate owner execution authorization remains NO-GO. No full-history execution was started. |

The current preflight is `FULL_HISTORY_PREFLIGHT_20260828.json` (internal
manifest SHA-256 `2e1eb04c68c80479f3007586b13be0239068f73ababa54c1501d91622ff01b23`).
The independent validator returns `PASS`, with package engineering, source
data, and IAM/runtime all `GO`, execution authorization `NO-GO`, and zero raw
payload reads. Full recovery-overlay details are in
`SOURCE_RECOVERY_OVERLAY_V3.md`; cloud canary and cost evidence are in
`GCP_IAM_CANARY_20260828.md`.

## Superseded 2026-08-16 baseline

The evidence and blocker counts below record the original pre-recovery
baseline. They remain useful audit history but are no longer the current source
readiness verdict.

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

Reviewed evidence lock SHA-256 (committed, small, and independently pinned in
the validator):
`fe76358a24cbf58f24910613431872d02cbb6f8630f8df19e98dddaa02fec06e`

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
`aff1af9bec24a41643230a33b958a54eba052af4e2f214e8a24f25aad2cccdc3`

Independent validator result: PASS, with overall `launch_readiness: NO-GO`.

The raw-free review bundle validated with SHA-256:
`fabe3de6b120c348ade4d32bfd5cd112cbc0f76ea1d0ec372cb82c0005e75185`

## Source Blockers

The all-station interval remains 2018-07-13 through 2026-06-29 local date.
The union UTC window is 2018-07-13T04:00:00Z through
2026-06-30T07:00:00Z.

| Family | Window cycles | OK cycles | Blocked cycle evidence |
|---|---:|---:|---:|
| GEFS operational | 11,637 | 11,619 | 18 |
| GFS GDEX | 11,637 | 11,600 | 37 |
| HRRR supplemental | 69,819 | 69,052 | 767 |
| HRRR temperature | 69,819 | 69,053 | 766 |

Evidence details:

- GEFS: 18 unique final non-OK cycles. Separately, the progress terminal count,
  final-status summary, and missing-cycle partition do not reconcile.
- GFS: 37 unique final non-OK cycles. Separately, the progress final-status
  summary and missing-cycle partition do not reconcile.
- HRRR supplemental: 767 unique final non-OK cycles. The raw ledger also has
  four duplicate JSONL rows and a stale progress missing-cycle partition.
- HRRR temperature: 766 unique final non-OK cycles. Separately, its progress
  terminal count, final-status summary, and missing-cycle partition do not
  reconcile.

These evidence-quality failures are launch blockers, but they are not added to
the unique blocked-cycle totals above. A cycle shown in a historical failed
list and as a final non-OK terminal row is counted once.

No source gap is accepted by inference. The frozen contract currently allows no
terminal gap statuses.

## Engineering Changes

The package now has:

- A bounded GCS evidence capture CLI that fetches only exact pinned progress and terminal objects and records generation, size, retrieval UTC, SHA-256, and metadata sidecars. Its optional reviewed-lock mode re-describes and re-reads the eight immutable objects without touching forecast payloads.
- A preflight that consumes only the verified transfer manifest, streams terminal JSONL, derives last status by cycle, and separates engineering validity from source-data NO-GO blockers.
- A stdlib-only independent validator that imports none of the preflight, runner, or V6 builder modules.
- A month runner that clamps first/interior/last month dates, restores remote checkpoints by immutable semantic lineage rather than ephemeral paths, fails on remote read/list errors, verifies every uploaded object before deletion, and publishes versioned checkpoints plus compare-and-swap CURRENT pointers.
- A raw-free deterministic bundle builder and independent ZIP validator bound to a committed reviewed package lock. Coordinated replacement of bundle code and its self-authored manifest is rejected.
- A startup script that checks runtime commands/imports, validates the ZIP, verifies the package, mounts raw input read-only, and refuses execution unless both launch readiness and separate execution authorization are GO.
- A PowerShell helper that requires a verified service account, complete authorization bindings, and a separately reviewed immutable image selfLink before VM creation. Image families and self-equality image checks are rejected.

The scale estimate remains 287,176,480 rows, 3.83 GB retained output, and
140,911.5 seconds (about 39.1 hours) on the April-canary reference VM. The
correct conservative shard estimate is 7,680 to 15,360, not a false exact
count: each local-month job can emit a second UTC-month partition for every
station/model at its boundary. The April canary exhibited that upper-bound
behavior for its month.

## Verification

Commands run:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_intraday_probability_forecast_adapter_v6_full_history_launch.py -q
.\.venv\Scripts\python.exe -m ruff check scripts\research\capture_v6_full_history_gcs_evidence.py scripts\research\preflight_intraday_probability_forecast_adapter_v6_full_history.py scripts\research\validate_intraday_probability_forecast_adapter_v6_full_history_launch.py scripts\research\run_v6_full_history_months.py scripts\research\build_v6_full_history_launch_bundle.py scripts\research\validate_v6_full_history_launch_bundle.py tests\test_intraday_probability_forecast_adapter_v6_full_history_launch.py
powershell -NoProfile -ExecutionPolicy Bypass -Command '$tokens=$null; $errors=$null; [System.Management.Automation.Language.Parser]::ParseFile("scripts/research/launch_v6_full_history_vm.ps1",[ref]$tokens,[ref]$errors) > $null; if ($errors.Count) { exit 1 }'
& 'C:\Program Files\Git\bin\bash.exe' -n scripts/research/gcp_v6_full_history_startup.sh
git diff --check -- configs\intraday_probability_forecast_adapter_v6_full_history_launch.json scripts\research\capture_v6_full_history_gcs_evidence.py scripts\research\preflight_intraday_probability_forecast_adapter_v6_full_history.py scripts\research\validate_intraday_probability_forecast_adapter_v6_full_history_launch.py scripts\research\run_v6_full_history_months.py scripts\research\build_v6_full_history_launch_bundle.py scripts\research\validate_v6_full_history_launch_bundle.py scripts\research\gcp_v6_full_history_startup.sh scripts\research\launch_v6_full_history_vm.ps1 tests\test_intraday_probability_forecast_adapter_v6_full_history_launch.py
```

Focused full-history and V6 tests: 51 passed. Ruff: passed. PowerShell parse: passed. Bash syntax:
passed using Git Bash. Diff check: passed with line-ending warnings only.

Accepted canonical V6 and April-canary artifacts were checked by scoped diff
against commit `36e851d`; no differences were present.
