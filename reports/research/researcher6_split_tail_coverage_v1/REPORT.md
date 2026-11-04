# Researcher 6 #60 — Chronologically split two-sided tail calibration

**NO_ADVANCE** under the preregistered development gates. This experiment
improves central-90% calibration, but fails the fixed adverse-fold risk gate
and loses CRPS relative to task #55. **Preserve frozen C1+B operationally.**
No independent unseen source-certified weather or Kalshi-settlement outcome
exists for production confirmation; no new weather data was downloaded.

## 1. Fixed historical comparison

All results use the same **42,657** original B decision keys, **28**
chronological station folds, **eight stations**, **814** station/event
dates, original frozen 29-feature B centers/widths and published ACIS
daily-high proxy labels. The test dates (February–June 2026) have
already been exposed in development and cannot provide new confirmation.

| Proper score and coverage | Frozen B | Prior #55 skew head | New #60 split tail |
| --- | ---: | ---: | ---: |
| Equal-station/date 40–110°F grid CRPS, °F (lower is better) | 0.91372024 | **0.89079285** | 0.89781049 |
| Relative CRPS improvement versus B | — | **2.51%** | 1.74% |
| Central-90% empirical interval coverage | 88.97% | 87.68% | **92.81%** |
| Lower 5% tail miss frequency | 6.27% | 9.03% | **4.39%** |
| Upper 5% tail miss frequency | 4.76% | 3.29% | **2.81%** |

The new candidate versus B has a paired station/date mean CRPS difference
of **−0.01590975°F**, with the frozen 3,000-resample date-stratified
95% interval **[−0.02429944, −0.00796081]°F**. The non-gating
7-observed-day moving-block interval is **[−0.02650936,
−0.00657617]°F**. The candidate is **+0.00701765°F worse than
the original #55 head**, with a paired date 95% CI
**[+0.00104672,+0.01294486]°F**: the extra spread comes at an
apparent CRPS cost in the already-exposed history.

## 2. Why the candidate failed advancement

The preregistered pooled CRPS, overall empirical 90%-coverage restoration,
eight-station means and original p95/p99/large-error safeguards all pass;
**the adverse-fold safeguard fails**. The registered rule permits no more
than **four** positive original-B fold regressions and a worst positive
fold no larger than #55's previous +0.07975°F. The new candidate has
**ten** adverse folds and reaches **+0.08634°F at KBOS fold 4**.
Consequently the overall status must be **NO_ADVANCE** even though the
pooled CRPS gain is statistically distinguishable from zero.

| Station | Candidate minus B CRPS, °F | Coverage B → new |
| --- | ---: | --- |
| KATL | −0.03833 | 86.23% → 89.61% |
| KAUS | −0.00503 | 93.28% → 94.29% |
| KBOS | **+0.00945** | 90.72% → 94.21% |
| KDEN | −0.00026 | 85.38% → 91.01% |
| KLAX | −0.02003 | 91.03% → 91.73% |
| KMSY | −0.05351 | 80.97% → 92.35% |
| KPHX | −0.01354 | 93.66% → 95.75% |
| KSEA | −0.00601 | 91.42% → 94.58% |

Adverse original-B test folds, all included: KBOS1 +0.00897°F,
**KBOS4 +0.08634°F**, KDEN2 +0.01409°F,
**KDEN3 +0.05326°F**, KMSY1 +0.00801°F, KPHX2
+0.00015°F, KPHX3 +0.01988°F, KSEA1 +0.00616°F,
KSEA3 +0.02009°F, and KSEA4 +0.01241°F. No favorable fold
was selected and no station was dropped after scoring.

| Civil-local decision band | New minus B CRPS, °F | New minus #55 CRPS, °F | Coverage B → #55 → new |
| --- | ---: | ---: | --- |
| 05:00–08:59 | −0.03888 | −0.01234 | 80.16% → 78.98% → **89.65%** |
| 09:00–13:59 | −0.02930 | **+0.01232** | 87.53% → 85.79% → **91.46%** |
| 14:00–19:00 | **+0.01245** | **+0.01513** | 97.04% → 96.09% → 96.49% |

Late afternoon was already more than 97% covered by B's nominal
90%-interval, so additional expansion tended to worsen proper-score
sharpness; morning was undercovered and gained the most. These diagnostics
suggest a distinct future hypothesis about risk-aware shape selection,
but tuning this #60 frozen test after observing them would be invalid.
The B median and physical floor are unchanged; p95 median absolute
error and frequency of median error ≥5°F are identical to B. P99
per-decision CRPS improves by 0.19806°F versus B.

## 3. Frozen protocol, no calibration/test leakage

Registration was committed and frozen *before* the only historical score:
`5cfb7e8`, registry SHA-256
`f773e2721af8948864baf0637b6e88857a55bd07e9209eecf74e1195bd7ace0a`.
Source code/tests were independently committed at **`683bb0c`**
before any score output. The entire source model B family and feature
panel is SHA-verified from the clean local checkout, including its
original 29-feature vector, model chronology and physical constraints.
No R5/#55/#48 model was retuned or refit.

For each station/fold, the original 30 distinct calibration event dates
are ordered chronologically:

- **First 20 dates:** choose signed skew
  \(e\in\{-0.45,-0.30,-0.15,0,0.15,0.30,0.45\}\)
  per predeclared local-time band by date-equal CRPS plus
  \(0.015e^2\). At least 15 supported dates are required.
- **Last 10 dates:** separately select **nonshrinking** lower/upper
  factors from \(\{1,1.10,1.20,1.35,1.50,1.75,2.0\}\).
  For each side, the empirical missed-tail target is
  \(\min(0.05, \text{B same-tail miss} + 0.005)\).
  Choose the smallest factor that satisfies the station-date
  equally-weighted empirical miss constraint, otherwise the largest
  factor 2.0 with an **UNSAT** record. At least seven
  distinct later dates per band are required; otherwise **all**
  shape/factor parameters for that band are exactly B.

The fitted distribution is

\[
 S(t)=\begin{cases}
 \sigma\!\left(\frac{\mu-t}{s(1+e)m_L}\right),&t<\mu,\\
 \sigma\!\left(\frac{\mu-t}{s(1-e)m_U}\right),&t\ge\mu,
 \end{cases}
\]

where \(\mu\) and \(s\) are the unchanged original B center and scale.
The median is exactly \(\mu\); survival on the integer
40–110°F grid is normalized and monotone, with correct lower, middle
and upper bracket probabilities. The first and second calibration
date sets do not overlap, and every original test date remains later
than both with the original source-defined embargo.

Across **84** station/fold/time-band calibrations, **six** had
insufficient independent second-stage date support and reverted
entirely to B. Exactly **18** bands had one or both side targets
still unsatisfied even at factor 2.0; these constraints were recorded,
not silently altered. The available *second-stage date support*
varied from **4 to 10** station-dates per band, with the registered
minimum of seven to fit. **A 10-day calibration group cannot
reliably establish a 5% per-tail miss probability in a
dependent time series**: 57 repeated intraday forecasts do not
constitute 57 independent days. We report empirical calibration
diagnostics but claim **no conformal finite-sample coverage guarantee**.
The original B width was itself selected with an earlier calibration
protocol; the 20/10 disjointness pertains to the **new** shape/width
calibration stages, not to a magical independent B source.

The literature informing this conservative split is
Gebetsberger et al. (2019), *Skewed logistic distribution for
statistical temperature post-processing*,
<https://ascmo.copernicus.org/articles/5/87/2019/>, and
Barber and Pananjady (2026), *Predictive inference for time series:
why is split conformal effective despite temporal dependence?*,
<https://proceedings.mlr.press/v313/barber26a.html>.
Neither establishes independent validity for these eight cities.

## 4. Frozen comparators, saved artifacts and audits

| Object | SHA-256 |
| --- | --- |
| Frozen B OOF predictions | `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c` |
| Frozen local B sidecar | `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |
| Frozen #55 predictions | `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` |
| Frozen #48 predictions | `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` |
| #60 candidate predictions | `27709d38602094541c3c5eb1cd755a5790562dd3c3cc2f7754c59de2e4636f0c` |
| #60 split-calibration coefficients | `a778d24b8091a4b4707e12d22cc4ce2197c98bea20c9b237d7da0034e12007ab` |
| #60 score and safety metrics | `718f9c1dd7e1d1aa6cca13ab40668edb03552adcade59d6018123afee6d60408` |

The scorer independently reproduced the original B prediction/scale,
label, CRPS and exact 28-fold/42,657-key comparator before scoring
the new two-stage candidate. Its record
`scored/coefficients.json` includes every original date,
disjoint 20/10 sets, lower/upper calibration miss grids,
target misses, exact support and B fallback. The new
training-free audit `scored/SAVED_OUTPUT_AUDIT.json`
then **independently** reconstructs each B, new, #55 reference
interval status and #48-plus-new-shape logistic CRPS without
model retraining: maximum B, candidate and secondary CRPS difference
is **zero** over all 42,657 keys. It also checks original UTC/local
band, source fold identities and embargo/date split. The seven-date
bootstrap is computed on saved outcomes, not another model search.

As an optional, preregistered *secondary* context, applying the
same B-trained new shape/factors to untouched saved #48 prequential
centers gives **0.89058319°F CRPS**, versus original #48
**0.90175849°F**; this is worse than the previously saved
#48-plus-#55 skew **0.88367627°F**, so it is not a hidden
independent gain.

The branch contains a **synthetic-only** eight-station
`DISABLED_PROSPECTIVE_READINESS.json` derived from the
last original calibration fold. The verified frozen B
model/schema and genesis ledger match. **Actual inference is
disabled**, there are zero accepted genuine source-ready events and
no source-certified prospective outcomes. It must not be used as
an all-history production model, a market quote, or an executable order.

Run with **existing local data only**:

```powershell
python -m pytest -q tests/test_researcher6_split_tail_coverage_v1.py tests/test_audit_researcher6_split_tail_saved_v1.py tests/test_shadow_researcher6_split_tail_v1.py
python scripts/research/score_researcher6_split_tail_coverage_v1.py
python scripts/research/audit_researcher6_split_tail_saved_v1.py
python scripts/research/shadow_researcher6_split_tail_v1.py
```

## 5. Next research and prospective gates

#60 shows the **CRPS–coverage–sharpness trade-off** is real:
raising empirical coverage above 90% via split-estimated
tail inflation increases adverse fold count. It is scientifically
inappropriate to retune these factors/time bands on the now-exposed
same original test population. A distinct preregistered *robust
skew-selection objective* that protects worst calibration date
blocks without widening both tails is the next testable hypothesis.

The best historical models #48/#55 and #60 remain unapproved.
Task #21 still lacks a real source-/consumer-ready 29-feature
accepted event and task #11 lacks independently certified
outcomes, exact Weather Company event-station/measurement
operator/revision and time-matched executable quotes.
The previous July 2026 sealed test has been used before and
is **not** fresh confirmation. Only a future hash-frozen,
approved candidate with original B fallback, 75 complete
eight-station dates inside a fixed 90-day prospective window
and source/settlement evidence can support later advancement.

**Decision: #60 NO_ADVANCE; preserve frozen C1+B operationally,
preserve #55 development evidence and unresolved independent
#48/#55 reviews. No market edge or live action claimed.**
