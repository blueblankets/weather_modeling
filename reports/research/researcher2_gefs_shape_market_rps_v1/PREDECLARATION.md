# Predeclaration: GEFS member-shape candidate bracket-RPS screen

**Status: frozen before the new RPS score.** This is a fixed-candidate, retrospective development screen on an exposed panel. It is not confirmation.

## Identity and candidate

- Experiment ID: researcher2_gefs_shape_market_rps_v1
- Researcher: Researcher 2
- Branch: codex/researcher2-gefs-shape-market-rps-v1
- Candidate: task #2, gefs_member_shape_timing_v1, commit 74b9ae4a13a85f371dfc1fcd77f7f9ab3971cf79
- Candidate file: reports/research/gefs_member_shape_timing_v1/scored/predictions.csv.gz
- Candidate SHA-256: dde9877d6c32a6df0c5feca6bc31a75b1f91aaf1aff5770b3695f92b2e416ea5 (3,090,811 bytes; 42,657 rows)
- Candidate prediction columns used: station, event_local_date, decision_time_utc, candidate_location_f, candidate_scale_f only. Candidate labels, stored CRPS, errors, and feature diagnostics are excluded.

## Frozen benchmark and population

- Benchmark: corrected weather_vs_kalshi_root_cause_audit_v1 decomposition rows, commit 79768185f2a97ed9381e2f9e6b3c033eff791c9a.
- File SHA-256: 0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77 (16,518,194 bytes; 31,412 unique decisions).
- Stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.
- Population: all 31,412 benchmark decisions and 840 station-dates. Exact candidate overlap is 29,979 keys. Use benchmark C1 fallback on the 1,433 missing candidate keys, all at KLAX; never drop or interpolate rows.
- Identity-only key census: KEY_PREFLIGHT.json. No probabilities or benchmark outcomes were used for that census.

## Candidate distribution and contract mapping

Use the frozen task #2 candidate logistic survival head with location candidate_location_f and positive scale candidate_scale_f:

S(k) = 1 / (1 + exp(-(location-k)/scale)).

For each exact candidate match, map the survival head to the benchmark's six contract classes using the D011 boundary semantics: less-than cap gets 1-S(cap); inclusive between floor/cap gets S(floor)-S(cap+1); greater-than floor gets S(floor+1). The benchmark's c1_fixed_probabilities and market_probabilities vectors are used unchanged. On missing candidate keys, the policy vector is exactly C1.

## Metrics and uncertainty

Primary descriptive outcomes are equal-station/equal-station-date mean six-class RPS for the all-key policy, C1, and normalized midpoint, plus paired policy-minus-C1 and policy-minus-midpoint differences. Reconstruct both stored baselines row-by-row and require aggregate reproduction at 0.08820384644044978 and 0.05653957119684724 within 2e-12.

Use 20,000 paired station-stratified station-date bootstrap draws with seed 20261104. Report nominal intervals for the two paired differences; do not use them as confirmatory p-values because the model and outcomes are exposed and multiple candidates have been inspected. Secondary diagnostics are exact-match-only results, station means/nominal intervals, frozen local-time bands, and open-tail versus interior winners.

## Decision boundary and failure conditions

The fixed candidate is descriptively more promising only if its all-key bracket RPS is lower than C1 and lower than normalized midpoint, with no material station or tail warning. Failure to beat midpoint means this screen supplies no market-relative improvement on the tested panel. Even a lower midpoint RPS is a development lead only and cannot establish exact-settlement skill, causal quote availability, executable value, or profit.

Stop before score if any candidate or benchmark identity, row/key count, station set, fallback count, finite-scale rule, probability normalization, contract partition, baseline reproduction, or committed scorer hash differs. Do not tune, refit, reweight, or alter the candidate after seeing this score.

## Exposure and process deviation

The candidate weather model used the same exposed labels in task #2, and task #67 already used this benchmark outcome panel. The #2 output is therefore not fresh confirmation. During schema discovery before this screen, the first candidate output row was printed with its label column; that value was not used to design or select this method. This additional exposure is recorded explicitly. All results remain descriptive.