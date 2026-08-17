# V6 Full-History Launch Readiness

**Verdict: NO-GO for launch readiness as of 2026-08-16.** This report covers
only the prepared package, not a full-history execution, forecast quality,
trading alpha, or profitability.

## Scope

The package binds the four immutable checkpoint roots used by the accepted
April 2025 canary: HRRR temperature, HRRR supplemental variables, GFS GDEX,
and GEFS operational. It explicitly excludes RAP. All 20 configured stations
are selected from the pinned station catalog. Raw input is designed to be read
only through a `gcsfuse -o ro` mount of
`intraday-data-foundation-v1`; no package command copies or relabels a raw
archive.

The all-station, all-timezone intersection is **2018-07-13 through
2026-06-29 local date**. The start loses the partial July 12 HRRR day and the
end loses June 30 for Pacific-time stations. This is derived from the actual
checkpoint endpoints, not the generic V6 authorization horizon.

## Current blockers

The actual metadata-only preflight was run from a clean temporary directory
against the four current GCS progress manifests. Its canonical manifest hash
is `195b7455edeaea75b607e6f44904233c7a1ac819755fa8e9cbeb8a2db1934b32`, its
file SHA-256 is `2f97c191c770f1747fcd6791bf56eb4c9691d67fe92a1d8b3466cad4d8070232`,
and its independent package validator returned `PASS` with `NO-GO` readiness.
It performed zero payload reads.

Checkpoint progress evidence records unresolved required cycles in the exact
all-station interval:

| Family | Evidence at last audited checkpoint | Launch consequence |
|---|---:|---|
| HRRR temperature | 586 pending and 180 non-OK terminal rows | No launch |
| HRRR supplemental | 767 failed cycles | No launch |
| GFS GDEX | 37 in-window pending cycles (41 declared overall) | No launch |
| GEFS operational | 1 pending and 17 non-OK terminal rows | No launch |

The preflight will regenerate exact in-window counts from the checkpoint
metadata and fails closed on every unresolved required input. A legacy
`source_not_listed` status is a blocker, not an accepted gap. No full-history
VM was created or started for this package.

## Prepared commands

```powershell
# Metadata-only evidence capture, using the exact GCS progress objects.
python scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py `
  --evidence-dir <checkpoint-metadata-only-directory> `
  --output <clean-directory>/launch_manifest.json

python scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py `
  --manifest <clean-directory>/launch_manifest.json

python scripts/research/build_v6_full_history_launch_bundle.py `
  --launch-manifest <clean-directory>/launch_manifest.json `
  --output <clean-directory>/v6-full-history-launch.zip
```

The unlaunched runner is
`scripts/research/gcp_v6_full_history_startup.sh`. It verifies its own SHA,
the pinned bundle generation/SHA, launch-config SHA, catalog SHA, the
independent validator, and a `GO` manifest before invoking a builder. It uses
month-isolated V6 generations, a durable remote month checkpoint, and
read-after-write hash verification before deleting only a verified local
derived month output. It powers the VM off on success or terminal failure.

## Measured scaling estimate

The estimate is linear only, from the independently audited April 2025
four-station canary: 592,320 rows, 7,908,213 output bytes, 290.639 seconds,
261,364 KiB peak RSS, and 22 peak file descriptors for 120 station-days.
For 58,180 station-days (20 stations across 2018-07-13 through 2026-06-29),
the measured-linear estimate is **287,176,480 rows**, **3,834,165,270 bytes**
of output, and **140,911.5 seconds (39.14 hours)** on the same single
`e2-standard-4` reference. Peak RSS/FD estimates remain 261,364 KiB/22 because
V6 is month-bounded. The expected number of shards is `20 stations x 4 models
x 96 months = 7,680`. These are estimates, not an execution result or a cloud
price claim; actual output remains conditional on the gap gate becoming `GO`.

## Package paths

- Config: `configs/intraday_probability_forecast_adapter_v6_full_history_launch.json`
- Metadata preflight: `scripts/research/preflight_intraday_probability_forecast_adapter_v6_full_history.py`
- Independent validator: `scripts/research/validate_intraday_probability_forecast_adapter_v6_full_history_launch.py`
- Bundle helper: `scripts/research/build_v6_full_history_launch_bundle.py`
- Cloud runner: `scripts/research/gcp_v6_full_history_startup.sh`
- Month orchestrator: `scripts/research/run_v6_full_history_months.py`

The final locally built, raw-free package was deterministic across two clean
builds: SHA-256 `0027788a8e09fe1b24b74a4ae4f0a601bd6827f746e90afdd94df97c68003831`.
Its launch-config SHA-256 is
`d7991240dfc547aa4353f11bc55e9fc67c1e3e94496eac740574400f5fdc96c3`; the
runner SHA-256 is
`53c4440882c714604fb745bece1ee962a990c9cecd8ebaa4dc122cf9b23801f9`; the
preflight SHA-256 is
`e50ebc8de95043417e8e234d1938e009bcffb901966706ac22862c0a3cd4b7ef`; and the
independent package-validator SHA-256 is
`7175adf4096fd6aac15bcd2f94b356710888e6840eeaea9f0fe64e89b94dc47d`.

The exact immutable source roots are recorded in the launch config and
independently hard-coded by the validator. The resulting full-history output
namespace would be
`gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/v6-full-history-forecast-v1/`.

The accepted canonical V6 config and April canary config are not modified.
