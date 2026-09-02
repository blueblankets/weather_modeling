# KLAX Model V2 Feature Ablation Audit

Date: 2026-09-02

Status: **PASS FOR DIAGNOSTIC COMPARISON; NOT A MODEL-SELECTION RESULT**

Five feature sets were declared before this audit run and evaluated with the
same model, five date folds, label embargo, calibration procedure, and
held-out-date bootstrap as the accepted V2 baseline. The full 23-feature
control reproduces the accepted Brier score exactly.

| Variant | Features | Brier | Difference vs climatology | 95% date-block interval |
|---|---:|---:|---:|---:|
| Full control | 23 | 0.090351 | -0.070081 | [-0.089829, -0.051154] |
| No slopes or HRRR supplemental | 17 | 0.090686 | -0.069748 | [-0.089550, -0.050945] |
| Compact core | 11 | 0.093310 | -0.067118 | [-0.086833, -0.048421] |
| Forecast only | 15 | 0.099291 | -0.061099 | [-0.080920, -0.042417] |
| Observation only | 9 | 0.126742 | -0.033631 | [-0.049534, -0.018516] |

## Interpretation

The high-missingness 30/60-minute slopes and HRRR supplemental
dewpoint/wind/cloud fields contribute almost no aggregate improvement in this
sample. Removing all six changes Brier by only +0.000335. The 11-feature core
also retains nearly all of the aggregate gain, at +0.002959 versus the full
control.

Forecast and observation state both matter. Forecast-only is stronger than
observation-only, but the combined models are best. The observation-only model
underperforms climatology in fold 5 by +0.0216 Brier, while forecast-only barely
beats it there by -0.0013. The later-history weakness seen in the stability
audit therefore remains a real concern.

## Decision boundary

These variants reuse the same 150 held-out dates already inspected for the
accepted baseline. Their relative ranking is post-fit diagnostic evidence, not
an untouched model-selection test. The 17-feature no-slope/no-supplemental
variant is a sensible simpler candidate because it avoids fields missing on
24-37% of rows, but it must be declared in advance and tested on new stations
or a later untouched time period before replacing the full baseline.

The exact audit output is `ablation_audit.json`. It is deterministic across two
runs, and three focused tests cover immutable input contracts and rejection of
unknown or duplicate feature lists.

