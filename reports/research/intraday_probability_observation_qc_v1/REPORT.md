# Causal Observation-QC Panel Rebuild

Status: **PASS — eight corrected bounded panels are ready for training-view
construction**

## What changed

The panel builder now applies the frozen
`causal_isolated_spike_confirmation_v1` policy when constructing observation
features. For each decision time, it considers only observations already
available by that decision. A candidate more than 5 F from the median of at
least three observations in the preceding ten minutes is excluded unless a
subsequent observation, also already available by the decision, occurs within
five observation minutes and is within 2 F of the candidate.

This is a derived-feature correction. No raw observation, forecast, or daily
label byte was edited or discarded. The derived configurations bind every
input and the frozen policy by SHA-256.

## Scope and result

- Stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, and KSEA
- Dates: 2025-09-01 through 2026-06-29 (302 dates per station)
- Decision states: 137,712
- Threshold rows: 413,136
- Compressed corrected-panel bytes: 11,985,612
- Independent validation: PASS for all eight stations
- Rebuild index SHA-256:
  `0c34687cd6d50060c47c442934117d1fe617d422a17346bebdea6d44edc1f07b`

The policy creates 2,424 decision contexts with one or more QC exclusions, but
a complete old-versus-corrected comparison finds an actual feature change in
only 736 of 137,712 decision states (0.534%). The
maximum-so-far feature changes in 577 decision states. This confirms that the
guard is narrow rather than a broad data deletion.

The complete impact audit is stored in `IMPACT_AUDIT_V1.json`; its SHA-256 is
`4aa51730a4862fa17d2c828f24bb4bf2db7eb6a3c93afbcc03c842f6eec9f077`.

Of the eight isolated daily-maximum anomalies found by the preceding
observation-versus-label audit, four fall inside the configured decision window
and affect 185 decision states. The other four occur after the final decision
and therefore affect no modeled decision state.

## Claim limits

This result proves deterministic, source-bound construction and independent
validation of the corrected bounded panels. It does not establish that the QC
policy improves a forecast model, that ACIS matches Kalshi settlement, or that
any strategy is profitable. Those questions remain downstream gates.

## Next step

Build and independently validate one-row-per-decision training views from these
exact panel identities. Then rerun the unchanged operator-aware probabilistic
benchmark to measure whether this narrow correction changes the earlier V4
rejection.
