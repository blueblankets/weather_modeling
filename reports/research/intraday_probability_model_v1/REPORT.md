# Intraday Probability Model V1 — Walk-Forward KLAX (Component 3)

Verdict: **NO-GO_FOR_STATISTICAL_EVALUATION** (pipeline proven end-to-end on
the strictly causal valid folds; **no** statistical or profitability claim)

This is component 3 of the intraday probability pipeline: a **weather-only**
walk-forward probability model over the daily maximum temperature at KLAX,
built **only** from the accepted causal panel
(`intraday_probability_panel_v1`, component 2, panel generation-4 lock) and its
manifest. It predicts a proper per-decision-time distribution over the daily
max, encoded as monotone survival probabilities `S(t) = P(Tmax >= t)` at the 71
integer thresholds `40..110 °F` and the equivalent one-degree temperature-bracket
probabilities that sum exactly to one.

Model files are all new (this repair). The source adapter, causal panel, Kalshi
evaluator and gradient files were **not** edited. No PnL, EV, fee, quote, or
strategy calculation appears anywhere in the pipeline. The model family is
**unchanged**: a simple deterministic monotone shared-location logistic — no
CatBoost / HistGradientBoosting / XGBoost or other flexible learner is used,
because the accepted panel has only five independent event dates.

---

## 1. Honest scope (fail-closed)

The accepted (generation-4) panel covers **5 event dates** (2026-06-15..19) with
**285 decision times** × 3 materialized thresholds = 855 rows. Each of the five
dates holds **57 decision times**; these 57 states per date are **repeated
measures sharing one daily-max outcome** and are therefore NOT independent
samples. Effective independent sample size is the **5 event dates**.

Observed daily-max proxy (`label_max_temp_f`) per date: 71, 70, 71, 70, 71. So
at every threshold except 71 the label is constant across the whole sample;
only `t71` shows variance (three dates ≥71, two <71).

**Scope gate (fail-closed).** The config sets
`scope_guardrails.current_scope_forces_no_go = true` and
`requires_historical_panel_acceptance = true`. This V1 config is a five-day
**mechanics smoke only**: a genuine statistical evaluation would require a much
larger historical panel with label variance exposed across disjoint
train/cal/test splits, which is out of scope for Component 3. The pipeline and
the independent validator therefore **force the verdict to
`NO-GO_FOR_STATISTICAL_EVALUATION` for ANY run of this config, regardless of the
number of dates present** — a future date appended to this smoke can never
silently flip the verdict to GO. The trainer and validator both check the same
`current_scope_forces_no_go`/`requires_historical_panel_acceptance` flags and
refuse any GO verdict. (A later historical-model config with
`current_scope_forces_no_go: false` will define the real statistical gates.)

**Label publication constraint** (uncertified, acknowledged in the panel
config): each date's label is assumed available two days after the event
(06-15→06-17T07Z, 06-16→06-18T07Z, 06-17→06-19T07Z, 06-18→06-20T07Z,
06-19→06-21T07Z). Every train/cal label used in a fold must be published at or
before the test fold's earliest decision time. This constraint is the reason a
fold holding out **2026-06-17** is **invalid** (06-16's label 06-18T07Z is not
available before 06-17's earliest decision) and is **not** manufactured. Only
**2 valid folds** exist (test 06-18 and 06-19). **Split rules are never
weakened** to manufacture a third fold.

---

## 2. Panel gate (fail closed, generation-4 bound)

`scripts/research/train_intraday_probability_model_v1.py` refuses (exit 1,
`PANEL GATE REFUSED`) unless ALL of the following hold, each bound by exact
SHA-256 to the config's `panel_contract`:

| Bound artifact | Config hash | Expected status/rule |
|---|---|---|
| Panel CSV `panel_KLAX_2026-06-15_2026-06-19.csv` | `4fc354b4…7b74de` | must equal file bytes |
| Panel manifest | `eece5b43…efe42f` | `status == SUCCESS`, 855 rows, 285 decisions, dates exactly `[06-15..06-19]` |
| Panel validation result | `dc9b9116…78c21ef` | `status == PASS`, `error_count == 0`, `row_count == 855` |
| Panel validator lock (generation 4) | `ad5e83b5…6e4ba1` | `repair_generation == 4`, validator_program/config hashes present |

The `model_manifest.json` binds the **actual panel CSV passed to the run** (the
trainer threads the CLI `--panel` path through `run_pipeline`; it never silently
binds `DEFAULT_PANEL`). The same fail-closed gate is re-derived independently
inside the validator (`validate_intraday_probability_model_v1.py`). Mismatch of
any bound hash, a missing/non-PASS validation or manifest status, wrong
row/decision/date counts, duplicate `(station, event_local_date,
decision_time_utc, threshold_f)` keys, or any mutation of the bound evidence
refuses the run (adversarial tests prove each).

---

## 3. Walk-forward splits (strictly causal, disjoint, valid-only)

Folds are grouped by **event local date**; within each fold train, calibration,
and test are **disjoint**, with train **earlier** than calibration **earlier**
than test (strictly causal), and the training window **expands** across folds.
Only **valid** folds are retained (label availability enforced).

| fold | train | calibration | test | train dec. | cal dec. | test dec. |
|---|---|---:|---:|---:|---:|---:|
| 1 | 2026-06-15 | 2026-06-16 | 2026-06-18 | 57 | 57 | 57 |
| 2 | 2026-06-15,16 | 2026-06-17 | 2026-06-19 | 114 | 57 | 57 |
| **total** | | | | | | **114** |

**Unique held-out dates:** `[2026-06-18, 2026-06-19]` (2 dates). The true
out-of-sample sample size is therefore **2 dates**, not 114 decisions.

The independent validator re-derives these splits from the config and confirms
disjointness, strict causality, expanding training, holdout-once, and that every
train/cal label is published before the test fold's earliest decision time. A
fold overlapping or non-chronological is refused.

---

## 4. Preprocessing, model, and calibration (no leakage)

* **Preprocessing** is fitted **inside each training fold only**: the
  standardization mean/std and median-imputation constants are computed from
  that fold's training rows and applied with the stored transform to the
  calibration and test rows. No calibration/test statistic enters the fit. The
  fold manifest stores the fitted per-feature mean/std/median **and** the fitted
  model `beta`/`bias`, so the validator can recompute the transform and the raw
  model probabilities independently.
* **Features** (weather + observation only, from the config allowlist):
  `consensus_remaining_max_f`, `gefs_mean_max_f`, `max_temp_so_far_f`,
  `current_temp_f`, `near_max_count_1f`, `solar_elevation_deg`,
  `is_missing_asos`, `is_missing_gefs`. Forbidden suffixes / exact columns
  (cycle ids, obs-error, gradient stats) and the label are rejected by a
  leakage gate. **No outcome metadata appears in X.**
* **Repeated-threshold-row collapse**: the panel materializes 3 threshold rows
  per (decision); these are collapsed to a single feature vector per
  `(station, date, decision)`. The collapse **requires** the repeated rows to
  carry identical feature values (adversarial test proves a mismatch is
  rejected). The threshold label `y_ge_threshold` is derived **only** from
  `label_max_temp_f` within eligible historical train/cal groups.
* **Model** — a simple, regularized **monotone threshold-logistic with a
  single shared latent location** `m_i = X_i·β + b`, survival
  `S(t) = 1 − σ((t − m_i)/s)` with fixed scale `s = 1 °F`, fitted by
  full-batch GD on the L2-regularized negative log-likelihood over all labels.
  This guarantees **within-row monotonicity in threshold** and, by telescoping,
  **bracket probabilities that sum exactly to one**. Deterministic (no
  minibatch shuffling; seed tracked in config). No flexible learner.
* **Calibration** — an isotonic (PAV) calibrator is fitted **on the
  calibration fold only** and applied **to the test fold only**. The fold
  manifest stores the **full fitted calibration state** (per-threshold PAV
  centers/values, the identity-fallback flag per threshold, and the number of
  calibration samples) so the validator can re-fit it independently. Because
  the accepted sample's labels are nearly degenerate, the calibrator reports an
  explicit **identity fallback** for every threshold in this sample — it does
  not invent a spurious recalibration.

On the accepted sample the model honestly collapses toward the climatological
optimum: it concentrates bracket mass in the `[70,75)°F` region consistent with
the degenerate true labels. This is the correct, truthful smoke output — there
is no signal in five days of near-constant labels to justify a *conditional*
dependence.

---

## 5. Output distribution invariant and independent recomputation

Every one of the 114 held-out decision rows carries a valid distribution:

* survival probabilities lie in `[0,1]` and are monotone non-increasing in
  threshold (0 violations);
* the 72 bracket probabilities `{<40, [40,41), …, [109,110), ≥110}` sum to
  **1.0**, each non-negative;
* `bracket_probs_sum` equals **both** 1.0 **and** the recomputed sum of the
  bracket probability columns on every row (validator reports
  `n_bracket_sum_violation = 0`);
* metrics are computed **by held-out event date** (see §7).

**Independent recomputation (not hash-bound).** The validator — which does
**not import** the trainer — recomputes, from the accepted panel and the bound
stored model state:

* the **exact expected prediction key set** `(fold_id, station,
  event_local_date, decision_time_utc)` derived from the panel and the
  configured folds, and requires the predictions CSV keys to equal it exactly
  (no duplicates, no omissions, no reassigned decisions, exact row count, exact
  fold/date assignment);
* every `y_ge_*` label from the accepted panel's `label_max_temp_f`;
* the **train-only climatology** baseline per fold/threshold and the
  **deterministic consensus** baseline from each test decision's
  `consensus_remaining_max_f`;
* the **preprocessing statistics** (median/mean/std) from the train-date rows
  only, compared to the stored state;
* the **raw model survival** from the panel's feature values plus the stored
  `beta`/`bias`, then a **re-fit of calibration** from the calibration dates
  only using a *local* PAV implementation, compared to the stored calibration
  state (centers/values/fallback/n_cal_samples);
* and finally the **test survival and bracket probabilities**, compared to every
  `s_proba_ge_*` and `prob_bracket_*` value in the CSV.

Result: `n_proba_reconstruct_mismatch = 0`, `n_y_ge_mismatch = 0`,
`n_baseline_clim_mismatch = 0`, `n_baseline_cons_mismatch = 0`,
`n_bracket_reconstruct_mismatch = 0`, `n_bracket_sum_violation = 0`,
`prediction_keys_exact = true`.

**Model-manifest SHA-256 bindings.** The model manifest carries exact SHA-256 of
its four sibling artifacts — the predictions CSV, the fold manifests JSON, the
metrics JSON, and the verdict JSON — because the trainer writes all four
*before* the manifest (ordering permits). The validator verifies each binding
against the live file bytes; a tampered artifact with a stale binding is
rejected on the hash mismatch (adversarial test).

---

## 6. Exact commands (run from `E:\Projects\kalshi_weather_agent_loops`)

Adversarial + determinism tests (27 passed):

```
.\.venv\Scripts\python.exe -m pytest tests/test_intraday_probability_walkforward_v1.py -q
```

Walk-forward training on the real accepted five-day panel:

```
.\.venv\Scripts\python.exe scripts/research/train_intraday_probability_model_v1.py ^
    --config configs/intraday_probability_model_v1.json ^
    --panel data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv ^
    --output-dir reports/research/intraday_probability_model_v1
```

Independent locked validation:

```
.\.venv\Scripts\python.exe scripts/research/validate_intraday_probability_model_v1.py ^
    --config configs/intraday_probability_model_v1.json ^
    --panel data/processed/intraday_probability_panel_v1/panel_KLAX_2026-06-15_2026-06-19.csv ^
    --output-dir reports/research/intraday_probability_model_v1
```

Ruff (clean):

```
.\.venv\Scripts\python.exe -m ruff check ^
    scripts/research/train_intraday_probability_model_v1.py ^
    scripts/research/validate_intraday_probability_model_v1.py ^
    tests/test_intraday_probability_walkforward_v1.py
```

Determinism: two independent runs from clean temp dirs produce **byte-identical**
`walk_forward_predictions.csv`, `fold_manifests.json`,
`metrics_by_event_date.json`, and `verdict.json`, and a `model_manifest.json`
that is byte-identical after excluding the single wall-clock field
`created_at_utc`.

---

## 7. Results by held-out event date

Reported for pipeline demonstration only — **not** statistical evidence.

| test date | fold | decisions | Brier S(65) | ECE S(65) | Brier S(70) | ECE S(70) | Brier S(75) | ECE S(75) | bracket Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-06-18 | 1 | 57 | 2e-06 | 1.5e-03 | 3.33e-02 | 1.82e-01 | 8.6e-04 | 2.93e-02 | 0.7737 |
| 2026-06-19 | 2 | 57 | 6e-06 | 2.5e-03 | 7.39e-02 | 2.72e-01 | 3.1e-04 | 1.77e-02 | 0.7034 |

(Full per-threshold Brier/ECE values are in `metrics_by_event_date.json`. Bracket
Brier is large because the model concentrates probability mass near the
climatological optimum while the one-hot label sits in a different bin; these
numbers are mechanical smoke output, not a performance claim.)

Explicit baselines in the predictions CSV per test decision: **climatology**
(train-fold empirical `P(Tmax≥t)` per threshold) and **consensus-threshold**
(deterministic `1.0` if `consensus_remaining_max_f ≥ t` else `0.0`). Both are
fit/computed on training and applied to test only, and are reported as
**diagnostics without statistical interpretation**.

---

## 8. Tests and adversarial coverage

`tests/test_intraday_probability_walkforward_v1.py` — **29 tests**, split into
synthetic trainer unit tests and **production-path** trainer-CLI + independent
validator tests whose mutations refresh the relevant outer SHA-256 binding so
the validator fails on the *semantic* violation, not on a hash mismatch.

Synthetic unit tests:
1. leakage gate forbids the label / forbidden features as inputs;
2. walk-forward splits strictly causal, disjoint, expanding;
3. monotone survival is monotone and brackets sum to one;
4. PAV isotonic correctness on a known sequence;
5. calibration identity fallback on degenerate labels;
6. pipeline emits GO with label variance on ≥6 dates (no scope gate), and NO-GO
   when constant;
7. scope gate `current_scope_forces_no_go=true` forces NO-GO even with ≥6 dates;
8. panel gate refuses on a tampered pinned hash;
9. panel gate fails closed on missing/non-PASS / mutated generation-4 evidence;
10. **unavailable label** refuses the pipeline;
11. **fold overlap / non-chronology** refuses the pipeline;
12. **inconsistent repeated threshold rows** (differing feature value) fails.

Production-path adversarial + determinism tests (real trainer + real validator):
13. real end-to-end smoke: trainer + independent validator PASS, verdict NO-GO;
14. **duplicate prediction key** rejected;
15. **missing prediction key** rejected;
16. **swapped prediction key** rejected;
17. **wrong `y_ge_*` label** rejected (`n_y_ge_mismatch ≥ 1`);
18. **wrong train-only climatology** rejected (`n_baseline_clim_mismatch ≥ 1`);
19. **wrong consensus baseline** rejected (`n_baseline_cons_mismatch ≥ 1`);
20. **wrong preprocessor state** rejected (train mean mismatch);
21. **wrong calibration state** rejected (PAV value / n_cal_samples mismatch);
22. **hidden PAV state on an identity-fallback threshold** rejected;
23. **wrong final probability** rejected (`n_proba_reconstruct_mismatch ≥ 1`);
24. **valid-looking monotone distribution NOT produced by the bound model state**
    rejected while remaining monotone (`n_monotone_broken == 0`,
    `n_proba_reconstruct_mismatch ≥ 1`);
25. **all-rows valid monotone substitution** rejected globally;
26. **wrong `bracket_probs_sum`** rejected (`n_bracket_sum_violation ≥ 1`);
27. **output-artifact SHA-256 hash mutation** rejected (binding mismatch);
28. **model-manifest lineage mutation** rejected;
29. run-twice **determinism** proof (opaque artifacts byte-identical).

Result: **29 passed**. Fail-nonzero on adversarial tampering.

---

## 9. Hashes

Locked before final evidence (`validator_lock_v1.json`, repair generation 5;
the bound generation-4 lock belongs to the Component 2 panel):

| Program / config | SHA-256 |
|---|---|
| trainer `train_intraday_probability_model_v1.py` | `d23ec1843f797a256434fc74e874d9575a79aaa9a65878ad20747f38c45fc196` |
| validator `validate_intraday_probability_model_v1.py` | `05959faf742dcfef9c5c10635844d3516d0b00ed8b7679713e439454df81b01c` |
| validator config `intraday_probability_model_v1.json` | `7a6f6a047619fbf563b533427d9efbd7ca929e52c0641fe376db924a1c2e6f29` |
| validator test `test_intraday_probability_walkforward_v1.py` | `4026c8b194c4bfaff24a5cc7b4256df62709488d856533e58f10e715907f62cf` |

Generated artifacts (current bytes; the trainer embeds its own
`program_raw_sha256` and `config_canonical_sha256` and the SHA-256 of its four
sibling artifacts in `model_manifest.json`):

| Artifact | SHA-256 |
|---|---|
| `walk_forward_predictions.csv` | `bf446fd2d357ffc5b1375d6a24ef2d9cb01f29c2a38d83c52d0ba45e7923f635` |
| `fold_manifests.json` | `01d93992044aa848c904f83391063a8dd2593d0782b8467589e9ebaa6cab7801` |
| `metrics_by_event_date.json` | `cbb9017fb7442859e082f1a67733e5242227a25285259e4f32effb59577cecca` |
| `model_manifest.json` | `7fda025f67856eadf0d065ca6bc49898b881758bc5013884dbfc9a63d4815367` |
| `verdict.json` | `d1a8a23e4efae80a9c848ac3ee8f841cb35a89c932e11e8b3854439d9b941479` |
| `validator_lock_v1.json` | `941ae945649384de5cb987a108a4054163a3753f68f4fc5b0ba1a2fea7fd5483` |
| `validation_result_v1.json` | `e59df981a37b4401e59cccc55992eeaf41bb3c6b9d5bf180d2a8b6a1c04703a1` |

Out-of-sample predictions CSV is **byte-identical** across repeated runs
(determinism verified live with two clean-directory runs).

---

## 10. Independent validator

`scripts/research/validate_intraday_probability_model_v1.py` is
standard-library-only (plus numpy) and **does not import** the trainer. It
independently re-derives and re-checks:

* the fail-closed generation-4 panel gate;
* the **exact prediction-key set** from the panel + configured folds;
* split disjointness/causality/holdout-once/label-availability;
* deduplication and repeated-threshold-row consistency;
* leak-free features; survival monotonicity; bracket-sum-to-one;
  `bracket_probs_sum` equal to both 1.0 and the recomputed bracket-column sum;
  non-negative brackets;
* **recomputed** `y_ge_*` labels, train-only climatology, and consensus baseline
  (finding 2);
* **recomputed** preprocessing statistics, raw survival, and a local-PAV
  calibration re-fit (finding 3);
* the model-manifest **SHA-256 bindings** of the four sibling artifacts
  (finding 4);
* model-manifest config, trainer, and actual-panel lineage hashes, plus empty
  calibration state whenever identity fallback is declared;
* effective-sample-size reporting, the verdict gate, and the fail-closed scope
  gate (finding 6); metrics by event date; program-hash presence; and lock
  integrity.

Result:

```
reports/research/intraday_probability_model_v1/validation_result_v1.json
status: PASS   error_count: 0   lock_status: checked
row_count: 114   unique_event_dates: 5   n_decision_states: 285
prediction_keys_exact: true
n_proba_reconstruct_mismatch: 0   n_y_ge_mismatch: 0
n_baseline_clim_mismatch: 0       n_baseline_cons_mismatch: 0
n_bracket_reconstruct_mismatch: 0 n_bracket_sum_violation: 0
unique_held_out_dates: [2026-06-18, 2026-06-19]
```

**Validation limitation (stated honestly).** The validator reconstructs the raw
model probabilities from the *bound stored* `beta`/`bias` and independently
re-fits the calibration; it does **not** re-run the trainer's gradient-descent
optimizer, so it does not independently *prove* the coefficient fit. Its
calibration/model-fit claim is therefore limited to: *"the emitted predictions
are exactly those produced by the bound stored model state, and the
preprocessing statistics and calibration fit are independently re-derived."* It
does not claim to have independently re-derived the coefficients. The model-fit
verification is thus **reconstruction-against-bound-state**, not
**independent-optimizer-refit**.

---

## 11. Scope guardrails honored

- **Only weather + observation features** — no market inputs.
- **No PnL, EV, fee, quote, bid/ask, payout, contract, or strategy**
  computation; no Kalshi prices/contracts/outcomes read.
- **No CatBoost / HGB / XGBoost** or other flexible learner: the monoparameter
  monotone shared-location logistic is used solely to verify pipeline mechanics.
- Source adapter / causal panel / Kalshi evaluator / gradient files untouched.
- The five-day sample is treated **only** as an end-to-end smoke; no
  statistical or profitability claim is made.
- `current_scope_forces_no_go: true` makes the NO-GO verdict **fail-closed**:
  it cannot be silently flipped by appending dates.
- `no_commit`/`no_push` guardrails are corrected to `false`: this repair commits
  and pushes each milestone on `codex/t24-native-audit` per the accepting task.

---

## 12. Verdict

**NO-GO_FOR_STATISTICAL_EVALUATION** — with only five event dates (285
decision states that are correlated repeated measures, 2 unique held-out dates)
and a panel label that is constant per threshold except `t71`, no disjoint
expanding split can support a meaningful statistical evaluation of a
conditional probability model, and the honest verdict is not to claim one. The
walk-forward probability pipeline is nevertheless **proven end-to-end**: it
refuses unless the generation-4 panel gate passes; builds only the strictly
causal, disjoint, label-available folds (2, holding out 06-18 and 06-19, with a
third fold on 06-17 rejected for label leak); binds the actual panel CSV; fits
all preprocessing/model inside each training fold; calibrates only on the
calibration fold; predicts a valid calibrated distribution (monotone, brackets
summing to one, `bracket_probs_sum` consistent) on each of the 114 held-out
decisions; stores deterministic model+calibration state in the fold manifests;
collapses repeated threshold rows with an identity check; checks leakage,
deduplication, exact prediction-key equality, and determinism; its four output
artifacts are SHA-256-bound in the model manifest; the verdict is pinned
fail-closed by the scope gate; it fails nonzero on tampering; is covered by 29
adversarial/determinism tests and clean Ruff; and is validated by a locked
independent validator that recomputes every label, baseline, preprocessing
statistic, raw survival, and calibration fit (PASS, 0 errors). **No statistical
or profitability claim is attached to these numbers.**
