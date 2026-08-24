# Intraday Probability Source Adapter V5

Status: **GO_FOR_BOUNDED_GAP_AWARE_MVP_INTEGRATION**

This acceptance covers the real KLAX sample for local event dates 2026-06-15
through 2026-06-19. It certifies source-to-normalized fidelity and causal
metadata classification only. It does not certify forecast publication times,
Kalshi settlement equivalence, model accuracy, or trading profitability.

## Source coverage

| Family | Expected cycles | Available cycles | Explicit source gaps |
|---|---:|---:|---|
| hrrr_v1 | 120 | 118 | 2026-06-17T23:00:00Z, 2026-06-19T23:00:00Z |
| hrrr_supp_v1 | 120 | 118 | 2026-06-17T23:00:00Z, 2026-06-19T23:00:00Z |
| gfs_v1 | 20 | 20 | none |
| gefs_v1 | 20 | 20 | none |

The two missing HRRR cycles are `2026-06-17T23:00:00Z` and
`2026-06-19T23:00:00Z`. Both the temperature checkpoint inventory and the
bounded supplemental collector omit them; the supplemental terminal records
independently record `source_not_listed` with HTTP 404. They are retained as
missing-source states and are never imputed.

## Accepted tables

- Forecast rows: 24,500
- HRRR temperature rows: 2,724
- HRRR supplemental rows: 10,896
- GFS rows: 340
- GEFS rows: 10,540 across 31 members
- ASOS one-minute rows: 6,233
- ACIS proxy labels: 5

The independent standard-library validator reconstructed every expected row
from the retained gzip payloads and required exact key-set equality on model,
station, cycle, forecast hour, valid time, variable, member, and model-specific
grid identity. It also compared values, units, grid coordinates, source hashes,
collector/config lineage, and assumed availability metadata. Result: **PASS**
with 0 errors.

ASOS archive rows remain `causal_availability_certified=false` with no invented
availability timestamp. ACIS remains a non-authoritative Kalshi proxy label.
Forecast publication delays are explicit assumptions, not certification.

## Reproducibility

- Validator SHA-256: `ceecd86341a4a558d9469babd0ab54b5839c0033b6a3954ebbaae2fdd0e86234`
- Acceptance config SHA-256: `f9b5dbfe7e5f3538865e8ddab7f678d43f2257603b240774ebeded6b030c9344`
- Validator test SHA-256: `35c7c1cf33c28cf6caee0c5fe4b582838241f07647c4f8d20c45cb96438792da`
- Builder SHA-256: `b58d740538f3b6f4c9fbb5e49b6cc280eddc51900b65fd372ed09e7cf416b456`
- Consecutive builder runs byte-identical: `true`

- `forecast_records.csv.gz`: `44358013d595789640cc02cd5e5359182f77c139cf40c071478f3aee2b7ad951`
- `observation_records.csv.gz`: `1fd69d17b831afa5edabd84ebb47a2e9f67771f83248dc7e4cdf3aecd34b1b9d`
- `daily_labels.csv.gz`: `87b6140ad9e02e02edd0114255faa5c79e14dabaf48b1762f90f69558674111a`

Focused verification: 28 tests passed and Ruff passed. The live locked validator
accepted 24,500/24,500 reconstructed forecast rows, 6,233/6,233 reconstructed
observations, and 5/5 labels.

## V4 disposition

The raw V4 inputs and normalized tables were not discarded. The locked V4
acceptance was rejected because it did not validate supplemental rows against
raw data, did not enforce exact row/lead equality, and could not model verified
source gaps. `REJECTED_V4_ACCEPTANCE.json` records the exact distinction.

## Verdict

**GO_FOR_BOUNDED_GAP_AWARE_MVP_INTEGRATION.** Downstream code must preserve the
two HRRR source gaps and must not treat assumed forecast publication delays,
historical ASOS archive access, or ACIS proxy labels as timestamp-certified.
