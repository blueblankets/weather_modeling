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

## 1. Honest scope

The accepted (generation-4) panel covers **5 event dates** (2026-06-15..19) with
**285 decision times** × 3 materialized thresholds = 855 rows. Each of the five
dates holds **57 decision times**; these 57 states per date are **repeated
measures sharing one daily-max outcome** and are therefore NOT independent
samples. Effective independent sample size is the **5 event dates**.

Observed daily-max proxy (`label_max_temp_f`) per date: 71, 70, 71, 70, 71. So
at every threshold except 71 the label is constant across the whole sample;
only `t71` shows variance (three dates ≥71, two <71). The honest gate therefore
requires **at least 6 unique event dates AND label variance** for statistical
evaluation; with 5 dates the truthful verdict is
`NO-GO_FOR_STATISTICAL_EVALUATION`.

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

The same fail-closed gate is re-derived independently inside the validator
(`validate_intraday_probability_model_v1.py`). Mismatch of any bound hash, a
missing/non-PASS validation or manifest status, wrong row/decision/date counts,
duplicate `(station, event_local_date, decision_time_utc, threshold_f)` keys, or
any mutation of the bound evidence refuses the run (adversarial tests prove
each).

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
  calibration and test rows. No calibration/test statistic enters the fit.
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
  calibration fold only** and applied **to the test fold only**. Because the
  accepted sample's labels are nearly degenerate, the calibrator reports an
  explicit **identity fallback** (documented per fold in the fold manifest) —
  it does not invent a spurious recalibration.

On the accepted sample the model honestly collapses toward the climatological
optimum: it concentrates bracket mass in the `[70,75)°F` region consistent with
the degenerate true labels. This is the correct, truthful smoke output — there
is no signal in five days of near-constant labels to justify a *conditional*
dependence.

---

## 5. Output distribution invariant

Every one of the 114 held-out decision rows carries a valid distribution:

* survival probabilities lie in `[0,1]` and are monotone non-increasing in
  threshold (0 violations);
* the 72 bracket probabilities `{<40, [40,41), …, [109,110), ≥110}` sum to
  **1.0** (validator reports `n_bracket_sum_broken=0`), each non-negative;
* metrics are computed **by held-out event date** (see §7).

---

## 6. Exact commands (run from `E:\Projects\kalshi_weather_agent_loops`)

Adversarial tests (14 passed):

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

Deterministic rerun: predictions / fold manifests / metrics are byte-identical
across two independent runs (`cmp -s` verified).

---

## 7. Results by held-out event date

Reported for pipeline demonstration only — **not** statistical evidence.

| test date | fold | decisions | Brier S(65) | ECE S(65) | Brier S(70) | ECE S(70) | Brier S(75) | ECE S(75) | bracket Brier |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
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

`tests/test_intraday_probability_walkforward_v1.py` — **14 tests**:

1. leakage gate forbids the label / forbidden features as inputs;
2. walk-forward splits strictly causal, disjoint, expanding;
3. monotone survival is monotone and brackets sum to one;
4. PAV isotonic correctness on a known sequence;
5. calibration identity fallback on degenerate labels;
6. pipeline emits GO with label variance on ≥6 dates, and NO-GO when constant;
7. panel gate refuses on a tampered pinned hash;
8. panel gate fails closed on missing/non-PASS / mutated generation-4 evidence;
9. **unavailable label** refuses the pipeline;
10. **fold overlap / non-chronology** refuses the pipeline;
11. **inconsistent repeated threshold rows** (differing feature value) fails;
12. **invalid probability/bracket output** (bracket-sum != 1) fails the
    independent validator;
13. end-to-end determinism (byte-identical predictions on two runs);
14. subprocess train+validate on the real panel (both exit 0, verdict NO-GO).

Result: **14 passed**. Fail-nonzero on adversarial tampering (a tampered
bracket probability makes the independent validator exit 1 with
`n_bracket_sum_broken ≥ 1`).

---

## 9. Hashes

Locked before final evidence (`validator_lock_v1.json`, repair generation 3;
the bound generation-4 lock belongs to the Component 2 panel):

| Program / config | SHA-256 |
|---|---|
| trainer `train_intraday_probability_model_v1.py` | `4dcc41c597babf15b0e0fcff055de3ae050e5d1780686024c906fef7da2812bd` |
| validator `validate_intraday_probability_model_v1.py` | `efa5e0a34b276b1494b383c0788688093238b74f39e80a71cc68919493de8f63` |
| validator config `intraday_probability_model_v1.json` | `7982ef5d1e8ad7a47b88ac0d51b36abda5bd8e42c46cb6ed039e406e4b92f463` |
| validator test `test_intraday_probability_walkforward_v1.py` | `2bdb8428a3948c917aac97b8bc0a7fdaf8c369202fc0002df65932848af64c8f` |

Generated artifacts (current bytes; the trainer embeds its own `program_raw_sha256`
and `config_canonical_sha256` in `model_manifest.json`):

| Artifact | SHA-256 |
|---|---|
| `walk_forward_predictions.csv` | `766619405f505e836bf7a38dca5c4108c9a6228b4f1bd89a2a931d9baf930b4b` |
| `fold_manifests.json` | `47c7717aac23c86a5f03750de0f9fa14ecb54d2564e2ababa1f814e51dbbc516` |
| `metrics_by_event_date.json` | `8cc86c77815e3d3ce93fbc0356d6f2eb971e2f7dc8ce4fbfcc5d290a984be9cb` |
| `model_manifest.json` | `dbf894a95684529e4348db1c32dd7ff6656303a871ed2a2a454999b02ca83161` |
| `verdict.json` | `afb502bf2e8c4b5f130603131ae71296021531b3555ebf66a62bebb6d8e3d6e5` |
| `validator_lock_v1.json` | `63cb20f2adde4ad3c169da6e45d9029487c4bdf8adaadfb8dca3f533363aac94` |
| `validation_result_v1.json` | `e23d734e5378b88e986304a725f1076b62e9afe63ba88dc7976797979c88f111` |

Out-of-sample predictions CSV is **byte-identical** across repeated runs
(determinism verified live with `cmp -s`).

---

## 10. Independent validator

`scripts/research/validate_intraday_probability_model_v1.py` is
standard-library-only and **does not import** the trainer. It independently
re-derives and re-checks: the fail-closed generation-4 panel gate, split
disjointness/causality/holdout-once/label-availability, deduplication and
repeated-threshold-row consistency, leak-free features, survival monotonicity,
bracket-sum-to-one, non-negative brackets, calibration/preprocessing separation,
effective-sample-size reporting, the verdict gate, metrics by event date,
program-hash presence, and lock integrity. Result:

```
reports/research/intraday_probability_model_v1/validation_result_v1.json
status: PASS   error_count: 0   lock_status: checked
row_count: 114   unique_event_dates: 5   n_decision_states: 285
unique_held_out_dates: [2026-06-18, 2026-06-19]
n_monotone_broken: 0   n_bracket_sum_broken: 0
```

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
third fold on 06-17 rejected for label leak); fits all preprocessing/model
inside each training fold; calibrates only on the calibration fold; predicts a
valid calibrated distribution (monotone, brackets summing to one) on each of the
114 held-out decisions; collapses repeated threshold rows with an identity
check; checks leakage, deduplication and determinism; fails nonzero on
tampering; is covered by 14 adversarial/determinism tests and clean Ruff; and is
pinned by a locked independent validator (PASS, 0 errors). **No statistical or
profitability claim is attached to these numbers.**
