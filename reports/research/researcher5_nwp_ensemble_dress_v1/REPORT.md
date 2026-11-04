# Researcher 5 #63 — No-fit NWP forecast-geometry distribution dressing

**Final verdict: REJECT / NO_ADVANCE.** A single, prespecified, no-fit ensemble-shaped distribution **materially worsened** the frozen C1+B weather CRPS. No operational change, merge, model promotion, station-specific override or further retuning of this hypothesis is warranted. The original accepted B ridge/location and logistic scale remain unchanged. Original #51 is a separate, promising exposed-development-only candidate; #42 remains rejected for registration noncompliance; #56's signed correction is also rejected.

## Protocol and candidate

The exact one-configuration protocol was committed **before scoring** at `c4b63e2`, experiment registry `experiments/registry/researcher5_nwp_ensemble_dress_v1.json`, SHA-256 `d5ecca42d55e7dd0e999b3380e0c2f0769cb87ce1a50d81ce54f3a3275e88f8a`. The executable scorer plus eight synthetic/numeric tests was separately prescore committed at `164526a`. The source is only the same SHA-pinned B out-of-fold predictions (42,657 rows, 28 folds, eight stations, original ACIS proxy) and an existing **label-free** 62,472-key reconstruction from the pinned canonical Stage1 issued HRRR/GFS/GEFS forecasts. Original B OOF SHA-256 `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`; label-free NWP source SHA-256 `f265ae3c227d9a2cd4e56bbb7c796a13cd83865f2f7ad5c92e7da380825ec420`.

For every station/date/decision with at least two finite NWP remaining-maximum forecasts, calculate their within-row arithmetic mean and zero-mean signed deviations. With frozen B center \(m_B\), frozen B logistic scale \(s_B\), and each issued NWP deviation \(d_i\), use the *fixed, non-fitted* mixture:

\[
S_{63}(t)=\frac{1}{n}\sum_{i=1}^{n}\sigma\left(\frac{m_B+0.5d_i-t}{s_B}\right),\quad t\in\{40,41,\dots,110\}.
\]

Each logistic component retains exactly the B scale, and the arithmetic component-location mean remains \(m_B\). It is not a location correction, fitted adaptive width, trained asymmetric tail, or learned full-model probability stack. When fewer than two finite forecasts are available or any deviation exceeds 20°F (fixed quality guard), candidate survival falls back **exactly** to original B. No parameters, loss functions, component weights or season/clock gates were searched or tuned; no labels were accessed during constructing the mixture. Original 28-fold accepted test rows were all retained in statistical comparisons.

## Retrospective results on the original exposed folds

| Metric | Result |
|---|---:|
| Frozen B equal-station/date CRPS | **0.913720244°F** |
| #63 candidate CRPS | **0.929791873°F** |
| Candidate − B (positive is worse) | **+0.016071629°F, +1.76%** |
| Predeclared 3,000 resample station/date bootstrap 95% CI | **[+0.011685411, +0.020475891]°F** |
| Seven-consecutive-observed-station-date block bootstrap 95% CI | **[+0.011024186, +0.020893230]°F** |
| Improving station point estimates | **0/8 (required ≥6)** |
| Regressing station-folds | **24/28** |
| Mixture-enabled test decisions | **42,657/42,657 (100%)** |
| Station, pooled and practical advancement gates | **FAIL** |
| Frozen tails safeguards | Pass, but insufficient to rescue a negative primary score |

The mixture activates on every accepted frozen B test decision because the original model-eligible keys all contain at least two finite forecast maxima without triggering the prespecified extreme-divergence quality guard. This coverage was observed **after** the protocol was frozen and does not authorize a revised missingness or shrinkage policy.

## Station outcomes

| Station | Candidate − B mean CRPS (°F) | Date bootstrap 95% CI (°F) |
|---|---:|---|
| KATL | +0.011830 | [−0.006540, +0.027584] |
| KAUS | +0.016794 | [+0.007583, +0.027018] |
| KBOS | +0.016754 | [+0.006216, +0.026345] |
| KDEN | **+0.023043** | **[+0.013687, +0.032223]** |
| KLAX | +0.010967 | [−0.000125, +0.021141] |
| KMSY | **+0.022809** | **[+0.006546, +0.039515]** |
| KPHX | +0.020073 | [+0.007153, +0.032547] |
| KSEA | +0.006303 | [−0.006220, +0.018146] |

Five stations have 95% bootstrap intervals entirely above zero, confirming the **station-safety gate failure** beyond the 0/8 improvement count. Large fold regressions include KDEN 4 +0.04731°F, KDEN 3 +0.04151°F, and KMSY 1 +0.03710°F. No post-outcome city filtering was attempted.

## Calibration, local time, tails and scientific interpretation

All four fixed-threshold Brier scores worsened: at 65°F 0.019754→0.020211, 75°F 0.021550→0.022156, 85°F 0.020526→0.021060, and 95°F 0.002676→0.003139. The frozen B center is not moved, so decision-level center MAE, p95 absolute location error and ≥5°F absolute center-error rate remain exactly unchanged; their original safeguards pass vacuously. The p99 per-decision CRPS *improved* by 0.238337°F, suggesting the broadened mixture may occasionally soften extreme misses, but this is overwhelmed by worse calibration on ordinary station-dates.

Exploratory time bands expose a nonuniform failure: **05:00–09:59 −0.016917°F**, 10:00–13:59 +0.001276°F, **14:00–19:59 +0.058368°F**. A plausible explanation is that undamped model spread becomes excessive as remaining-day weather uncertainty narrows, making equal-weight, uniform all-day mixture dressing inappropriate. This is a **post-hoc diagnostic from already exposed outcomes**, not valid evidence for a revised early-only switch, different coefficient, asymmetric weighting or model-specific gating. Any new proposal must have a separate preregistration and genuinely new confirmation before promotion; further tuning on the same dates increases selection bias.

## Integrity and source limitations

Preflight reconstructed **42,657 of 42,657** exact forecast-source decision joins from the original pinned, no-label Stage1 historical source proof; no other worktree or raw forecast product was downloaded. The source proof also verifies per-decision HRRR selected cycle, signed forecast path and canonical original B model-source identity across 62,472 physical cal/test keys. It proves original *assumed* source-cycle consistency, **not** actual first-receipt, parser-ready or event-source timing. Historical outcomes are ACIS proxy and are not bound to exact authoritative NWS CLI revision/settlement versions or executable market quotes.

`scripts/research/score_researcher5_nwp_ensemble_dress_v1.py` is one-score-only and recreates the exact B baseline CRPS to numerical tolerance before evaluating its fixed candidate. `scored/manifest.json` includes exact immutable registry, scorer, output, B and source input hashes. `scripts/research/audit_researcher5_nwp_ensemble_dress_v1.py` checks all 42,657 saved key/score/probability arithmetic without model fitting, and verifies a fixed sample of 491 source-to-mixture rows against the preregistered formula. Maximum saved CRPS reconstruction discrepancy is 5×10⁻⁹°F, attributable to stored 9-decimal survival rounding; sampled survival deviations are ≤5×10⁻¹⁰. This is not an independent retraining or new held-out result. Eight focused prescore unit tests passed.

## Final advancement and integration decision

**Reject #63 entirely for advancement.** Its historical source reconstruction and reusable probability-mixing code can be retained as a negative test, but exporting it into the operational or prospective accepted-event producer is not justified by the score. Original B remains frozen and unchanged. #51's positive but exposed, KDEN/KSEA-regressing HRRR future-path candidate remains **development-only** with 0 genuinely unseen source-certified dates; it is not promoted. Task #21 still must deliver real accepted raw-source→29-feature (and independently derived same-cycle A forecast-path, if testing #51) event rows; task #11 must deliver weather-source-correct and separately Kalshi contract/outcome and quote/economic evidence. No actual source-ready certification, model promotion, market orders, outside data downloads, or P&L claims have been made.
