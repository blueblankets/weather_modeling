# Canonical Evidence Cloud Search Log — 2026-08-24

Read-only audit of Google Cloud surface reachable from account
`foodgao500@gmail.com` (project `kalshi-weather-research`), performed to make
every absence claim in `evidence_map_v1.json` reproducible. All commands used
`gcloud storage ls/describe/cat/cp` exclusively; no writes, no VMs, no jobs.

## Buckets enumerated

| Project | Buckets found |
|---|---|
| kalshi-weather-research | `gs://kalshi-weather-research-noaa-native-20260712/` (the only bucket) |
| project-2069a738-e252-4c99-ba5 | none |
| chrome-coast-499402-e5 | none |
| gen-lang-client-0660043846 | none |
| my-course-creator | none |

## Top-level prefixes of the research bucket

- `geographic-rich-native-v1/`
- `geographic-rich-native-v2/`
- `intraday-data-foundation-v1/`
- `locked-t24-native/`
- `market-prior-holdout/`
- `nbm-native-feature-v1/`
- `noaa-native-core-t24/`

Recursive listings completed for: `locked-t24-native/**` (36 objects),
`market-prior-holdout/**` (50), `nbm-native-feature-v1/**` (136). The remaining
prefixes were searched via server-side recursive wildcards below, which is the
authoritative method for the absence claims (it evaluates every object name in
the bucket).

## Wildcard searches over `gs://kalshi-weather-research-noaa-native-20260712/**`

| Pattern | Matches | Consequence |
|---|---:|---|
| `**/*transfer_manifest*` | 0 | The original launch-evidence `transfer_manifest.json` (lock-pinned `476f20cd…`) exists nowhere in cloud. |
| `**/*launch*` | 0 | No launch manifests or preflight artifacts were uploaded. |
| `**/*preflight*` | 0 | Confirms above. |
| `**/*smoke*` | 0 | Integration-smoke outputs/source manifest never uploaded. |
| `**/*bounded*` | 0 | Bounded end-to-end run artifacts never uploaded. |
| `**/*holdout_v3*` | 0 | Geographic-holdout-v3 coverage/fixture never uploaded (v2 exists; not substitutable). |
| `**/*.zip` | 28 | Enumerated all bundles; none contains launch evidence (see below). |
| `**/*manifest*.json` | 57 | Reviewed individually; relevant ones listed under "Manifests inspected". |
| `**/acis_KLAX*` | 1 + attempt copies | ACIS KLAX daily-max CSV located and recovered. |

Note: `gcloud storage ls -a` on the locked HRRR-supp checkpoint objects shows a
single live generation each, i.e., bucket versioning retains no earlier
snapshots (relevant to the Aug-4-era `b214f750…` progress-manifest state).

## Bundles (`**/*.zip`, 28 total)

Family/program bundles only: foundation config/script bundles (×5),
auxiliary-bronze (×3), GEFS/GFS/HRRR-temp collector bundles (×4), RAP bundles
(×4), geographic-rich-native-v2 bundles (×3), NBM bundles (×4), canary runner
bundle, locked-t24/market-prior input bundles, `noaa-native-core-t24/checkpoint_bundle.zip`.
None is a v6 launch-evidence bundle; none contains `transfer_manifest.json`
or a launch manifest.

## Manifests inspected

- `geographic-rich-native-v2/recovery/acis-20260728T232906Z-complete/manifest.json`
  plus both geo-v2 attempt `data/external/manifest.json`: pin
  `stations/acis_KLAX_daily_max.csv` = 5,775 bytes,
  `f19b9161b80271bdc66d62c4ab66d68419183bbda28c0a75c8ffbce197013379` (303 rows).
- `v6-april2025-canary/attempts/generation/source_manifest.json`: April-canary
  artifact only; explicitly NOT a substitute for integration-smoke evidence.
- `market-prior-holdout/.../holdout_market_manifest.json`: v1-era market holdout.

## Objects verified against the reviewed evidence lock

All eight versioned URIs from
`configs/intraday_probability_forecast_adapter_v6_full_history_evidence_lock.json`:
live `gcloud storage objects describe` matches every locked
generation/size/update-time field, and canonical serialization of the describe
output reproduces all eight locked `metadata_sha256` sidecar hashes exactly.

Downloads performed (read-only `cp`/`cat`) into ignored staging
`data/raw/evidence_recovery_staging/`:

| Object | Bytes | SHA-256 (verified) |
|---|---:|---|
| hrrr_supp progress_manifest.json#1786840749003612 | 3,912,841 | `6d831b3de014ec87…` |
| hrrr_supp terminal_records.jsonl#1786840404455970 | 102,637,238 | `70f12da4b9bf7353…` |
| acis_KLAX_daily_max.csv (recovery prefix) | 5,775 | `f19b9161b80271bd…` |
| sidecars (describe receipts ×8) | 7,802 | match lock metadata hashes |
| smoke run slices (276 objects, runs/ 2026-06) | verified via filename-embedded SHA + ledger `run_record_sha256` | n/a |

## Local mirror searches

`data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/`
(201,745 files): filename scans found no `transfer_manifest`, no
integration-smoke, no bounded-run, no holdout-v3, and no ACIS station CSVs —
consistent with the mirror's documented exclusions (checkpoints, bundles,
inputs, recovery packages).
