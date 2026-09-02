# KLAX Page-2 Observation Normalization Pilot V1

Status: **PASS FOR BOUNDED PANEL CONSTRUCTION**

## Scope

- Station: KLAX
- Source: NCEI DSI-6406 ASOS Surface 1-Minute Page 2
- Source months: 2025-09 through 2026-06
- Output: 267,498 canonical temperature observations
- Output gzip: 2,380,733 bytes
- Output SHA-256: `2661f5197505606ad6fa072648999f4193a429064002c993d5e7b5999611c081`

The output is an ignored derived data file at
`data/processed/intraday_probability_panel_v2_pilot/observation_records_KLAX_2025-09_2026-06.csv.gz`.
Its tracked manifest is `OBSERVATION_NORMALIZATION_PILOT_V1.json` in this
directory.

## Source contract

The parser follows NOAA/NCEI's official DSI-6406 Page-2 documentation:

- Documentation:
  <https://www.ncei.noaa.gov/data/automated-surface-observing-system-one-minute-pg2/doc/asos-1min-pg2_documentation.pdf>
- Retrieved documentation SHA-256:
  `e534851592b80bb157ad5c2350cbe8f5ac2f8778e01b69d93a66dba9f2764d46`
- Temperature element: average one-minute dry-bulb temperature in degrees F
- Record date basis: local standard time
- UTC time: reconstructed only after the record's UTC clock agrees with the
  locked eight-hour KLAX standard-time offset

Every source month is selected through the accepted terminal ledger. Source
gzip size and SHA-256 are reverified before parsing.

## Real archive conditions handled

| Condition | Count | Policy |
|---|---:|---|
| Missing temperature | 426 | Preserve as missing; emit no value |
| Identical duplicate timestamp/value | 443 | Emit one canonical value and count the duplicate |
| Conflicting values at one timestamp | 4 timestamps | Exclude every disputed value at that timestamp |
| Implausible numeric temperature | 4 | Exclude and count as `temperature_out_of_range` |
| Bracketed numeric source value | Preserved per row | Retain numeric value with `bracketed_source_value`; infer no undocumented meaning |

The eight explicit rejected conditions are 0.002981% of 268,379 source
records, below the locked 0.1% pilot quality ceiling. No rejected or missing
value is interpolated.

## Causality

Historical archive retrieval does not prove original live receipt time. The
normalized table therefore marks availability as uncertified and uses the
existing conservative assumption:

`assumed_available_at_utc = observation_time_utc + 15 minutes`

This assumption must remain visible in downstream panel rows and cannot be
upgraded to receipt-certified availability.

## Verification

- Eight focused parser/normalizer tests pass.
- Adversarial cases cover station substitution, UTC-clock mismatch, changed
  source bytes, bracketed values, implausible values, exact duplicates, and
  conflicting duplicate temperatures.
- Ruff and `git diff --check` pass.
- Two clean real-data rebuilds produced identical gzip SHA-256.

## Limits and next step

This certifies the bounded observation-normalization mechanics only. It does
not create the daily outcome labels or the final decision-time feature panel.
Next, bind the existing KLAX daily outcomes for the same ten-month overlap and
build the first V2 causal panel pilot against the immutable V6 forecasts.
