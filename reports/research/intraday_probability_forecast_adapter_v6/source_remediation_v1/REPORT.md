# V1 Source Remediation Report

## Verdict

**Retry-plan engineering: GO.** The package independently reconstructs the
final non-OK retry plan from the immutable terminal ledgers.

**Source coverage: NO-GO.** No retry or collector was launched. Coverage is
blocked until the 1,588 targeted jobs are retried and independently audited.

## Independent Integrity Gates

- Exactly eight evidence objects are checked: progress and terminal ledgers
  for GEFS, GFS, HRRR supplemental, and HRRR temperature.
- Committed trust roots are fixed in the independent validator: config
  `05dea6ebe4ab54f836819e72023d9d12e0893eb1fe40b3f6f6f6acfe262f2d68`,
  evidence lock
  `fe76358a24cbf58f24910613431872d02cbb6f8630f8df19e98dddaa02fec06e`, and
  transfer manifest
  `476f20cdf1ef4b0c4ebf4a4c01db81eff2a11eaa5fa0a6e094224e7594208cdc`.
- The validator is standard-library-only and imports neither builder nor
  collector code.
- It streams every terminal ledger, validates cadence, timestamp, status, and
  lineage, selects the final row per cycle, and compares every emitted retry
  field to an independent reconstruction.
- Refreshed output hashes do not authorize semantic mutations. Adversarial
  tests cover status/classification, duplicate/omit, retry manifests,
  cross-family summaries, and mutable coordinated trust roots.

## Reconciled Jobs

| Family | Expected cycles | Final non-OK | Jobs |
| --- | ---: | ---: | ---: |
| `gefs_operational_v1` | 11,637 | 18 | 18 |
| `gfs_gdex_v1` | 11,637 | 37 | 37 |
| `hrrr_supp_v1` | 69,819 | 767 | 767 |
| `hrrr_temp_v1` | 69,819 | 766 | 766 |

Total: **1,588** distinct family/cycle jobs. The 766 overlapping HRRR
timestamps remain two jobs, preserving both required products. No failure is
called permanent.

## Canonical Offline Outputs

The canonical output is the offline build at this directory. `--families`
only selects live probes; it cannot remove offline rows or family manifests.

| Artifact | SHA-256 |
| --- | --- |
| `final_non_ok_cycles.jsonl` | `2f33ab64e17754e0d049222c7ccb42f41eff93542eb914ca06eb44c4b6225e79` |
| `cross_family_cycle_summary.jsonl` | `6741cfd2e59c538471227d88c4e6e3dac9dc7725021cf3ae8bf8c5d7fa885dcf` |
| `retry_manifest_gefs_operational_v1.json` | `49e814c108c64653890d48c2272ddd1466366f7cb519a1eaba107ee2d15caa81` |
| `retry_manifest_gfs_gdex_v1.json` | `188b7ce945b49a0467ab28ed3e86a62a0abfa1555158e1d7d00c02c3a9e93cba` |
| `retry_manifest_hrrr_supp_v1.json` | `360b7f9fa7fc3262634807f2c73c22337aa2ec852ffd07443b9460575df520f7` |
| `retry_manifest_hrrr_temp_v1.json` | `0f2c2326ffd24708f304ec62104de98ee7d9bbc00d038b07d97a93bc0eeeedf2` |
| `summary.json` | `149f005e74f16b008d28992375bb2fa752ad711425a3cfdd268f7afcf5da4b10` |
| `targeted_retry_package_specification.json` | `01efc40dd727ae49557e16e89acb82cba12db81e8ff8a08da1a6d67e20feda84` |

## Fresh Bounded Live Smoke

Evidence is in
`source_remediation_v1/live_probe_smoke_20260820/`. Four requests were made,
one per family, with **0 response-body bytes** and no payload downloads.

| Family | Request | Status | Bytes | Conclusion |
| --- | --- | ---: | ---: | --- |
| GEFS | `.idx` range GET | 404 | 0 | unresolved pending live probe |
| GFS | archive file-server `.grib2` HEAD | 200 | 0 | metadata endpoint available |
| HRRR supplemental | `.zmetadata` range GET | 404 | 0 | unresolved pending live probe |
| HRRR temperature | `.zmetadata` range GET | 404 | 0 | unresolved pending live probe |

The GFS request is now constructed from the collector's file-server identity
template and selected forecast hour; malformed NCSS requests are rejected.
These probes are sample evidence only and do not establish permanent gaps.

## Verification

- Focused pytest: **11 passed**.
- Ruff: clean for builder, independent validator, and tests.
- Canonical offline validator: **PASS, 1,588 rows**.
- Two clean offline builds and independent validations: byte-identical
  canonical rows and manifests.
- No VM, collector, full payload collection, IAM change, or targeted retry was
  performed.

## Remaining NO-GO Blockers

1. The 1,588 targeted jobs still need an approved retry and post-retry audit.
2. Source availability remains unresolved; no live probe may be treated as
   proof of permanence.
3. Full-history execution still requires the previously identified pinned
   runtime, service account, and authorization package.
