# Researcher 6 — Chronologically out-of-sample residual learning for C1+B

**Experimental result: PASS the preregistered retrospective development gate; request one independent model audit and genuinely fresh confirmation. No production promotion.**

This work answers the distinct training-mechanism question left open by
Researcher 5's task #42 and its independent #46 audit. The original #42
historical nonlinear improvement was mathematically reproducible but had
trained its booster on same-row **in-sample ridge residuals**, contrary to
its registered out-of-sample target. This experiment instead trains every
booster residual target using a ridge model whose training labels are strictly
earlier than that target's event date. The baseline is the unchanged frozen
29-feature C1+B model.

## The single frozen comparison

| Proper score / safety | Frozen B | New OOF residual booster |
| --- | ---: | ---: |
| Equal-station/date 40..110°F grid CRPS (°F) | 0.91372024 | **0.90175849** |
| Candidate-minus-B CRPS (°F) | — | **−0.01196175** |
| Relative CRPS reduction | — | **1.31%** |
| 3,000-resample paired station/date 95% CI for difference (°F) | — | **[−0.01593377, −0.00813248]** |
| Non-gating seven-consecutive-date moving-block 95% CI (°F) | — | **[−0.01700043, −0.00765985]** |
| Stations with strictly improved station/date CRPS | — | **6 of 8** |
| Model selection | original ridge alpha and logistic width | original B plus {0,0.25,0.5} calibration-selected residual blend |

The candidate meets every fixed mechanical development-advancement threshold:
pooled gain at least 0.010°F, upper paired 95% interval below zero, six or
more improving stations, no station-level deterioration >+0.020°F or
fully positive station bootstrap interval, and no adverse frozen tail
threshold. The 7-day block confidence interval is a post-score, non-gating
dependence sensitivity check computed solely from saved decisions; it did
not involve another model training or candidate score. Negative is better.

The **42,657** paired decisions span exactly **28** source-defined station
folds, **eight stations**, and **814** station-event dates (event days
2026-02-03 through 2026-06-29). The comparator's original source identities,
training folds, labels, test keys, final ridge locations, logistic scales, and
CRPS values reproduced exactly before the new candidate was scored.

## Station and temporal diagnostics

| Station | Station-dates | B CRPS °F | Candidate CRPS °F | Difference °F |
| --- | ---: | ---: | ---: | ---: |
| KATL | 90 | 1.053131 | **1.024896** | **−0.028236** |
| KAUS | 60 | 0.972047 | 0.972047 | 0.000000 |
| KBOS | 120 | 1.094498 | **1.081967** | **−0.012531** |
| KDEN | 120 | 0.938551 | **0.935696** | −0.002855 |
| KLAX | 124 | 0.900017 | **0.890987** | −0.009030 |
| KMSY | 90 | 0.817023 | **0.777009** | **−0.040014** |
| KPHX | 90 | 0.655964 | **0.652936** | −0.003028 |
| KSEA | 120 | 0.878530 | 0.878530 | 0.000000 |

KATL, KBOS, KLAX, and KMSY have station-level date-block intervals wholly
below zero; KDEN and KPHX have uncertain station-specific gains. KAUS and
KSEA have unchanged scores because original per-fold calibration always
selected the zero correction. Neither is a newly inferred city exclusion.
The fixed method selected 0.50 blend in 14 of 28 folds, 0.25 in two folds,
and 0.0 in twelve folds. Every fold had sufficient source support: the
minimum was 56 historical event dates with complete B family variables.

There were **12 improving**, **4 worsening**, and **12 zero** source-defined
held-out folds. The adverse folds are KDEN fold 1 (+0.01093°F) and KLAX
folds 1 (+0.00222°F), 2 (+0.00277°F), and 4 (+0.00261°F). These are exposed
subgroup findings, not grounds to suppress a station/fold or change the model.

| Civil-local decision band | Paired decisions | Candidate-minus-B CRPS (°F) |
| --- | ---: | ---: |
| 05:00–08:59 | 11,922 | −0.015848 |
| 09:00–13:59 | 15,020 | −0.013952 |
| 14:00–19:00 | 15,715 | −0.005366 |

Frozen tail safeguards all pass: p95 absolute center error improves by
0.05222°F, frequency of absolute center error ≥5°F falls by 0.000914
(fraction, 0.0914 percentage points), and p99 single-decision CRPS improves
by 0.03951°F.

Historical B feature coverage is materially incomplete at the intraday
decision level. Across 42,657 matched test decisions, all four B residual/
innovation variables are present on **9,534** decisions (22.4%); the remainder
use the original frozen B imputation path. The conditional matched test score
is −0.011483°F on fully observed B-feature decisions and −0.012053°F on
partially missing decisions; the **all-decision** score and safety gates
above include both groups. The source-only preflight's 56+ complete
*station-dates* per fold is a different denominator from the per-decision
complete-feature count. Neither denominator certifies live source receipt.

## Exact, chronologically isolated mechanism

Registration `experiments/registry/researcher6_prequential_residual_v1.json`
was committed at **`bf94cba` before any new candidate score**, with
SHA-256
`2f38ccf2ef3d9661e6d51693f1965f9ea9e714989eef7aa742d7052397c2fe0a`.
Scorer/test implementation was separately committed and pushed at
`42fb35c` before its sole retrospective run.

For each frozen B fold, let `C` denote its earliest original calibration
date. Construct exactly four nonoverlapping prequential target blocks:
`[C-91,C-70)`, `[C-70,C-49)`, `[C-49,C-28)`,
`[C-28,C-7)`. For each block starting `D`, fit one temporary B
29-feature ridge with **fixed alpha=10** using only labels from dates
no later than `D-7`. Predict that block without training on its labels.
The inner response is ACIS max minus the **out-of-sample**
clipped/floored ridge center. All 4 blocks use their own strictly prior
model and only their target rows enter the booster.

Fit the single unchanged-size station-specific histogram gradient booster
on these historical OOF error targets with date-weighted observations:
`max_iter=40, learning_rate=0.05, max_leaf_nodes=7,
min_samples_leaf=120, l2_regularization=100,
early_stopping=false, seed=20261103`.
The resulting model predicts a residual correction to the **original
frozen B ridge**. Its amplitude is chosen from `{0,0.25,0.5}` using
only the original chronological *calibration* dates, not test labels.
The original B ridge alpha, selected width, physical floor, residual
clip, and 40–110°F logistic probability grid remain unchanged.

The predeclared source-sparsity fail-safe is exactly B whenever fewer
than 40 historical target dates have complete B residual features.
All 28 folds exceeded that limit, so the zero-blend cases above were
calibration decisions, not emergency source failure. No training label
shares its date with the model producing its OOF prediction. All source
date blocks and the original training/calibration/test boundaries are
listed in `scored/folds.json`.

## Reproducibility and scored artifacts

| Artifact | SHA-256 |
| --- | --- |
| Frozen B OOF comparator | `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c` |
| Frozen 29-feature B local sidecar | `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |
| Canonical Stage-1 panel manifest | `3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325` |
| New scored predictions `scored/predictions.csv.gz` | `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` |
| New scored fold chronology `scored/folds.json` | `caee19dbf920958a9f43e690811e0a6331a5454d13c6fa6832943ec96edf70f4` |
| New `scored/metrics.json` | `244729d4b88c13225a660b164ab13f1d9a7d67f8ea1c3e4a63b6ec31d1ea34d3` |

The scorer reuses the independent #46 clean-source loader, which imports
the immutable published R5 evaluation/scoring helper by pinned Git commit
and redirects the B sidecar's archived absolute path to the exact local
SHA-matched file. It never opens the unhanded source builder. The
training-free `scripts/research/audit_researcher6_prequential_outputs_v1.py`
independently reconstructed each B/candidate logistic survival grid and
per-decision CRPS from the saved center, scale and label. On all **42,657**
rows, the maximum source location/scale/CRPS or candidate CRPS deviation
was **0.0** in the reconstruction. It also verified all recorded inner
fold chronological boundaries and exact 814 station-event-date universe.

Reproduction commands:

```powershell
python -m pytest -q tests/test_researcher6_prequential_residual_v1.py tests/test_audit_researcher6_prequential_outputs_v1.py
python scripts/research/preflight_researcher6_prequential_residual_v1.py
python scripts/research/score_researcher6_prequential_residual_v1.py
python scripts/research/audit_researcher6_prequential_outputs_v1.py
python scripts/research/check_researcher6_prequential_shadow_readiness_v1.py
```

**One** frozen development score was run; subsequent saved-output audit and
moving-block confidence interval were computed without another model fit.
No hidden or retrospective label was presented as a new validation split.
Scientific rationale for making base-model residual targets out-of-sample
is consistent with cross-fitting practice (see
<https://docs.doubleml.org/stable/guide/resampling.html>), while the
strictly *past-only* windows here are specifically chosen for forecasting.
This study does not estimate a causal effect using double machine learning.

## Prospective readiness and actual limitations

The source-approved Stage-1 local archive ends June 2026. This research has
already exposed all 2026-02-03 through 2026-06-29 evaluation dates, and
the July 1–25 sealed historical period has already been used elsewhere.
No genuinely untouched, source-certified station dates exist locally for
the current candidate. Thus **the 1.31% gain is historical development
evidence only**. Chronological 7-day training buffers are conservative
assumptions and do not certify original ACIS publication time. The
underlying weather forecasts' actual first-public/source-cycle,
receipt/parse, feature-ready, and consumer-ready boundaries are not
fully proved at decision time. ACIS labels remain a daily-high **proxy**,
not the binding Weather Company/CLI settlement outcome with revision rules.
No quote, spread, fee, fill, payout, trade or executable edge was evaluated.

`PROSPECTIVE_SHADOW_CONTRACT.json` defines a compatible forward-only
29-feature source-ready interface from task #21 and a delayed outcome
certificate from task #11. It requires immutable paired B/candidate
probabilities **before** an outcome, all eight stations, 75 complete days
within the first 90 prospective calendar days, and independently bound
settlement/version information. It includes the same CRPS, uncertainty,
station/tail gates and explicit C1+B fallback. It deliberately leaves
`candidate_model_inference_enabled=false`; a final deployable eight-station
model identity must be independently frozen before any genuine prospective
event. The read-only readiness script verifies the existing frozen B
model/schema hashes, including Git CRLF normalization, and establishes
**zero** accepted baseline event records and **zero** eligible confirmed
fresh station-dates. Readiness is `INSUFFICIENT_COVERAGE_NO_GO`.

An independent auditor should now inspect this *new candidate's* date and
label chronology, 29-feature receipt-time validity, unchanged fold
comparability, station adverse periods and frozen code/model provenance.
Audit task #46 is complete and must not be rerun. Researcher 4's width
candidate (#45/#47) and Researcher 2's residual-memory candidate (#49)
remain separate; post-hoc composition of their exposed wins is not fresh
confirmation. A parallel **feature-only** preflight found that the existing
C family of five-minute temperature changes is complete in 41,654 of
42,657 B OOF decisions (97.6%), a possible distinct later research
hypothesis, but no C-augmented booster was registered or scored here.

**Decision:** Retain the frozen C1+B operational research baseline.
Advance #48 only to one independent review and future source-certified
shadow evaluation; no integration, production route, automatic trading or
market-edge claim follows from the exposed historical result.
