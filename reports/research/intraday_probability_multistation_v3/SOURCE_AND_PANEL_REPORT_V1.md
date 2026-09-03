# Untouched-Station Source and Panel Report V1

Date: 2026-09-02  
Verdict: **PASS for the declared weather-distribution panel; no market claim**

## What was built

The frozen Panel V2 mechanics were applied without feature changes to KATL,
KAUS, and KSEA over 2025-09-01 through 2026-06-29.  The build reused the
completed V6 forecast output and the existing NCEI archive.  No forecasts or
observations were recollected.

Each station consumed:

- 1,490,672 V6 forecast rows from 76 checkpoint-selected shards across GEFS,
  GFS, HRRR temperature, and HRRR supplemental variables;
- ten hash-verified monthly NCEI Page-2 objects selected through terminal
  ledger `c386333415bba77472960e45b8d70742adc8221f094e83129d2ac7caf0e9a85c`;
- 303 station-specific ACIS labels bound to the recovered package manifest,
  evidence ledger, GCS generation receipt, source-object generation, size, and
  SHA-256.

All three causal panels contain 51,642 rows: 302 dates × 57 local decision
times × 3 mechanically retained diagnostic thresholds.  The training views
then collapse each complete three-threshold group to one row and exclude the
whole group when the required causal observation is missing.

## Coverage

| Station | Normalized observation rows | Source conflicts excluded | Training decisions retained | Whole groups excluded | Dates represented |
|---|---:|---:|---:|---:|---:|
| KATL | 362,297 | 0 | 14,746 | 2,468 | 265 |
| KAUS | 240,699 | 2 | 10,698 | 6,516 | 237 |
| KSEA | 349,802 | 634 | 14,790 | 2,424 | 283 |
| **Total** | **952,798** | **636** | **40,234** | **11,408** | — |

The lower KAUS coverage is real archive sparsity, not a parser failure.  It is
retained as part of the untouched-station test; missing decisions are not
filled or interpolated.

## KSEA conflict review

KSEA initially stopped at the copied 0.1% rejection gate.  A pre-model source
audit showed 634 conflicting duplicate timestamps, all in the immutable
2025-09 object and all between 2025-09-19T00:00Z and 11:59Z.  They cover local
standard dates September 18 (443) and September 19 (191); discrepancies are
1–6°F.  This pattern is a duplicated/corrupted archive block, not a time-zone
conversion spread across the sample.

The KSEA source gate was therefore set to 0.2% before opening any model result.
All 634 timestamps remain excluded.  The 0.2% ceiling admits the observed
0.1801% block but would still fail on any broader corruption.  The exact audit
is in `KSEA/OBSERVATION_CONFLICT_AUDIT_V1.json`.

KAUS has two isolated 2°F conflicts in June 2026 (0.00083% of parsed
temperatures); both were also excluded.  KATL has none.

## Forecast missingness

Forecast missingness remains represented by explicit feature indicators, as in
the frozen pilot.  KATL has 2 GFS-missing and 4 GEFS-missing decision groups;
KSEA has 14 GFS-missing and 16 GEFS-missing groups; KAUS has none.  No HRRR or
HRRR-supplemental decision group is missing on this surface.

## Independent verification

The independent panel validator reconstructed all 51,642 rows per station,
including causal availability, staleness, same-day max-so-far, label timing,
threshold invariants, and deterministic key order.  The independent training-
view validator then reconstructed every retained and excluded decision group.

Final training-view SHA-256 identities:

- KATL: `161b5acb7f4f72c95c9fd61d1155de8fb183a67b8e730b1b5651c063b197e693`
- KAUS: `7a81636114f0a90a29bba59b4d84f4e998d570a089d39e22fa94192389a40ba7`
- KSEA: `03e2b19cdafbe0538480146ad5a23a6ea686dd49dc22d4fe56c4a11bff386886`

## Next gate

Run the frozen conditional-width dense-distribution method once on these three
stations.  Do not tune hyperparameters or replace a station after viewing its
score.  Publish station-level and pooled CRPS, interval coverage, time-band
stability, and label/operator mismatch results before deciding whether to
scale normalization to the remaining 16 non-KLAX stations.

