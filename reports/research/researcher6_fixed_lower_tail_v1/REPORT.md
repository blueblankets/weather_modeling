# Researcher 6 task #65 — Frozen, modest lower-tail-only logistic dressing

**Development verdict: NO_ADVANCE.** The candidate improves the original
C1+B proper CRPS and materially restores #55's central-90% interval
coverage, but loses CRPS to #55 and fails the preregistered original
fold-safety gate. No model is promoted; frozen C1+B remains operational.
All results below reuse the already-exposed historical ACIS proxy. There
are still zero independently source-certified new forecasts/outcomes
and **no demonstrated Kalshi settlement or trading edge**.

## Evidence-driven, distinct mechanism

The original #55 median-preserving asymmetric logistic shape reduced
C1+B CRPS 2.51% but had **9.03% lower-tail misses** (against a nominal 5%),
versus 6.27% for original B, while only **3.29%** of outcomes missed its
upper tail. The separate #60 experiment used sparse ten-date
per-station/clock calibration to widen *both* tails and restored
coverage, but worsened CRPS and ten original folds; #61 used a
worst-ten-date risk/coverage-guarded *skew selection* and failed its
fold/coverage gates. Those are distinct negative findings, not
independent holdouts.

**Task #65 is instead a no-fit one-sided adjustment of the original
SHA-pinned #55 distribution.** If and only if the already-frozen #55
signed skew \(e\) is **negative**, multiply the logistic lower-side
spread by **exactly 1.20**, retaining #55's upper side. For
nonnegative \(e\), the entire original #55 distribution is bitwise
unchanged, including original \(e=0\) B fallback. Keep the original
B median/location \(\mu\), original B logistic scale \(s\),
decision keys, 29 source features and original fold boundaries:

\[
S(t)=
\begin{cases}
\sigma\!\left(\dfrac{\mu-t}{s(1+e)m_L}\right),&t<\mu,\\
\sigma\!\left(\dfrac{\mu-t}{s(1-e)}\right),&t\ge\mu,
\end{cases}
\quad
m_L=\begin{cases}
1.20,& e<0,\\
1.00,& e\ge0.
\end{cases}
\]

The multiplier is **fixed by preregistration, not learned from any
date, station or test label**. There is no new feature engineering
or training. The original #55 signed skew is read, byte-for-byte,
from its original **30 pre-test calibration station-dates** per
original B fold with original train/cal/test chronology and source
embargo checks. The new correction adds no post-decision input or
settlement leakage, but it **does not prove** the original B weather
forecast was actually first publicly available/received/parsed/ready
at its retrospective nominal timestamp.

Pre-score registration: **`447cd75`**,
SHA-256 `2486c4bffe5cb74c56efe177fa5d5133a82af459b36a7d24e8331d9853564898`.
Complete fixed scorer and six prescore tests were committed at
**`a93fa2d`** before **exactly one** development score.
The literature motivating the calibration/sharpness distinction,
*not* this specific fixed multiplier, is Gebetsberger et al.
(2019) <https://ascmo.copernicus.org/articles/5/87/2019/>
and Gneiting, Balabdaoui and Raftery (2007)
<https://academic.oup.com/jrsssb/article/69/2/243/7109375>.

## Complete all-key quantitative results

All arms are compared on **42,657 exact frozen B decisions**,
**28 original source folds**, **eight stations**, and **814**
station-event dates during February–June 2026. Equal-station/date
grid CRPS uses 40–110°F inclusive, preserving all originally
missing-feature cases. Neither the original B nor #55 was refit.

| Exposed historical method | Equal-station/date CRPS, °F | Central-90% empirical coverage |
| --- | ---: | ---: |
| Frozen original C1+B B | 0.91372024 | 88.97% |
| Frozen #55 asymmetric logistic | **0.89079285** | 87.68% |
| #60 two-tail 20/10 recalibration (**rejected**) | 0.89781049 | 92.81% |
| #61 worst-block risk skew (**rejected**) | 0.89660241 | 88.65% |
| **New #65 fixed one-sided lower tail** | **0.89359335** | **89.58%** |

The #65 candidate minus frozen B difference is **−0.02012690°F**
(**2.20% CRPS improvement**) with paired 3,000 station/date-bootstrap
95% CI **[−0.02789133, −0.01270966]°F** and non-gating
seven-observed-day moving-block interval
**[−0.02910236, −0.01073116]°F**.
But the primary comparison against the **previously frozen #55**
is **+0.00280050°F worse**, with 95% station/date interval
**[+0.00092933, +0.00451082]°F** and independent saved-score
7-day sensitivity interval **[+0.00048352,+0.00490366]°F**.
The signed intervals both indicate CRPS loss relative to #55.

| Interval diagnostic | Original B | Frozen #55 | New #65 |
| --- | ---: | ---: | ---: |
| Central-90% interval empirical coverage | 88.97% | 87.68% | **89.58%** |
| Lower 5% tail miss frequency | 6.27% | 9.03% | **7.13%** |
| Upper 5% tail miss frequency | 4.76% | 3.29% | **3.29% (exactly unchanged)** |

The deterministic correction changed **26,873** original
negative-skew decisions; **15,784** nonnegative-skew decisions
remain exactly #55. It improved central-90% coverage by
1.90 percentage points compared with #55 and by 0.60pp
compared with original B. The lower miss rate improved
by **1.90pp** relative to #55; its upper miss rate is
mathematically identical, not merely similar. Median
error, median p95 absolute error and ≥5°F median-error
frequency are unchanged from B. Candidate p99 CRPS
does not worsen versus B.

### Supplementary label-free activation and bracket-mass diagnostic

Following Researcher 3's board request, an additional
**postscore purely descriptive** script
`scripts/research/describe_researcher6_fixed_tail_mass_v1.py`
reads only SHA-frozen forecast centers/scales/signed skews
and fixed multipliers, with **no label or CRPS access**.
It reports original #55→#65 and original B→#65
mass changes over a generic **72-bucket integer-temperature
lattice**: below 40°F, bins [40,41) through [109,110),
and at least 110°F. This is NOT a Kalshi settlement-rule
or quoted market bracket reconstruction. Each distribution
has total probability one, and original B median change
is mathematically exactly zero.

Of 42,657 original decisions, **26,873 (63.00%)**
activate e<0 lower-tail dressing. Average total-variation
distance of the 72-bin mass distribution to #55 is
**0.02352** (maximum **0.04072**); relative to
original symmetric B, **0.08585** on average
(maximum **0.20918**). These measure a nontrivial
redistribution of integer-temperature event mass
despite unchanged continuous median/upper-side
tail probabilities. They do not measure new forecast
skill or trading edge.

| Station | Changed rows | Share active | Mean mass TV #55→#65 |
| --- | ---: | ---: | ---: |
| KATL | 3,920 | 78.94% | 0.0300 |
| KAUS | 2,488 | 81.12% | 0.0314 |
| KBOS | 5,578 | 91.79% | 0.0334 |
| KDEN | 1,545 | 23.82% | 0.0087 |
| KLAX | 3,281 | 48.00% | 0.0181 |
| KMSY | 961 | 21.00% | 0.0080 |
| KPHX | 3,833 | 88.62% | 0.0327 |
| KSEA | 5,267 | 83.27% | 0.0311 |

The complete **24 station-by-civil-time-band records**
and the exact scored-prediction SHA are in
`SHAPE_MASS_DIAGNOSTICS.json` (SHA-256
`ee0e5c21f781df9bfb0ab900241c3b4af579bc009ac2d040af11e09fb9a13e28`).
This file was calculated *after* the registered result
and cannot be used for a new activation gate or
new candidate selection on exposed labels.

### Station and fold regressions (not discarded)

| Station | #65 minus B CRPS, °F | #65 minus #55 CRPS, °F | 90% coverage B → #65 |
| --- | ---: | ---: | --- |
| KATL | −0.03025 | +0.00408 | 86.23% → 86.53% |
| KAUS | −0.01150 | +0.00122 | 93.28% → 92.14% |
| KBOS | −0.02150 | +0.00817 | 90.72% → 90.92% |
| KDEN | −0.00527 | **−0.00335** | 85.38% → 86.48% |
| KLAX | −0.03197 | +0.00707 | 91.03% → 91.91% |
| KMSY | −0.03675 | **−0.00498** | 80.97% → 86.63% |
| KPHX | −0.02208 | +0.00482 | 93.66% → 92.58% |
| KSEA | −0.00170 | +0.00537 | 91.42% → 90.20% |

All **eight** stations improve CRPS relative to original B,
but **six of eight** lose CRPS relative to original #55.
There are **five adverse original B source folds**, versus the
frozen maximum of **four**: KATL fold2 +0.00349°F,
KDEN fold2 +0.03055°F, KMSY fold1 +0.01318°F,
KSEA fold3 +0.06480°F, KSEA fold4 +0.02121°F.
The worst positive fold remains below the registered
max +0.07975°F, but the adverse **count** fails.
No source fold, city, clock band or test row was dropped.

| Civil-local time | #65 minus B CRPS | #65 minus #55 CRPS | Coverage #55 → #65 |
| --- | ---: | ---: | --- |
| Morning | −0.02949°F | **−0.00295°F** | 78.98% → 81.88% |
| Midday | −0.03794°F | **+0.00367°F** | 85.79% → 88.11% |
| Late | **+0.00404°F** | **+0.00672°F** | 96.09% → 96.82% |

The negative-skew lower-tail fix benefited the already
undercovered morning but worsened late-day sharpness
even though original #55 late-day coverage was already
96.09%. These observations are **postscore diagnostics,
not authorization to add a late-day gate**.

The registered coverage and original B station/tail
safeguards **pass**. The registered skill (strict gain
over #55) and number of adverse original B folds
**fail**. The overall outcome is therefore unambiguously
**NO_ADVANCE**, not a production-worthy or independent
candidate.

The preregistered no-refit secondary same-shape
transfer to saved #48 center gives **0.88603007°F CRPS**,
compared with #48 original 0.90175849°F. This is
also **worse** than the earlier #48+#55 combination
0.88367627°F; it does not supply independent confirmation.

## Artifact identity, independent saved-output validation and source gates

| Immutable object | SHA-256 |
| --- | --- |
| Original frozen B test predictions | `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c` |
| Original B sidecar | `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375` |
| Original #55 scored predictions | `88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46` |
| Original #55 fitted calibration coefficients | `922f939dada8597474579a8fa3e00801fc63c152b75e367379f5459c1de1ed9b` |
| Original #48 prequential centers | `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` |
| Archived #60 original predictions | `27709d38602094541c3c5eb1cd755a5790562dd3c3cc2f7754c59de2e4636f0c` |
| Archived #61 original predictions | `0669323f325758b5845be4885a747b4f60649776ef5a1211b495131bf46dbc2f` |
| New #65 all-key scored probabilities/CRPS rows | `3257af96c7748227bfbbabb255733ecd59d4fe9ef6ffa3969f5bd584f46ca6e4` |
| New #65 scored metrics | `f372cd88020189db85760ee3c7eb2b31269c2dc435a6828f43bc5817f395f83e` |

The new training-free auditor independently verifies all
**42,657** exact B/#55/#48/#60/#61 keys and original
labels, original B center/scale, per-station/fold
#55 signed skew from original earlier calibration
dates, local clock bands, original test-day chronology,
the fixed multiplier, each of the original B/#55/new
and #48-plus-new CRPS scores and original/new lower and
upper empirical miss indicators. The maximum
absolute reconstruction error is **0.0** for all four
score arms. It verifies that every upper-tail miss
indicator matches #55 and every e≥0 score is
identical to #55. One saved-only, non-gating 7-day
bootstrap provides serial-date sensitivity without
another model search.

**Fourteen focused tests passed** across source/geometry,
score-audit, disabled shadow interfaces, and the
additional label-free 72-bucket mass identity checks.
The eight-station prospective research state is
explicitly **DISABLED** and synthetic-only. It
checks the frozen original B 29-feature model/schema
and genesis ledger, then rejects real inference. No
source-receipt-certified new #21 event, accepted
#11 operator/revision-bound settlement outcome, quote
timestamp/market execution proof or 75 complete
new station-date confirmation cohort exists.
The only currently wired #47 live bridge is
**B+#45**, not #48/#55/#65; no candidate should be
inserted after the first cohort event.

Reproduce with existing local data only:

```powershell
python -m pytest -q tests/test_researcher6_fixed_lower_tail_v1.py tests/test_audit_researcher6_fixed_lower_tail_saved_v1.py tests/test_shadow_researcher6_fixed_lower_tail_v1.py
python scripts/research/score_researcher6_fixed_lower_tail_v1.py
python scripts/research/audit_researcher6_fixed_lower_tail_saved_v1.py
python scripts/research/shadow_researcher6_fixed_lower_tail_v1.py
```

**Decision:** #65 archived as **NO_ADVANCE**. Keep
historically promising #55 frozen for independent
review and fresh source-certified evaluation,
not automatic adoption. Negative #60/#61/#65
indicate a recurring sharpness-versus-coverage
trade-off; do not retune the 1.20 factor or
select only morning/favorable stations based
on these exposed results. Given zero genuine
future events/outcomes, priority is source
acceptance and independently bound evaluation
on #21/#11 rather than indefinite model
selection on the same used holdout.
