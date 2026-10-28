# Deterministic NBM v4.1 identity-binding repair audit

## Scope and stopping point

This repair uses only retained bytes from the already-collected deterministic
NBM v4.1 experiment. No weather source was recollected, no forecast value or
LCD label was changed, and no formula, date, station, source gate, Ridge
setting, bootstrap setting, or pass/fail gate was changed.

The work stopped after the locked evaluator's policy verification, forecast
load, LCD target load, input-lineage validation, and source-recheck identity
validation. `assemble_rows()`, `walk_forward_ridge()`, both scoring functions,
bootstrap inference, metrics, and gates were **not** run.

## Exact retained attempt

Retained result root:

`data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results`

Prior run status:

- `outcome`: `infrastructure_failure`
- `failed_stage`: `evaluation`
- `process_status`: `1`
- exception: `EvaluationError: source recheck inputs do not exactly match evaluation forecasts`

The traceback in `results/nbm-native-feature-v1.log` reaches
`validate_source_recheck_manifest()` and fails there before `assemble_rows()`.

## Original source-recheck identity

Original retained source-recheck manifest:

`data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/manifests/source-recheck-manifest.json`

SHA-256:

`9f8595c01467aa350137a0971c6c7b841afa258d295f976224df9f1d9ae4d897`

The manifest is complete, has no errors or conflicts, and records 19,394
checked unique source URLs / 9,697 GRIB+IDX source pairs. Its two forecast
inputs are:

| Kind | Original VM-state path | Recorded SHA-256 |
| --- | --- | --- |
| NBM | `/opt/nbm-native-feature-v1/20260730T072608Z-nbm-native-feature-v1-1/state/nbm-native-feature-v1.merged.jsonl` | `a93c85337f525c8b43ca5836006deeac0eb3510a24d35953ef3a9dcbd686a001` |
| comparator | `/opt/nbm-native-feature-v1/20260730T072608Z-nbm-native-feature-v1-1/state/comparators/noaa-native-comparators.terminal.jsonl` | `4f004536ab5e3d9b8b7ecfd6ab5bc181b0391d1aba4cd4c15622826935fb819d` |

## Byte-equivalence proof

The retained materialized result forecasts are:

- `data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/data/nbm-native-feature-v1.merged.jsonl`
- `data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/data/comparators/noaa-native-comparators.terminal.jsonl`

Fresh SHA-256 calculation on those retained files produced, respectively:

- NBM: `a93c85337f525c8b43ca5836006deeac0eb3510a24d35953ef3a9dcbd686a001`
- comparator: `4f004536ab5e3d9b8b7ecfd6ab5bc181b0391d1aba4cd4c15622826935fb819d`

Therefore both materialized result forecast files are byte-for-byte identical
to the forecast identities recorded for the VM-state inputs. This proof is by
full-file SHA-256 equality, not by row counts, parsed values, or approximate
comparison.

## Exact failure mechanism

The original startup runner is
`scripts/research/gcp_nbm_native_feature_v1_startup.sh`, locked at SHA-256
`6ab2da361fd66e0d0ef5147b0d2974def8b0539234a3100fe41ed8e685af85bd`.

Its source recheck receives the canonical state paths directly:

```text
--nbm-jsonl "$MERGED_NBM"
--comparator-jsonl "$COMPARATOR_JSONL"
```

Immediately before evaluation, however, lines 794-805 create
`$WORK_DIR/evaluator-native-only` and line 801 copies the comparator into that
directory. The evaluator then receives:

```text
--nbm-jsonl "$MERGED_NBM"
--native-dir "$EVALUATOR_NATIVE_DIR"
```

`scripts/research/evaluate_nbm_native_feature.py` is locked at SHA-256
`4e31be1d43491ed2843cadeae8252373a0ef2d12ec702e673bccc42fbb44f55b`.
In `validate_source_recheck_manifest()` it compares dictionaries keyed by
`Path(...).resolve()` and valued by SHA-256. The copied comparator therefore
has the correct bytes but a different resolved pathname. The NBM input itself
remains on `$MERGED_NBM`; the path defect is introduced by the comparator
isolation copy.

This is a deterministic path-identity bug. It is not evidence of a forecast,
source-provenance, or label-content mismatch.

## Locked design and implementation identity

- config: `configs/nbm_native_feature_v1.json`
- config SHA-256: `84882a46c356303a68c79de9b78acb0ca736d36c3342e981cf491ae2f90cb9f7`
- design: `reports/research/nbm_native_feature/RESEARCH_DESIGN.md`
- design SHA-256 pinned by config: `01eb6b294205d95098331bcc4cd3c3f9d63f7310cfea77bfeac4fba580973af4`
- evaluator SHA-256 pinned by config and freshly verified:
  `4e31be1d43491ed2843cadeae8252373a0ef2d12ec702e673bccc42fbb44f55b`
- retained bundle object: `nbm-native-feature-v1/bundles/84882a46-6a7822c.zip`
- retained bundle SHA-256:
  `8f337180d28bbdd0465516f8b100474113f1e09f82cc275dfb333dc76b670775`

The original scoring implementation was therefore already commit-backed and
hash-locked before the failed 2026-07-30 evaluation attempt. This repair does
not modify the evaluator or experiment config.

## LCD labels

Retained labels:

`data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/data/ncei-lcd/ncei_lcd_daily_max_targets.jsonl`

Fresh SHA-256:

`1e9ac60b9e13d3b4742a75b7ccb37c56365484da322b12922511e7afb42d1cf4`

The retained LCD manifest is complete with 360/360 station-date targets and
identifies:

- KATL -> `USW00013874`, Atlanta Hartsfield-Jackson Intl
- KDEN -> `USW00003017`, Denver Intl AP
- KLAX -> `USW00023174`, Los Angeles Intl AP

The locked label derivation is exact local-date `REPORT_TYPE=SOD`, column
`DailyMaximumDryBulbTemperature`, converted from C to F; no hourly maximum or
interpolation is used.

## Minimal repair artifact

Helper:

`scripts/research/rebind_nbm_source_recheck_manifest.py`

The helper refuses to emit an output unless:

1. the original manifest is from `recheck_nbm_feature_sources`, complete, and
   has no errors/conflicts;
2. it contains exactly one `nbm` and one `comparator` input with valid SHA-256;
3. the supplied retained NBM file hashes exactly to the recorded NBM digest;
4. the supplied retained comparator file hashes exactly to the recorded
   comparator digest.

Only after all four checks does it replace the two local path fields in a
derived copy and add an explicit byte-equivalence proof. It does not alter the
original manifest or its source-pair evidence.

Prepared derived manifest:

`reports/research/nbm_native_feature_identity_repair_v1/source-recheck-manifest.rebound.json`

SHA-256:

`18295cd30758bc265f2ea0386bf787294abe2242feec64d93bd3d51ba4e0858c`

## Non-scoring validation completed

Using the unchanged locked evaluator, the following functions were executed
and passed against the retained bytes and derived manifest:

1. `verify_policy()`
2. `load_forecasts()`
3. `load_targets()`
4. `validate_input_lineage()`
5. `validate_source_recheck_manifest()`

Observed counts at that stopping point:

- frozen schedule rows: 360
- loaded forecast rows: 25,929
- loaded LCD target rows: 360

No function at or after `assemble_rows()` was called.

## Tests

New regression tests:

`tests/test_rebind_nbm_source_recheck_manifest.py`

Result: `3 passed`.

Existing locked evaluator tests:

`tests/test_evaluate_nbm_native_feature.py`

Result: `15 passed`.

The only pytest message was a local `.pytest_cache` permission warning; all
tests passed.

## Precise next action before the one scoring look

Commit/pin the identity-repair helper and regression test first. Then regenerate
the rebound manifest from the same three retained inputs, record its fresh
SHA-256, rerun the two test files, and invoke the **unchanged** evaluator once
with the retained result files:

```powershell
python scripts/research/evaluate_nbm_native_feature.py `
  --policy configs/nbm_native_feature_v1.json `
  --nbm-jsonl data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/data/nbm-native-feature-v1.merged.jsonl `
  --native-dir data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/data/comparators `
  --lcd-targets data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/nbm-native-feature-v1/attempts/20260730T072608Z-nbm-native-feature-v1-1/results/data/ncei-lcd/ncei_lcd_daily_max_targets.jsonl `
  --source-recheck-manifest reports/research/nbm_native_feature_identity_repair_v1/source-recheck-manifest.rebound.json `
  --output-dir reports/research/nbm_native_feature_identity_repair_v1/scored_evaluator_output
```

Do not run that scoring command if any retained forecast hash, target hash,
config hash, evaluator hash, or regenerated rebound-manifest proof differs from
the values above. Do not recollect or substitute another NBM/comparator/LCD
source to make the run pass.


## Pre-score revalidation on 2026-10-28

The identity repair and focused tests are committed and pushed at `32ac07a` on `codex/nbm-native-feature-identity-repair-v1`, based on the synchronized `main` commit `392209f`. The rebound manifest was regenerated from the retained inputs and matched its prevalidated SHA-256 exactly. The two focused test files pass (18 tests). All five non-scoring evaluator checks passed on 360 schedule rows, 25,929 forecast rows, and 360 LCD targets. No assembly, model fitting, scoring, or market-data read occurred during pre-score validation. The machine-readable record is `PRE_SCORE_VALIDATION.json`.

The only authorized next evaluation is the one frozen NBM v4.1 rolling-Ridge score. The config, evaluator, source records, labels, dates, gates, and search count remain unchanged.


## One-shot evaluation outcome

The single predeclared evaluator run completed and returned `passed: false`. The pooled rolling-Ridge MAE improved by 0.07436°F, but only KDEN improved among three stations and the source-lineage gate failed. The diagnostic fixed blend was worse. See `REPORT.md` and `scored_evaluator_output/summary.json`; the frozen global NBM decision is REJECT.
