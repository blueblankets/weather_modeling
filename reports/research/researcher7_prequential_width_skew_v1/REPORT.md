# Researcher 7 — prequential center, calibrated width, asymmetric tails

**Board task #59 | Verdict: REJECT under the preregistered calibration safeguard | Development only**

This new no-fit composition achieves the **lowest observed historical CRPS** in Researcher 7's sequence, **0.873262°F** versus original B **0.913720°F** (4.43% reduction), and significantly beats both strong component compositions. It nevertheless **fails its precommitted central 90% calibration safeguard**: observed interval coverage declines from **90.47%** (#53 center+width) to **88.46%** (#59 center+width+skew), causing absolute calibration error to worsen by approximately **1.07 percentage points**, above the registered **1.00 point** maximum. This verdict was made from the frozen gate and was not retuned. **No advancement or production model promotion.**

## Scientific hypothesis and frozen inputs

Median/location bias, symmetric probability dispersion and asymmetric warm-versus-cold residual tails may be complementary. The original #53 candidate already used source #48's date-purged prequential out-of-sample ridge-residual center and source #45's earlier out-of-fold calibrated width. Separately, Researcher 6 task #55 selected a signed skew per station/fold/three original civil-local time bands on its **earlier original B calibration dates**, using a fixed seven-point grid and shrinkage. This experiment transferred the already-frozen original #55 coefficients **without refitting or reselection** onto the unchanged #53 center and width:

```text
mu = #53 prequential center
s  = #53 online calibrated logistic width
e  = #55 signed coefficient fitted on earlier B calibration dates
S(k) = sigmoid((mu-k) / [s*(1+e)])    for integer k < mu
S(k) = sigmoid((mu-k) / [s*(1-e)])    for integer k >= mu
integer thresholds k = 40..110F inclusive
```

The two pieces join at median probability 0.5, are monotone, and their differences form nonnegative normalized integer temperature bracket probabilities with open tails. With original skew zero, the candidate reproduces #53 exactly. No observation/weather source data, station switch, parameter grid, mixture weight or additional fit was introduced. Skewed temperature postprocessing is scientifically motivated by Gebetsberger et al., 2019, DOI 10.5194/ascmo-5-87-2019; this literature is not evidence of gain for the current target cities.

Registry `experiments/registry/researcher7_prequential_width_skew_v1.json` was validated, **committed before scoring at `1cabcbe`** and frozen with SHA-256 `d99c5e1d40947d3e2c3eba5903e04081228c23c6296f7600e8de19e91e896b03`. The scorer and focused tests were committed before the sole score at `abe95d0`; four tests passed (zero-skew parity, normalization, asymmetric tails/interval quantiles, invalid inputs). Scorer requires exact SHA-matching bytes in committed Git HEAD objects. It never opens or audits other agents' model training.

Sources: frozen #53 `scored/predictions.csv.gz` SHA-256 `41dc2784d466a56ed46a03e4b52a604c6ebca05dcde7d69ff96f83de7e2a5264` from Researcher 7's previous committed result `ac17457`, and #55 selected-skew OOF predictions SHA `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` from Researcher 6 commit `92b3c69`. Both parent center/scale/label/station/fold/time keys and already-saved B/#48 CRPS agree within tolerance. Exactly **42,657** original decisions, **28** original station-folds and **814** station-dates were retained. Original e=0 on **7,405** decisions; no coefficient was changed or fitted for this experiment.

## Registered score and confidence intervals

The primary metric is threshold-survival integrated CRPS over integer 40–110°F, averaged within each station-date, dates equally within station and all eight stations equally. CIs are 4,000 paired resamples of whole station-date blocks (seed 20261103). Supplementary 7-calendar-day multi-station block CIs also remain below zero on all primary contrasts, but both resampling methods concern **previously exposed development dates**.

| Forecast | CRPS (°F) | #59 minus comparator (°F) | Paired 95% bootstrap CI (°F) |
|---|---:|---:|---:|
| Frozen B | 0.913720 | −0.040458 | [−0.051903, −0.028927] |
| #48 prequential center only | 0.901758 | — | — |
| #45 width only | 0.900116 | — | — |
| #55 B original median + skew | 0.890793 | — | — |
| **#53 prequential center + calibrated width** | **0.888662** | **−0.015400** | **[−0.024227, −0.006274]** |
| **#55 secondary prequential center + skew / B width** | **0.883676** | **−0.010414** | **[−0.013425, −0.007383]** |
| **#59 prequential center + calibrated width + skew** | **0.873262** | — | — |

Relative to #53, CRPS decreases a further **1.73%**; relative to #55's already-saved prequential-center asymmetric head it decreases **1.18%**. Both co-primary improvements exceed the frozen 0.003°F practical threshold and their station-date CIs exclude zero. Seven of eight station means improve over #53; KDEN regresses **+0.005645°F**. The original KSEA fold 3 regresses **+0.071808°F** versus #53, KDEN fold 2 **+0.061226°F**, KMSY fold 1 **+0.027967°F**, and KATL fold 2 **+0.021315°F**. Every fold remains included. Station mean and station-bootstrap safety gates pass, as does p99 decision CRPS, which is **4.88361°F**, versus #53 **4.90272°F** and #55 secondary **5.00371°F**.

The effect is concentrated in the original mid-day band: #59 minus #53 CRPS **−0.032575°F** there; morning **−0.013148°F**, late **+0.000685°F**. These are **post-score descriptive splits** and do not justify a late-day disabled-skew gate or any station-specific selection under this preregistration.

### Calibration failure and asymmetric misses

The analytical nominal central 90% interval for this two-piece logistic distribution is:

```text
lower = mu - log(19)*s*(1+e)
upper = mu + log(19)*s*(1-e)
```

The unchanged #53 symmetric center+width interval covers **90.4658%** of test outcomes, absolute error from the nominal 90% of **0.4658 percentage points**. #59 covers only **88.4614%**, absolute error **1.5386 percentage points**. Its absolute calibration error is worse by **1.0728 percentage points**, which exceeds the **1.000 point** safety ceiling specified before evaluation. That single mandatory gate fails, despite CRPS improving.

Additional per-station interval coverage: KATL **85.22%**, KAUS **89.89%**, KBOS **88.60%**, KDEN **87.86%**, KLAX **90.27%**, KMSY **86.61%**, KPHX **89.50%**, KSEA **89.47%**. Lower-bound misses are substantially more common than upper misses at KATL, KMSY and KPHX (e.g. KATL 10.73% below versus 4.05% above; KMSY 10.97% below versus 2.43% above). These are descriptive diagnostics that must **not** be used to retune skew signs or disable stations using exposed labels.

The frozen advancement rule required gains against **both** #53 and #55 secondary, >=6/8 station improvements, station/tail guards **and** central 90% calibration error degradation <=1.00 percentage point. The numerical, station and tail tests pass; **calibration fails**, so final verdict is **REJECT**. A lower CRPS does not rescue an unmet registered safety criterion.

## Reproducibility, limitations and next gate

Single original code/parameter specification and one score; all source bytes, keys, previous parent scores, probability mass normalization and zero-skew reconstruction verified. New local results `scored/predictions.csv.gz`, `scored/metrics.json`, `scored/manifest.json` bind registry/code/parent input hashes. No raw weather data, online source records, market prices, Kalshi outcomes or fills were downloaded/read; no other agent's result was independently audited or refit.

All dates are already exposed February–June 2026 ACIS proxy outcomes, with original historical forecast receipt/feature-ready assumptions and unresolved exact Kalshi source/version mapping. #48's independent chronological review and #55's separate independent scientific review remain their owners' responsibilities. No accepted raw-to-29-feature prospective event (#21) or source-bound outcomes/quotes (#11) were available for genuine future confirmation. There is **no** live model integration, no market edge or deployment approval.

**Recommendation:** preserve #59's low retrospective CRPS as a useful **shape-versus-calibration tradeoff**, reject it for advancement under its fixed protocol, and retain #53 (0.888662°F) as Researcher 7's strongest **numerically passed, cleaner-mechanism** center/width candidate. Any future skew plus calibrated width adjustment needs a genuinely new hypothesis/preregistration **and untouched future events**, rather than repeated tuning of these exposed fold outcomes.
