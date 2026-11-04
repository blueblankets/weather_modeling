# Researcher 7 — prequential nonlinear center + online calibrated width

**Board:** #53 | **Research branch:** `codex/researcher7-prequential-width-v1` | **Registered score:** `ADVANCE_FRESH_CONFIRMATION_ONLY`

The preregistered no-fit composition of Researcher 6's new prequential out-of-sample residual center (#48) and Researcher 4's earlier-OOF online calibrated width (#45) **improves retrospective development CRPS over frozen B and over both individual component models**. The candidate addresses the original #50 experiment's dependency on a noncompliant #42 in-sample residual learner, by using the distinct #48 learner instead.

**This is a development-qualified numerical result, not production qualification.** The #48 component's separate independent chronology/source review is still pending; historical feature availability was partly assumed; the 2026 ACIS daily-high label is a proxy, and all historical folds have been exposed. No exact Kalshi event-specific settlement labels, quotes, executable trades, or untouched 2026 holdout outcomes were assessed.

## Frozen hypothesis and implementation

The predictor is the logistic survival distribution at integer °F thresholds `k=40..110`:

```text
composite_center_f = #48 candidate_location_f  (prequential OOF-target booster)
composite_scale_f  = #45 candidate_scale_f     (earlier OOF date-calibrated width)
S(k) = sigmoid((composite_center_f - k) / composite_scale_f)
```

The four combinations are compared on every **exact** original station/fold/event-date/decision-time key: frozen B center+B scale, #45 B center+online width, #48 prequential center+B scale, and #53 prequential center+online width. No additional fit, parameter, station/time gate, mixture weight, feature source, or fallback switch is learned. Integer-temperature bracket masses come from consecutive survival differences with open tails; all probabilities are monotone, finite, and normalized.

Preregistration committed before scoring at `709819d`, schema validated and declaration frozen at SHA-256 `bcbbf8cf9332606abff0de5c813539539ef45c5ed2fb2c27d926022d113a4282`. Scorer and three focused tests committed at `8e7f231`, scorer SHA-256 `ddbaef04ac754a6290d4b215b7c6bc3c00811b974c984f1337273bfc5184791d`. One candidate and one development score were run, with no post-score tuning.

### Source identities

- Frozen original C1+B OOF predictions: `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- Researcher 4 #45 calibrated width file: `70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc`.
- Researcher 6 #48 committed prequential center file: `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0`, owner commit `3831ebb` (full `3831ebbe930b09eff41782b0124396f9751513d6`).

Before any new score, the scorer required #48's exact SHA **in its owner's committed Git HEAD blob** and local bytes, both source component hashes, frozen B source hash, all 42,657 unique shared keys, 814 station-dates, original 28 folds, station/label/clock agreement and reproduction of all saved B/#45/#48 row scores within 1e-6°F. These checks passed. The source-owner checkout was only read from its committed output artifact; no #48 code, training or audit was rerun, and no other agent's files were modified.

## Paired retrospective development score

The proper scoring target was 40..110°F integer-threshold sum of squared survival errors. Repeated 15-minute decisions were first averaged within their station-date, then dates equally within each station, then all eight stations equally. Each paired 95% CI resamples full station-dates separately within the eight stations (4,000 draws, seed 20261103).

| Forecast | Equal-station-date CRPS (°F) | #53 minus comparator (°F) | 95% paired bootstrap CI (°F) |
|---|---:|---:|---:|
| Original frozen B | 0.913720 | **−0.025058** | [−0.030055, −0.020067] |
| #45 width alone | 0.900116 | **−0.011453** | [−0.015121, −0.007846] |
| #48 prequential center alone | 0.901758 | **−0.013096** | [−0.016246, −0.010001] |
| **#53 prequential center + online width** | **0.888662** | — | — |

This is a **2.74% reduction versus original B**, a further **1.27% versus #45** and **1.45% versus #48**. Both incremental comparisons exceed the registered 0.005°F practical gain and have paired CIs strictly below zero. A secondary shared **seven-calendar-day block bootstrap** across all stations also yields fully negative 95% intervals: vs B [−0.033166, −0.017270], vs #45 [−0.015548, −0.007748], vs #48 [−0.018054, −0.008000]. This sensitivity retains cross-station calendar dependence but does not cure research-selection exposure.

### Station effects and adverse folds

| Station | Δ CRPS vs B | Δ vs #45 | Δ vs #48 |
|---|---:|---:|---:|
| KATL | −0.044028 | −0.028014 | −0.015792 |
| KAUS | −0.019156 | 0.000000 | −0.019156 |
| KBOS | −0.021974 | −0.012391 | −0.009443 |
| KDEN | −0.003548 | −0.002777 | −0.000693 |
| KLAX | −0.025411 | −0.008348 | −0.016380 |
| KMSY | −0.059370 | −0.037747 | −0.019356 |
| KPHX | −0.008559 | −0.002349 | −0.005531 |
| KSEA | −0.018418 | 0.000000 | −0.018418 |

Every station's aggregate point estimate improves versus frozen B, and six improve over both individual components; KAUS and KSEA equal #45 because #48's calibration chose B-center fallback there. The **KDEN improvement is weak**. Several original 30-day station-fold results regress: KDEN fold 1 (+0.011406°F vs B), KDEN fold 3 (+0.023473°F vs B, +0.026682°F vs #48), and KLAX folds 1 and 2 (+0.001953/+0.002768°F vs B). These were retained in full, with no suppression or conditional switching.

The three predeclared civil-local bands (early 05:00–09:59, midday 10:00–14:59, late 15:00–19:00) improve against B by −0.022156, −0.006674 and −0.049079°F per decision respectively. **Midday regresses +0.003692°F versus #48 alone**, despite the full-population gain; a post-hoc daytime gate is therefore prohibited under this registration.

### Tail and calibration safeguards

| Metric | Original B | #48 prequential center | #45 width | #53 combined |
|---|---:|---:|---:|---:|
| p99 per-decision CRPS (°F) | 5.04892 | 5.00941 | 4.94443 | **4.90272** |
| 90% interval empirical coverage | 88.97% | 89.25% | 90.21% | **90.47%** |
| Center MAE (°F) | 1.26254 | 1.24681 | 1.26254 | **1.24681** |
| p95 center absolute error (°F) | 3.69424 | 3.64202 | 3.69424 | **3.64202** |
| Center errors ≥5°F | 2.05% | 1.96% | 2.05% | **1.96%** |

All preregistered station mean, tail, central-coverage and source/probability mass checks pass. The center-error metrics match #48 because #53 leaves its location unchanged.

## Limits and handoff

The earlier Researcher 7 #50 composition, using #42's in-sample-residual nonlinear center, scored **0.883200°F**, numerically lower than #53. That experiment remains useful **exploratory development evidence only**: independent #46 found #42's first-stage residual training departed from its frozen OOF mechanism, and the #42 owner rejected model advancement. #53 uses the newly registered, explicitly prequential #48 candidate instead. No repeated exposed historical comparison may turn either result into independent confirmation.

The #48 time-purged ridge error targets address the specific original training-protocol mismatch. They do not certify the original historical forecast/observation publication or feature-ready times, nor transform ACIS proxy labels into event-specific exchange settlement truth. Independent review of #48, valid source-to-29-feature accepted events (#21), a source-certified outcome/quote stream (#11), and genuinely future untouched station-dates are still prerequisites. Market execution performance must separately address bid/ask, spread, fees, latency and fills.

**Reproduction** (read-only preflight; the scorer refuses overwriting a spent result):

```powershell
python -m pytest -q tests/test_researcher7_prequential_width_v1.py
python scripts/research/score_researcher7_prequential_width_v1.py --prequential-predictions ../researcher6-prequential-residual-v1/reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz --preflight-only
```

Result files: `scored/predictions.csv.gz` SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264`, `scored/metrics.json` SHA-256 `3752b128ae724983593ad7cfac8d81b480bfe54aabea18e27f65ab77606cb093`, and `scored/manifest.json`. No extra weather data were downloaded or collected; the existing frozen C1+B baseline and operational trading code are unchanged.

**Disposition:** keep #53 as a reproducible, numerically positive research candidate for future confirmation, conditional on #48's independent review and the common #21/#11 source/settlement gates. Separately preregistered task #54 investigates five-minute observed trajectory increments as a distinct causal signal; it must satisfy its own all-decision fallback and tail safeguards, and cannot validate #53's exposed dates.
