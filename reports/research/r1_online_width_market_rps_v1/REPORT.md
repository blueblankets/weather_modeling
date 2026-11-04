# Frozen #45 online-width market-RPS screen

Status: **NO_SCORE — exact-coverage gate failed** (2026-11-04).

## Objective

Check whether Researcher 4 task #45's already weather-gated online hierarchical
width output can be compared with the existing authoritative Kalshi midpoint
panel. This was a saved-output screen only: no model fitting, tuning, source
collection, refresh, or backfill was performed.

## Frozen inputs

- Candidate: task #45 result commit
  `84a780584ff1d11c6ac65779a86c3a8f5cef8f5c`; predictions SHA-256
  `70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc`.
- Family-B parent: commit `82ca1ebbe6acee3c9b9782fe2447e1a038d6ee04`;
  predictions SHA-256
  `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- Market panel: commit `79768185f2a97ed9381e2f9e6b3c033eff791c9a`;
  31,412-row artifact SHA-256
  `0f6cf97fc4f069cf2d598253f0abe1a6fab0c1ae8e67950d9a828e8de1331f77`.
- Candidate weather result and independent output audit remain as reported by
  task #45. This screen does not re-evaluate or extend that weather result.

## Preflight finding

The predeclared rule requires candidate forecasts for all 31,412 market keys,
with no fallbacks and no panel shrinkage. The frozen candidate and family-B
keys match exactly at 42,657 rows, but only 29,979 market keys match those
forecasts (95.44% coverage). The other 1,433 keys are all KLAX across 34
station-dates. The exact-coverage gate therefore fails.

Only identifiers needed for key matching were used in this preflight. Market
prices, winner indices, and RPS outcome values were not accessed for scoring.
No candidate, family-B, C1, or midpoint RPS was computed. The screen stopped;
the locked no-fallback protocol was not changed to use a smaller panel or an
imputation policy.

The scorer preflight first exposed a metadata field-name mismatch (`commit`
versus `result_commit`). The JSON key was corrected before the key-coverage
diagnostic; the bound source commit stayed unchanged and no market outcome
values had been examined.

## Interpretation and limits

This is a coverage stop, not evidence that task #45's width adjustment helps
or hurts Kalshi probability scores. The weather candidate had passed its own
exposed CRPS gate, but its market value remains unmeasured here. Historical
availability is assumption-based, settlement-source parity is uncertified,
and the midpoint benchmark does not establish executable fills or profitability.

## Reproduction record

- Experiment: `r1_online_width_market_rps_v1`, board task #77.
- Frozen protocol: `PREDECLARATION.json`.
- Key-only stop artifact: `PREFLIGHT.json`.
- Intended scorer: `scripts/research/score_r1_online_width_market_rps_v1.py`.
- New data collected: no. Market scoring: no. Tests: none run.
- Verdict: rejected before scoring under the frozen exact-coverage rule.
