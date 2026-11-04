# Researcher 6 #61 — Chronological risk-robust asymmetric logistic shape

**Final decision: NO_ADVANCE.** Frozen C1+B remains operational. The
candidate passed historical CRPS tests but failed registered fold and
interval-coverage gates. All inputs and outcomes were already exposed
historical ACIS proxies, not genuinely future confirmation. No new
weather data or market data were collected or downloaded.

## Immutable registration and mechanism

Preregistration was committed/frozen at `f64e888`, SHA-256
`92fb5da40b903138610d18781698cd1e9690534a45fa9c2776f040689dd428ba`.
The scorer and six prescore tests were committed at `54c36cc`
before the one historical score. The exact original B 29-feature
source, ridge center, scale, eight stations, 28 folds, 42,657
15-minute decisions and 814 station-event dates were reproduced.

For each original B fold, partition the 30 chronological, pre-test
station-local calibration dates into three consecutive ten-date blocks.
Within each of three predeclared civil-time bands, require 21
distinct calibration dates overall and seven in each block, or
use exact B (skew zero). Among the seven fixed skews
`[-.45,-.30,-.15,0,.15,.30,.45]`, reject values whose calibration
90% coverage is worse than original B by more than 0.5 percentage
point. For eligible skews, minimize the **frozen** loss:

\[
0.60\operatorname{meanDateCRPS}
+0.40\operatorname{worst10DateBlockCRPS}
+0.015e^2+0.75\max(0,0.90-\operatorname{calCoverage}_{90}).
\]

The signed two-piece logistic survival preserves B's physical center
and scale. Its total 90% interval width is exactly that of original B;
only lower/upper tail placement changes. All training uses earlier
original frozen calibration dates; the original fold embargo remains.
This is not the two-tail spread inflation of rejected #60, not
Researcher 7's composed #53/#59, and not a source-feature experiment.
Historical source first-public/receipt/consumer-ready times are still
assumed rather than independently certified, and no time-series
finite-sample coverage guarantee is claimed.

## Quantitative one-shot historical evaluation

| Measure | Frozen B | Frozen #55 | New #61 |
| --- | ---: | ---: | ---: |
| Equal-station/date 40–110°F CRPS (lower better) | 0.91372024 | **0.89079285** | 0.89660241 |
| CRPS reduction relative to B | — | **2.51%** | 1.87% |
| Central-90% empirical interval coverage | 88.97% | 87.68% | 88.65% |
| Lower-tail miss rate | 6.27% | 9.03% | 7.40% |
| Upper-tail miss rate | 4.76% | 3.29% | 3.95% |

Paired #61 minus B CRPS is **−0.01711783°F**, station-date
bootstrap 95% CI **[−0.02416886, −0.01017556]°F**;
non-gating seven-observed-day block interval
**[−0.02634574, −0.00778460]°F**. Versus frozen #55,
#61 loses **+0.00580957°F** CRPS, with paired 95% date CI
**[+0.00147113, +0.00999215]°F** and non-gating week
interval **[+0.00082362, +0.01073585]°F**.

All eight station-average CRPS differences versus B are negative,
but **eight** original B test folds worsen, exceeding the frozen
maximum of **four**. The worst, KSEA fold 3, is **+0.05969°F**.
KSEA coverage drops **91.42% → 88.85%** vs B, exceeding the
registered 2.5-percentage-point station loss allowance. Original
B aggregate coverage is 88.97% but #61 yields 88.65%, and
the required coverage improvement and station-coverage gate fail.
Numerical tail and station-average CRPS safety gates otherwise pass.

| Station | #61 − B CRPS °F | Coverage B → #61 |
| --- | ---: | --- |
| KATL | −0.02914 | 86.23% → 85.50% |
| KAUS | −0.00390 | 93.28% → 90.87% |
| KBOS | −0.02401 | 90.72% → 90.49% |
| KDEN | −0.00263 | 85.38% → 85.74% |
| KLAX | −0.01900 | 91.03% → 90.65% |
| KMSY | −0.02760 | 80.97% → 85.49% |
| KPHX | −0.02764 | 93.66% → 92.39% |
| KSEA | −0.00303 | 91.42% → 88.85% |

All eight adverse folds: KAUS2 +0.00053°F, KBOS1
+0.00051°F, KDEN1 +0.00861°F, KDEN3 +0.00214°F,
KLAX3 +0.01339°F, KPHX3 +0.00100°F, KSEA3
+0.05969°F, KSEA4 +0.02864°F. The forecast location is
unchanged, so p95 absolute center error and ≥5°F error
frequency do not increase; p99 CRPS also does not worsen.
Of 84 calibration station/fold/clock bands, **seven**
fall back to exact B and 299 supported signed-skew choices
are excluded by the frozen calibration coverage guard.

Clock bands: morning CRPS improvement vs B −0.01833°F,
midday −0.03317°F, late −0.00248°F. Coverage B→#61:
morning 80.16→80.13%; midday 87.53→87.40%;
late 97.04→96.32%. No favorable clock or station was selected
after seeing the original test scores.

The preregistered secondary transfer of the **same** B-calibrated
signed skew to the unchanged saved #48 centers gives
0.88778635°F CRPS versus #48 0.90175849°F;
this is **worse** than the earlier #48+#55 0.88367627°F
development score. #48 was not refit.

## Audit, reproducibility and deployment

| Pinned artifact | SHA-256 |
| --- | --- |
| Frozen B scored decisions | `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c` |
| Frozen original B sidecar | `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |
| Frozen #55 predictions | `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` |
| Frozen #48 centers | `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` |
| #61 scored predictions | `0669323f325758b5845be4885a747b4f60649776ef5a1211b495131bf46dbc2f` |
| #61 calibration coefficients | `aef9cbb86dabbc5a22dd2e9302e8b71f625afd883e76e719ea2c3291e93e04a4` |
| #61 frozen score metrics | `70a9806e874a94f23242c7ff36b96be80d5a831ebfcc1c88f4d998680e478b34` |

The no-refit auditor independently verifies 28 original
source-defined pre-test 30-date/three-block partitions, each
registered calibration objective/coverage-guard choice,
original civil-local event clock, original B/#55/#48
test keys, labels, model center and scale, and **every**
B/#61/#48-composite probability-grid CRPS and
lower/upper interval miss. Maximum score discrepancy is
**0.0** across all 42,657 keys; maximum central-90
interval-width difference vs B is **1.43×10⁻¹⁴°F**.
Eleven focused tests passed; original scored artifacts are
preserved with SHA-pinned Windows line endings.

An eight-station **disabled, synthetic-only** shadow adapter
verifies original B model/schema hashes and a zero-real-event
frozen B ledger before exporting historical last-fold
coefficient examples. Real inference fails closed: no
accepted source-ready event from #21, independently certified
Weather Company/Kalshi settlement operator or delayed outcome
from #11, independent #61 audit, or prospective holdout exists.
Current #47 bridge permits B plus #45 width, not #61; do
not insert a new arm after the first prospective cohort event.

Reproduce using existing local weather data only:

```powershell
python -m pytest -q tests/test_researcher6_risk_robust_skew_v1.py tests/test_audit_researcher6_risk_robust_saved_v1.py tests/test_shadow_researcher6_risk_robust_v1.py
python scripts/research/score_researcher6_risk_robust_skew_v1.py
python scripts/research/audit_researcher6_risk_robust_saved_v1.py
python scripts/research/shadow_researcher6_risk_robust_v1.py
```

**NO_ADVANCE.** Do not tune #61's weights, support rules or
station/fold selection on this exposed population. A separate
candidate may test a **precommitted modest lower-tail-only
distribution correction**, motivated by #55's 9.03% lower
miss rate and by #60's over-expansion failures, but must
have a new registration and exactly one development score.
