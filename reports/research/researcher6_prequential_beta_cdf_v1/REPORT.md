# Researcher 6 #94 — Prequential nonlinear beta-CDF calibration of frozen #55

**Historical-development verdict: NO_ADVANCE;
source-certified causal gate: NO_SCORE.** A full-CDF nonlinear beta
transformation of frozen #55 improved empirical interval coverage
but did not improve the pooled CRPS and failed station/fold risk gates.
This is previously exposed ACIS proxy development evidence, not
independent chronological confirmation or a Kalshi market edge.
Frozen C1+B remains operational.

**Causal-eligibility amendment:** Unlike source-fitted/chronological
date identity, actual first-public, receipt, parser-ready and
consumer-ready times for original February–June Stage1 features
and seven-day ACIS proxy label availability have no certified
decision-level proof. The project-owner P2 directive therefore
requires **source-only / NO_SCORE** for causal model evidence.
The already-computed registered numerical trial is kept in
place as an assumption-conditioned historical diagnostic,
not deleted, retuned, promoted or declared a valid causal
backtest. See CAUSAL_ELIGIBILITY_AMENDMENT_001.md.

## Mechanism and prescore freeze

Researcher 6 registered task #94 as a genuinely distinct nonlinear
CDF reliability transform, not another width inflation (#60/#65/#92),
signed-skew retune (#61), sensor hard floor (#70), operator center
shift (#72), GEFS member peak-phase feature (#93), or R7
center/width/skew composite (#59).

For original frozen #55 CDF F(t), the new candidate is

    Fnew(t) = BetaCDF(F55(t); alpha, beta)
    Snew(t) = 1 - Fnew(t)

Alpha and beta each belong to the fixed five-value grid
{0.70, 0.85, 1.00, 1.15, 1.30}, giving 25 shapes.
Identity alpha=beta=1 leaves all #55 probabilities exactly unchanged.
Unlike logistic width changes, beta calibration smoothly
redistributes the entire forecast probability CDF.

The scientific foundation is Gneiting and Ranjan (2013)
[Combining Predictive Distributions](https://arxiv.org/abs/1106.1638)
and Gneiting, Balabdaoui and Raftery (2007)
[Probabilistic Forecasts, Calibration and Sharpness](https://academic.oup.com/jrsssb/article/69/2/243/7109375).
[Parametric beta PIT recalibration](https://pmc.ncbi.nlm.nih.gov/articles/PMC9799311/)
can correct both bias and dispersion, but the extreme tails
can be unstable; this protocol restricts shape ranges.
These publications do not support the specific preregistered
parameters or a claim of this candidate's effectiveness.

Preregistration and all gates were committed and frozen BEFORE
any candidate score at commit **fe9acd1**, registry SHA-256:

    b3d6c1f74774ed536e7c1e2aae5d609bee0fd0805edf5efe73fd48e25b3cc256

The full scorer and 7 prescore tests were separately committed
at **79797e0**, BEFORE exactly one evaluation.
All model choices and stop/advancement criteria remained frozen.

## Chronological training and data integrity

At every Monday, one alpha/beta pair is trained separately for
each of the three original civil-local time bands, from
ORIGINAL #55 held-out forecast/outcome rows with event date
**at least seven calendar days before Monday**. This means
no same-week or future label enters its week's CDF state.
The same state applies to all stations/decisions in that week.

Earlier 15-minute decisions are averaged within station-date,
station-dates within each station, and stations equally. Each
of the fixed 25 pairs is compared using original 40–110°F
inclusive grid CRPS plus a frozen 0.003°F penalty on squared
distance from identity.

Nonidentity needs >=60 earlier station-dates, >=6 stations
with >=7 earlier dates each, >=0.004°F prior CRPS gain vs
identity, >=5 earlier station means improved, >=0.3 percentage
point prior 90% coverage gain, and <=+0.5pp upper miss increase.
Otherwise it is an exact original #55 fallback. Full 42,657
test-key population is preserved with no complete-case exclusion.
Original B center/scale, #55 earlier 30-day calibration
skews, 28 original folds, and original historical source
SHA identities are unchanged.

Historical first-public/receive/parse-ready/consumer-ready
weather feature availability is assumed, not externally
certified. Seven-day ACIS proxy label availability is
also an unverified assumed lag; the labels are not proven
identical to exact Kalshi settlement operator and revision.
No new weather datasets, inputs, quotes or outcomes
were downloaded or collected.

## One frozen full-population historical score

All original 42,657 #55/B keys across 28 source folds,
8 stations and 814 station-event dates:

| Historical method | Equal station-date CRPS (F) | Central 90% coverage |
| --- | ---: | ---: |
| Frozen C1+B B | 0.91372024 | 88.97% |
| Frozen #55 signed-skew logistic | **0.89079285** | 87.68% |
| **New #94 beta-CDF** | 0.89083719 | **88.54%** |

New minus #55 proper CRPS **+0.00004434°F (worse)**.
95% paired station-date CI [−0.00164054,+0.00167144]°F;
independent saved-output 7-consecutive-observed-day
non-gating moving-block CI [−0.00161412,+0.00192720]°F.
Both intervals cross zero and miss the registered −0.005°F
practical improvement requirement.

New minus frozen B proper CRPS **−0.02288306°F**
(approximately 2.50% improvement vs B), paired date
CI [−0.03218095,−0.01369536]°F and 7-day sensitivity
CI [−0.03386593,−0.01105113]°F. This also fails
the registered −0.028°F incremental B requirement.

| Empirical indicator | B | #55 | #94 |
| --- | ---: | ---: | ---: |
| Central-90% coverage | 88.97% | 87.68% | **88.54%** |
| Lower-tail miss | 6.27% | 9.03% | **8.41%** |
| Upper-tail miss | 4.76% | 3.29% | **3.05%** |

Coverage increases **0.86pp** over #55, and lower
misses decline **0.62pp**, but the registered
lower-miss improvement must be at least 0.8pp.
KPHX and KSEA coverage remains more than 2.5pp
below original B, failing the station guard.

### Training activation and station/fold risks

There are **66 Monday-week/clock-band states**;
only **nine** differ from identity, affecting
**4,941 decisions**. All nine are in the morning
band: alpha=1.00/beta=0.85 beginning 2026-05-04,
then alpha=beta=0.70 from 2026-05-11 through June.
Midday and late remain EXACT original #55.

| Civil-local band | #55 to #94 90% coverage | New minus #55 CRPS |
| --- | --- | ---: |
| Morning | 78.98% → **82.06%** | **+0.000391°F (worse)** |
| Midday | 85.79% → 85.79% | 0.000000°F |
| Late | 96.09% → 96.09% | 0.000000°F |

Morning coverage improved but the corresponding
proper-score performance declined. Neither result
authorizes a post-hoc morning-only candidate.

| Station | New minus #55 CRPS (F) | New minus B CRPS (F) |
| --- | ---: | ---: |
| KATL | −0.00247 | −0.03680 |
| KAUS | −0.00283 | −0.01556 |
| KBOS | +0.00115 | −0.02852 |
| KDEN | +0.00022 | −0.00170 |
| KLAX | −0.00031 | −0.03935 |
| KMSY | −0.00197 | −0.03374 |
| KPHX | +0.00322 | −0.02368 |
| KSEA | +0.00336 | −0.00371 |

Only **4 of 8** stations improve vs #55,
not the registered 6; all eight improve relative
to B. **Six original B station-folds regress**
versus maximum four permitted. Worst is KSEA
fold 3 **+0.0933542°F** versus registered
maximum +0.079750°F. The candidate p99 CRPS
improves vs B, but new beta-modified median
p95 absolute error worsens by **+0.00671°F**
and >=5°F median error fraction by +0.000164,
failing the zero-worsening median/tail gate.

**Overall NO_ADVANCE**: CRPS, station breadth,
coverage left-miss/station and fold/median-risk gates
all fail. The original C1+B remains operational.

## Exact artifacts and independent reproducibility

Original B scored SHA:
    1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c
Original #55 scored SHA:
    88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46
Original #55 fitted coefficient SHA:
    922f939dada8597474579a8fa3e00801fc63c152b75e367379f5459c1de1ed9b

| New object | SHA-256 |
| --- | --- |
| Original all-key candidate predictions | e68e1dec9b3567e9d90cdb1e72dc77bb2e197a80d220e7fa17788f32b604c7d6 |
| Weekly prequential parameter states | 48bd01bf3dfb93b0917bfb666c245feec939050092f176d5c969d877d29f963d |
| Single-score metrics | eae7b0f4d3940505a0e7f6c794f1e7af0d2439711ab97497deeb4324826c8acb |
| Independent no-refit arithmetic audit | 41dcbd7272afaa6a84d711ae78e69d2b0f1b840443688e0f14ea1c7c714013a4 |

The independent training-free saved-output auditor checks the
original B and #55 source keys/labels, original B 28-fold
chronology and #55 earlier selected signed skew, station civil
time bands, every Monday's exact seven-day training cutoff,
past source station/date counts and all recorded beta shape
choices. It reconstructs every original B/#55/new grid CRPS
and all central90/lower/upper indicator fields on
all 42,657 original decisions. Maximum error is **0.0**
for #55/new and **1.78e−15°F** for original B.
It does not reoptimize the registered grid or claim independent
performance confirmation.

**13 focused tests passed** including the original seven
prescore tests and six independent score/shadow tests.
The eight-station prospective mock verifies the original
frozen 29-feature B source, original #55 and #94
parameter hashes and source timestamp consistency.
Real candidate inference always fails closed; there
are zero genuine #21 accepted original B events,
zero #11 authoritative operator-bound settlement/quote
certificates and zero full fresh 75-station-date cohort
outcomes. No model is production approved.

Run using existing local data only:

    python -m pytest -q tests/test_researcher6_prequential_beta_cdf_v1.py tests/test_audit_researcher6_prequential_beta_saved_v1.py tests/test_shadow_researcher6_prequential_beta_v1.py
    python scripts/research/audit_researcher6_prequential_beta_saved_v1.py
    python scripts/research/shadow_researcher6_prequential_beta_v1.py

**Decision: archive task #94 NO_ADVANCE, no retuning
on the same historical dates, original C1+B unchanged.**
