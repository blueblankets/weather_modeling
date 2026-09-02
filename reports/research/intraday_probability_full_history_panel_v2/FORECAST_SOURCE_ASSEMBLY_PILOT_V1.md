# KLAX Forecast Source Assembly Pilot V1

Status: **PASS FOR BOUNDED PANEL CONSTRUCTION**

## Result

- Station: KLAX
- V6 cycle-month partitions: 2025-09 through 2026-06
- Supported pilot event dates: 2025-09-01 through 2026-06-29
- Selected checkpoint shards: 76
- Canonical forecast rows: 1,490,672
- Deterministic output bytes: 17,087,292
- Output SHA-256: `11ced6d0486aee52b8d2ac29376d513572ec6161833ab0c9d79a05f331262558`

Rows by model:

| Model | Rows |
|---|---:|
| GEFS | 636,616 |
| GFS | 20,536 |
| HRRR temperature | 166,704 |
| HRRR supplemental | 666,816 |

The ignored derived output is
`data/processed/intraday_probability_panel_v2_pilot/forecast_records_KLAX_2025-09_2026-06.csv.gz`.

## Identity contract

The assembler reads the exact local V6 checkpoint with SHA-256
`f705931e22c4b44d8424d455821467722b5b89a373dd9c5fa2285822fb7321d9`.
It verifies the bound bundle and authorization identities, then verifies every
selected shard's size and SHA-256 from that checkpoint before reading a row.

All station shards under each selected cycle-month partition are included,
including next-month valid-time spillover shards. This prevents early-month
decisions from losing forecasts issued at the end of the preceding cycle
partition. Model and station fields are independently checked on every row.

## Boundary correction

The final checkpoint partition is called `2026-06`, but its declared final
local modeled date is 2026-06-29. The pilot therefore ends on June 29. It does
not infer June 30 coverage from the month-shaped directory name.

The normalized observation and ACIS outcome layers contain June 30, but that
extra day is excluded from the causal panel until a forecast source explicitly
supports it.

## Verification

- Three focused tests pass.
- Tests cover checkpoint identity, changed shard bytes, station substitution,
  row assembly, and deterministic gzip output.
- Two complete real-data assemblies produced identical output SHA-256.
- Ruff and `git diff --check` pass.

## Next step

The three bounded source layers now exist: forecasts, observations, and daily
outcomes. Build the V2 decision-time feature panel over their exact common
date surface and validate causal source selection independently.
