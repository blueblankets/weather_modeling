# Full-history versus short-history C1 market RPS v2

**Status: frozen before score.** This is one fixed-output comparison on exposed historical data. It is not confirmation.

## Question and relationship to the prior stop

The full_history_c1_baseline_v1 experiment already compared a fixed full-history C1 arm with its paired short-history arm on weather CRPS. Its market bracket-RPS value has not been measured.

Task #90 attempted to anchor that comparison to the corrected benchmark C1 probabilities and stopped before scoring: on the exact matched rows, the saved short-history arm failed the frozen benchmark-C1 probability parity check. This v2 experiment therefore asks only the directly identifiable paired question: do the saved full-history forecasts improve six-bracket RPS over the saved short-history forecasts from the same frozen experiment? The benchmark C1 remains context, not the paired treatment control.

## Frozen inputs and candidate arms

- Experiment ID: researcher2_full_history_c1_market_rps_v2.
- Candidate source: full_history_c1_baseline_v1 result commit a18556cc2bab79acc030aa40151d443157a21577.
- Candidate file: reports/research/full_history_c1_baseline_v1/scored/predictions.csv.gz.
- Candidate SHA-256: 3d067a6cea0da81163cf436423f52835c953de3b406254fd9c824c31fd91d489 (3,187,562 bytes; 42,657 rows).
- Candidate fields used: station, event_local_date, decision_time_utc, short_location_f, short_scale_f, full_location_f, full_scale_f. The embedded ACIS label, CRPS, error, and diagnostics columns are not loaded.
- Benchmark source: weather_vs_kalshi_root_cause_audit_v1, commit 79768185f2a97ed9381e2f9e6b3c033eff791c9a.
- Benchmark file SHA-256: 0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77 (16,518,194 bytes; 31,412 unique decisions).
- Frozen keys: station, event_local_date, decision_time_utc. The pre-score key census found 29,979 exact overlaps and 1,433 benchmark-only keys. On every benchmark-only key, both short and full policies use the identical frozen C1 probability vector; no row is dropped.
- Stations: KATL, KAUS, KBOS, KDEN, KLAX, KMSY, KPHX, KSEA.

## Probability and score rules

For each matched decision, apply each arm's saved location and positive scale to its frozen logistic survival function. Use the benchmark's exact six-contract D011 boundaries: less-than cap gets 1-S(cap); inclusive between floor/cap gets S(floor)-S(cap+1); greater-than floor gets S(floor+1). The six probabilities must be finite, normalized, and nonnegative.

The primary metric is paired full-minus-short six-class RPS over all 31,412 benchmark keys. Average within station-date, equally average station-dates within station, then equally average the eight station means. Use 20,000 paired station-stratified station-date bootstrap draws with seed 20261104.

Report full and short RPS against benchmark C1 and normalized midpoint, plus station means, open-tail versus interior winners, frozen local-time bands, exact support/fallback counts, and baseline reproduction. The output is aggregate only; no row-level scored file is written.

## One-score and decision boundary

The scorer, registry, focused tests, and this predeclaration must be committed before it reads winner_index, market_probabilities, market_rps, or computes RPS. It must verify the exact input commits, byte counts, SHA-256 hashes, row counts, unique keys, exact join counts, positive finite candidate scales, and probability normalization. Any mismatch stops before score. One score is allowed; no tuning, refit, post-hoc subgroup selection, or alternative fallback is allowed.

All historical outcomes and quotes are exposed. A negative full-minus-short RPS with an interval below zero is only a development signal that added training history helps this fixed model's bracket probabilities on this panel. A lower score than the normalized midpoint is informational only. It does not show causal market availability, exact-settlement skill, executable edge, profit, or production readiness. The full-history C1 result uses the existing assumed historical +30-minute LAV delay; this screen does not certify those receipt times. No promotion claim is in scope.
