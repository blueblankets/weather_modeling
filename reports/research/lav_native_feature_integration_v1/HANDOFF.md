# Handoff — LAV native-feature integration v1

Date: **2026-09-09**  
Branch: `codex/lav-feature-integration-v1`  
Decision: **`ADVANCE_FRESH_CONFIRMATION_ONLY`**

## Completed

- Certified LAV source collection remains complete at 2,304 / 2,304 accepted
  objects. It was not restarted.
- The frozen availability surface contains 334,731 rows across 30-, 45-, and
  60-minute assumed lags.
- Corrected V5 plus the four frozen LAV fields was scored on 44,367 held-out
  decisions / 840 station-dates at each lag.
- The final independent audit reconstructs every score, grouped bootstrap,
  C0 invariant, raw/non-LAV feature vector, candidate location, fold partition,
  selection clock, fixed-LST horizon, and representative raw-source value.
- Required report, handoff, workflow, queue/status, decision register, evidence
  index, and other-family inventory are complete.

## Exact result

Primary +30-minute assumption:

- C0 equal-station/equal-date CRPS: `0.9858505094543878°F`;
- C1 CRPS: `0.9556050029288153°F`;
- difference: `-0.030245506525572348°F` (`-3.067960733956664%`);
- 95% station-stratified date-bootstrap interval:
  `[-0.03921764886223903, -0.021255851373914673]`;
- center MAE: `1.3623844418673365°F` to `1.33161834460898°F`;
- eight of eight station point estimates improve;
- complete held-out coverage: 43,198 / 44,367 (`97.36515878919016%`).

The +45 and +60 minute differences are `-0.030088738753388574°F` and
`-0.029363175779725175°F`. They select a different one-hour-older LAV run on
26.32% and 50.86% of held-out decisions versus the primary rule.

## Interpretation boundary

This is an assumption-conditioned retrospective weather screen on exposed V5
outcomes. It is not fresh confirmation, historical receipt certification,
archive/live parity, market-lead evidence, executable PnL, or production
approval. No Kalshi price or payout was used.

The separate source-parity work currently leaves LAV scientific parity
incomplete, historical timing uncertified, and market timing unmeasured. Do not
call +30 minutes proven or conservative. Keep nominal initialization, complete
feature readiness, archive timestamp, collector retrieval, third-party
ingestion, and market reaction as separate clocks.

## Validation record

```text
python -m pytest tests/test_prepare_lav_native_feature_integration_v1.py tests/test_train_lav_native_feature_integration_v1.py -q
13 passed

python scripts/research/audit_lav_native_feature_integration_v1.py
PASS: ADVANCE_FRESH_CONFIRMATION_ONLY; 133101 rows

python scripts/research/train_lav_native_feature_integration_v1.py
ADVANCE_FRESH_CONFIRMATION_ONLY: 133101 rows

python scripts/research/final_audit_lav_native_feature_integration_v1.py
PASS: ADVANCE_FRESH_CONFIRMATION_ONLY; 44367 primary rows
```

The deterministic scorer preserved these hashes before and after rerun:

- `predictions.csv.gz`:
  `d73e8c7b0b9a6d1706be86ff97e7daf7c6468f2284a807238ea6b50d8acab053`;
- `folds.json`:
  `481c90fac908dec40313777d9b0b47c207bb1c968b268179637ef9aed9e9ddb3`;
- `metrics.json`:
  `7e6c1dfb435bc54c832f2759ffd73d3fd00fab5d94864372a74c452bb985ea15`;
- `manifest.json`:
  `b600c7cfa73dd52456ad126184cbac88c707799da312bf1c554d87b334583b26`.

The original audit preserved SHA-256
`0ae77bd667d80686758e7dfae5139289f8ca2192d02493331376edce9e50c0cc`.
The final independent audit artifact is
`1ba819b5b36250ecc92925f7ff546bd12a6d6112c2d78604a8a017b4b8922ec1`;
its auditor is
`5dfc6508b530ffa17937b1d486969fe29ae9450c4a3b090c1c0eb1fbfe11405a`.

## Next dependency

1. Finish the predeclared prospective LAV first-seen/live-archive parity trace
   and express unresolved historical timing as an interval.
2. Freeze an untouched LAV confirmation set only after that source-timing
   contract is usable.
3. Reuse the unchanged four-field family; do not select stations, months, or
   decision times from this exposed result.
4. Preserve the March source-gap regime as an explicit missingness stress test.
5. Keep market-value work sealed until weather predictions are frozen and
   synchronized executable market data exist.

The branch is intended to merge as evidence and reusable research code. It does
not authorize merging a model into production or merging this branch to `main`
without lead review.
