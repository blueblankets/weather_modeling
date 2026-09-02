# KLAX LCD Temperature Fallback Pilot V1

Status: **PASS for the bounded 2025-09 through 2026-06 KLAX pilot**

This step adds exact-station NCEI Local Climatological Data (LCD) hourly
temperature reports only where the accepted Page-2 and five-minute ASOS table
has no record at the same timestamp. It does not interpolate, average across
sources, or substitute another station.

## Result

- Existing observation rows: 267,943
- Ledger-bound LCD rows added: 3,329
- Final observation rows: 271,272
- Pilot decisions: 17,214
- Missing fresh observation decisions before LCD: 5,110
- Missing fresh observation decisions after LCD: 34
- Decisions recovered: 5,076
- Deterministic output bytes: 2,485,362
- Output SHA-256:
  `a3f4a636465af8cf808f9d2604a19d3629595c2502d339a317247810cf73b0b6`

The output was built twice from the same inputs and reproduced the same SHA-256.

## Identity and selection contract

The accepted LCD station is `USW00023174` (KLAX). The 2025 and 2026 source
objects are selected through the immutable auxiliary terminal ledger with
SHA-256
`c522d1320a8d53863ad7ae3190d29c48b104b86b8cf7f9799a5231b34988f9d6`.
The normalizer verifies the stored gzip size/hash and decompressed payload
size/hash for both years before parsing any row.

Accepted report types are `FM-15` and `FM-16`. `DATE` is interpreted as local
standard time and shifted eight hours to UTC. `HourlyDryBulbTemperature` is
converted from degrees Celsius to degrees Fahrenheit. At a duplicate timestamp,
the existing Page-2/five-minute observation always wins.

Source priority is therefore:

1. Page-2 ASOS temperature
2. Five-minute ASOS temperature from the explicit `T` group
3. Exact-station LCD hourly dry-bulb temperature

## Causal limitation

The historical LCD objects do not contain receipt timestamps. The fallback
uses a conservative assumed availability delay of 60 minutes and marks every
LCD row `causal_availability_certified=false`. This is suitable for a research
pilot with the assumption carried explicitly, but it is not equivalent to a
receipt-timestamped live feed. The remaining 34 missing decision states stay
missing and must be excluded by complete decision group or represented by an
explicit missingness policy during training.

## Verification

- Three focused tests pass: deterministic normalization and precedence,
  changed-byte rejection, and station-substitution rejection.
- Ruff and Python compilation pass.
- The real output reproduced byte-for-byte across two builds.
- The manifest is
  `OBSERVATION_LCD_FALLBACK_PILOT_V1.json` in this directory.

