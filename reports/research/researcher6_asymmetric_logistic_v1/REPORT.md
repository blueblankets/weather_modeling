# Researcher 6 task #55 — asymmetric logistic tails for daily-high probabilities

**Verdict: preregistered historical development gate PASSED; model is NOT independently validated, production-approved or a demonstrated trading edge. C1+B remains unchanged.**

## Motivation and distinct scope

The frozen full-history C1+B 29-feature system returns a symmetric logistic
temperature distribution centered at its fitted station/date/time-specific
forecast location, with one fixed fold-specific scale. Recent independently
reproduced research #48 improved centers by 1.31% CRPS on *exposed* historical
predictions; Researcher 4 #45 improved symmetric width by 1.49%. Neither
directly represents the possibility that upper and lower temperature errors
have different tails. Skewed temperature postprocessing is a published
meteorological mechanism (Gebetsberger et al., 2019, DOI
10.5194/ascmo-5-87-2019); it is **not** prior evidence of improvement at these
airports. The earlier task #15 attempted adaptive integer-residual shape on
a different C1 comparator but ended NO_SCORE; broader earlier discrete-head
studies did fail. This is a **separate**, seven-parameter-grid, two-piece
*continuous logistic* B-distribution ablation, not a redo of Researcher 7's
#53 B-center-plus-width or #54 B-plus-five-minute trajectory experiments.

The only operational inputs are the same existing C1+B center and scale,
station ID, and civil-local decision clock; **no new weather features, data,
collector requests, or market prices** were added.

## Main quantitative result — one registered comparison

| Measure | Frozen symmetric B | Asymmetric B |
| --- | ---: | ---: |
| Equal-station/date proper grid CRPS, °F | 0.91372024 | **0.89079285** |
| Candidate minus B, °F | — | **−0.02292740** |
| Relative CRPS reduction | — | **2.51%** |
| Paired station/date 95% bootstrap CI for difference, °F | — | **[−0.03174782, −0.01414796]** |
| Non-gating seven-observed-date block bootstrap CI, °F | — | **[−0.03343191, −0.01185582]** |
| Stations improving on aggregate point estimate | — | **8 of 8** |
| Overall central 90% prediction interval empirical coverage | **88.97%** | 87.68% |
| 99th percentile of per-decision CRPS, candidate minus B | — | −0.03197°F |

The population is the **exact frozen 42,657** B OOF prediction keys,
**28 original station folds**, **814 station/event dates**, eight airports,
and 2026-02-03 through 2026-06-29 ACIS daily-high proxy labels. No
post hoc city/clock/label filtering occurred. All eight station means improve,
station safety gates pass, and there is no p95 location error or ≥5°F
location error rate change, because the center is *exactly* B. The
registered tail p99 CRPS limit also passes.

**Important calibration regression:** Empirical coverage of the *central
90%* interval drops 1.29 percentage points, from 88.97% to 87.68%,
despite better integrated CRPS. The preregistered #55 mechanical advancement
gate did not require improved interval coverage, but this is a serious
future-confirmation/monitoring concern. We do **not** claim improved
calibration in all senses, improved contract payout probabilities, or an
authorized production upgrade.

### Station-level effects

| Station | Station-dates | Asymmetric minus B CRPS, °F | Date-bootstrap CI excludes 0? |
| --- | ---: | ---: | --- |
| KATL | 90 | −0.034329 | Yes |
| KAUS | 60 | −0.012723 | No |
| KBOS | 120 | −0.029674 | Yes |
| KDEN | 120 | −0.001917 | No |
| KLAX | 124 | −0.039039 | Yes |
| KMSY | 90 | −0.031766 | Yes |
| KPHX | 90 | −0.026901 | Yes |
| KSEA | 120 | −0.007071 | No |

Across the 28 original source-defined test folds, **22 improve, 4 worsen,
and 2 are unchanged** (zero selected skew). The largest adverse folds:
KSEA fold 3 **+0.07975°F**, KDEN fold 2 **+0.04313°F**, KMSY fold 1
**+0.02813°F**, and KSEA fold 4 **+0.01220°F**. None justifies selecting
only a favorable station/date after seeing the results. Station aggregate
safety still passes.

| Civil-local decision band | Decisions | Asymmetric minus B CRPS, °F | Empirical central 90% coverage B → candidate |
| --- | ---: | ---: | --- |
| 05:00–08:59 | 11,922 | −0.026539 | 80.16% → 78.98% |
| 09:00–13:59 | 15,020 | −0.041612 | 87.53% → 85.79% |
| 14:00–19:00 | 15,715 | −0.002675 | 97.04% → 96.09% |

The main gain is during the morning/midday bands; late-day gains are small.
Midday and morning undercoverage worsens. These are diagnostic, not
additional modeled or deployment-selected clock regimes.

## Registered mechanism and chronological safeguards

For an original B median/location \(\mu\), fixed original B logistic scale
\(s\), integer threshold \(t\), and signed skew \(e\):

\[
S(t)=
\begin{cases}
\sigma((\mu-t)/(s(1+e))), & t<\mu \\
\sigma((\mu-t)/(s(1-e))), & t\ge\mu.
\end{cases}
\]

This is a coherent continuous, monotone logistic survival function, equal
to 0.5 at the original median and exactly the original B distribution at
\(e=0\). Positive \(e\) broadens the lower tail while narrowing the upper,
and negative \(e\) does the opposite. The candidate never changes B's
ridge, physical minimum/floor, source imputation, scale or integer contract
mapping. Threshold probabilities use the existing correct bracket formulas
\(1-S(c)\), \(S(f)-S(c+1)\), and \(S(f+1)\).

For each of the **28 original folds**, select the signed skew separately for
the same station and three fixed local clock bands (05–09, 09–14, 14–19:01).
Use **only that fold's original 30 pre-test calibration station-dates**;
minimum support is 21 dates per band, otherwise select \(e=0\).
Select from the **single frozen grid**
\(\{-0.45,-0.30,-0.15,0,0.15,0.30,0.45\}\), minimizing
the *equally weighted calibration-date* CRPS plus \(0.015e^2\), with
predeclared deterministic tie-break. No test date, label, result,
concurrent market quote, external source, or future weather input contributes
to coefficient selection.

Pre-score registration was committed at **`6616ad5`**, SHA-256
`ccf32dda1c529112d5f9933267d8ea126445f38f78ae8fe9104600bdcb0162c6`.
The implementation/tests were committed at **`db7d353`** before one
new development score. The existing clean-source proof reconstructs all
28 original B folds/42,657 comparator locations, scales, labels, and CRPS.
Calibration/test dates have the original embargo and never overlap. The
original B feature availability assumptions remain **unproved source
receipt/consumer-ready facts**, not newly certified by this experiment.

## Secondary, preregistered no-refit #48 center interaction

The same signed skew chosen on **B's** original pre-test calibration dates
was applied to the SHA-pinned **saved #48 location** on every identical test
key. No #48 booster was retrained, no new skew was selected for the #48
center, and no post-hoc composition coefficients were searched.

| Saved-prediction comparison | CRPS, °F |
| --- | ---: |
| Frozen C1+B | 0.91372024 |
| Frozen #48 protocol-compliant OOF center | 0.90175849 |
| B + new asymmetric head (primary) | **0.89079285** |
| #48 center + same B-calibrated asymmetric head (secondary) | **0.88367627** |

The exploratory paired #48 improvement is **−0.01808222°F** with a
non-gating seven-observed-day moving-block interval
**[−0.02844216, −0.00713248]**. Seven of eight station means improve
relative to #48; **KDEN regresses +0.001496°F**. Saved #48's central
90% coverage drops from **89.25% to 87.42%** in the combined secondary
arm, while its p99 CRPS improves slightly (−0.00570°F). This is not a
registered primary advancement criterion, prospective confirmation, or
acceptance of a combined production architecture.

## Saved-object identity and audit

| Object | Frozen SHA-256 |
| --- | --- |
| Original C1+B B predictions | `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c` |
| Original B local sidecar | `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |
| #48 saved candidate predictions | `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` |
| #55 scored predictions | `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` |
| #55 fold/calibration coefficients | `922f939dada8597474579a8fa3e00801fc63c152b75e367379f5459c1de1ed9b` |
| #55 scored metrics | `6eda422e7110984aeb04591e31320ef84b1b2b4143f6b26d6887e9fa199eac7a` |

The owner-written, **training-free** saved-output auditor independently
reconstructs the asymmetric and original logistic CRPS for **every single
row**, including secondary #48 plus the unchanged skew state, and compares
test/station/fold keys and original labels against both frozen reference
archives. Maximum CRPS reconstruction error was **0.0**. It checks all 28
calibration/test chronologies, seven-point selected-skew membership,
source hashes, and 814 station-dates. The non-gating seven-observed-day
bootstrap uses stored score deltas only; it is not another model fit.
This arithmetic audit is **not** a substitute for a separate model/source
independent reviewer.

Reproduce from the isolated branch using existing local data:

```powershell
python -m pytest -q tests/test_researcher6_asymmetric_logistic_v1.py tests/test_shadow_researcher6_asymmetric_v1.py
python scripts/research/score_researcher6_asymmetric_logistic_v1.py
python scripts/research/audit_researcher6_asymmetric_saved_v1.py
python scripts/research/shadow_researcher6_asymmetric_v1.py
```

## Prospective interface and unresolved gates

`scripts/research/shadow_researcher6_asymmetric_v1.py` exports eight
last-calibration-fold station/skew states and validates their B model/schema
and coefficient hashes. This is **a disabled research-only state**, NOT
approved live inference or evidence that a production-matched full-history
candidate was independently frozen. Its pure synthetic diagnostic
transformation verifies probability monotonicity, three clock bands and
source cycle/receipt/feature-ready/consumer-ready chronology. Real events
are categorically rejected. Existing original frozen C1+B has **zero
source-certified accepted events**; task #21 must first provide a real
raw-to-29-feature, decision-time-certified event and task #11 must provide
separately source-bound original outcome/settlement/quote artifacts.

No genuinely untouched future station-dates exist in this scorer. July
2026's earlier sealed slice has already been consumed in other studies
and cannot be reused as independent confirmation. Exact first-public
weather source availability, Kalshi's actual Weather Company station/
climate-day/revision operator, and executable historical quotes/fills
are not resolved by an ACIS-proxy survival-CRPS score. The future
test must preserve pre-outcome paired baseline/candidate predictions
and cover **75 complete dates with all eight stations within a
prospective 90-day window**, with no post-hoc date or station choice.
Independent model/availability audit and calibrated interval coverage
monitoring are mandatory. Do not merge to main, replace B, auto-promote,
or trade based on this retrospective result.

**Decision:** preserve frozen B as operational baseline; task #55 is a
promising, distinctly preregistered *development-scored* distribution
candidate that requires independent review and fresh chronological
evidence. Coverage regression and adverse station-folds must accompany
any onward comparison, not be hidden behind pooled CRPS.
