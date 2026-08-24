# Intraday Probability End-to-End Integration V1

Verdict: **GO_FOR_BOUNDED_END_TO_END_MECHANICS_ONLY**.

This Component 5 result connects the accepted five-day KLAX source adapter,
causal panel, walk-forward probability model, and Kalshi contract/quote
evaluator through their production CLIs. It certifies reproducible handoffs and
lineage for the bounded sample. It does not certify model accuracy, positive
EV, PnL, profitability, or a deployable strategy.

## Result

| Stage | Independent result | Output count |
|---|---|---:|
| Component 1 source adapter | PASS | 24,500 forecasts; 6,233 observations; 5 labels |
| Component 2 causal panel | PASS | 855 threshold rows across 285 decisions |
| Component 3 software and lineage | PASS | 114 held-out probability rows |
| Component 3 statistical gate | **NO-GO_FOR_STATISTICAL_EVALUATION** | Five event dates; two held-out dates |
| Component 4 market plumbing | PASS | 684 candidates; 670 quotes; 14 exclusions |
| Component 5 independent integration | PASS, 0 errors | All eight production commands exited zero |

Every candidate row is `NO_TRADE_MODEL_NO_GO`. No order was placed and no PnL
or profitability calculation is present.

## Exact handoffs

1. Component 1 was rebuilt from the retained raw cache into the Component 5
   run directory and independently validated by V5. Its three normalized data
   tables are byte-identical to the path-locked Component 2 inputs. The source
   manifests are semantically identical after excluding only
   `created_at_utc`.
2. Component 2 was rebuilt and independently validated. Its panel and coverage
   ledger are byte-identical to the accepted bytes. Its manifest is
   semantically identical after excluding only the generation timestamp and
   the two output-path strings.
3. Component 3 trained on the staged panel. The predictions and NO-GO verdict
   are byte-identical to the accepted outputs, and the staged model manifest
   binds both exact hashes. The accepted validator lock is copied into the
   staged model directory before independent validation.
4. Component 4 consumes the staged predictions, model manifest, and verdict.
   Its candidate and 39-unit transfer manifests are byte-identical to the
   accepted market-plumbing outputs. Its independent acceptance lock binds the
   exact staged model and market artifacts.

## Integration defects found and fixed

- A V5 validation replay had changed only JSON line endings and invalidated
  Component 2's raw-byte evidence hash. The accepted CRLF bytes were restored;
  Component 5 writes replay validation to its own directory and never
  overwrites canonical evidence.
- Source and panel manifests contain legitimate run timestamps, and the panel
  manifest contains output-directory strings. Component 5 requires exact data
  bytes and semantic manifest equality after excluding only those explicitly
  enumerated volatile fields.
- Component 3's validator lock is an acceptance input, not trainer output.
  Component 5 now stages and verifies the exact pinned lock before invoking the
  independent model validator.

## Verification

- Two clean end-to-end runs independently passed.
- Eleven deterministic outputs were byte-identical across both runs.
- Independent Component 5 validation: PASS, 0 errors.
- Focused tests: 6 passed.
- Ruff: all Component 5 files clean.
- Refreshed-hash attacks rejected: model-verdict promotion, Component 1 data
  mutation, candidate trading-action mutation, and duplicate-one/omit-one
  transfer mutation.
- The runner refuses to overwrite a nonempty run directory.

## Authoritative artifacts

| Artifact | SHA-256 |
|---|---|
| `configs/intraday_probability_end_to_end_v1.json` | `59b6fb779501ab40c12a20f4fa35e10edc159b265b72f331626bca509046d93b` |
| `run_intraday_probability_end_to_end_v1.py` | `b6d9c9d2df6d9d54dd2f95b3d8740c130080dbeeb701121ea732178a8e721e8a` |
| `validate_intraday_probability_end_to_end_v1.py` | `046555001ce16e195f11c73dbc2ad0fdf0dee580832743ba8e1c0e8763267279` |
| `test_intraday_probability_end_to_end_v1.py` | `c8fa03a630c4e7b4db4291fa6a0abcd5ad7140cbb0338bede1e2239eec775e2f` |
| `validator_lock_v1.json` | `e310b8e5e313024c2d07ad0557eaa0368e19976262d2c6da2879777a84bd4186` |
| `integration_manifest_v1.json` | `3046cec532eb5d7434c3283a4c3673cbdab1c1eff07bced634b25adf60eaff69` |
| `validation_result_v1.json` | `256b9394496154738fc8ba8885e7836690aa55e06ede1ada3fbd641e1bdeab0e` |

The preserved run is under
`data/processed/intraday_probability_end_to_end_v1/bounded_klax_final_v1/`.
It contains 28 files totaling approximately 1.62 MB.

## Next boundary

The bounded vertical slice is complete. The next scientific task is not to
extract a trading conclusion from these five dates. It is to materialize an
adequate multi-year, multi-city causal panel, retrain Component 3 with genuinely
disjoint historical dates, and only then pass statistically acceptable frozen
predictions through Components 4 and 5.
