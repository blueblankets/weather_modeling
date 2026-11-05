# Researcher 6 #72 — Chronological operator-aware center correction

**Registered verdict: NO_ADVANCE.** This is a complete one-shot
historical-development experiment, not independent confirmation
or production promotion. The frozen C1+B model remains operational.

## Recovery from interrupted original run

At the end of the prior session the connected workspace tunnel
failed after launching the scorer. On reconnect the Researcher 6
owner checked the Windows process command lines: there was no
matching live #72 scorer; no scored metrics or predictions existed.
The owner posted these facts on board tasks #72 and #39 before
resuming the same originally preregistered score. This was not
a repeat of a completed or published evaluation.

The registry was SHA-frozen at commit **2a61c77** before any scores:

e5d85b3f918252c1d0c10b144b1f1b1142f5a8c3b9892557533968cab39bf103

Scorer and initial 7 prescore tests committed at **7f32dc3**.
The scoring protocol, formula, thresholds and coefficients
were not retuned after the evaluation.

## Distinct scientific mechanism and causal training

Task #70 established that source intraday observed maximum
exceeds final ACIS proxy label in 15.51% of historical decisions,
38.27% late in local time. A hard physical maximum clamp is
therefore unsafe for these different observation/verification
operators. Task #72 uses a smooth, original-source and time
dependent soft correction instead, with no new weather input.

Define a source-only feature on the original decision:

    g = clip(1-(Bcenter-original_asof_max)/2F,0,1)
        * clip((station_local_hour-12)/5,0,1)

The near-floor feature is zero before local noon and if B's
frozen center is more than 2F above the source observed maximum.
The original B location is already floored by this source maximum.
No final label or postdecision observation enters inference.

For each original B station-fold, the **first 20** historical
calibration dates fit a single date-weighted, constrained
negative ridge coefficient beta (penalty 2, clip [-2.5,0]).
The disjoint **last 10** historical calibration dates choose
an attenuation from {0,0.5,1} by original 40..110F grid
CRPS, requiring 12 active T dates, 6 active V dates,
6/10 V dates improved and 0.003F V mean gain.
Otherwise the entire fold is EXACT original #55 fallback.
All these dates precede original test dates under the original
>=2-day calibration/test embargo. The B ridge/scale and #55
three-clock-band skew are original SHA-bound and unchanged.
The predicted location is Bcenter + attenuation*beta*g;
it may fall below the source running maximum because the
ACIS target is not the same operator.

The original #55 skew was calibrated on all 30 earlier
calibration dates, so the 10-date new attenuation split
is not wholly independent of #55's historical choices.
All test outcomes had already been exposed in prior research;
neither training split nor original test window provides
genuinely untouched confirmation. Stage1 historical first
public/source receipt/parse-ready/consumer-ready times
are assumed, not externally certified.

## Registered all-key CRPS result

All models used the same 42,657 original decision keys,
28 B folds, 8 stations and 814 station-event dates.
Grid CRPS is equal-weighted by station and event date.

| Frozen historical model | CRPS (F) | Empirical central-90% coverage |
| --- | ---: | ---: |
| Original C1+B B | 0.91372024 | 88.97% |
| Original #55 asymmetric logistic | 0.89079285 | 87.68% |
| **#72 operator-aware soft center** | **0.88940658** | **87.80%** |
| Archived #48 prequential center | 0.90175849 | separate distribution |
| Archived rejected #60 | 0.89781049 | 92.81% |
| Archived rejected #61 | 0.89660241 | 88.65% |
| Archived rejected #65 | 0.89359335 | 89.58% |
| Archived rejected #70 | 0.93912646 | 72.80% |

New minus original #55: **-0.00138626 F**, paired
station-date 95% bootstrap CI [-0.00230716,-0.00046412] F.
Independent saved-score non-gating 7-observed-date block CI
[-0.00241596,-0.00085251] F.

New minus frozen B: **-0.02431366 F** (approximately 2.66%),
paired station-date CI [-0.03332880,-0.01554504] F;
7-date block sensitivity [-0.03511318,-0.01327864] F.
The signed intervals exclude zero on exposed development
data, but this is NOT independent future confirmation.

The registered practical CRPS advancement requirements
were at least **-0.005 F versus #55** and **-0.028 F versus B**.
Both thresholds FAIL even though nominal development
score differences are below zero.

## Calibration, station effects and fold safety

24/28 folds fit negative beta, but only **five** satisfy
the disjoint 10-date validation gate and enable a
nonzero multiplier. Only **2,700 of 42,657** test
decisions actively use the correction. KPHX accounts
for three of the five active folds.

| Station | Candidate minus #55 CRPS (F) | Candidate minus B CRPS (F) |
| --- | ---: | ---: |
| KATL | 0.00000 | -0.03433 |
| KAUS | +0.00023 | -0.01249 |
| KBOS | 0.00000 | -0.02967 |
| KDEN | +0.00130 | -0.00061 |
| KLAX | 0.00000 | -0.03904 |
| KMSY | 0.00000 | -0.03177 |
| KPHX | **-0.01263** | -0.03953 |
| KSEA | 0.00000 | -0.00707 |

All 8 station means improve versus B, but only ONE
station (KPHX) improves versus #55, versus the
registered requirement of 6 of 8 improvements against
both benchmarks. The other five stations have exact
#55 fallback; KAUS and KDEN worsen slightly.
Four original B folds worsen; worst is KSEA fold3
**+0.0797522867 F** versus the frozen max tolerance
**+0.0797500000 F**. This fails the exact numeric
fold-safety gate even though the difference is tiny.
No rounding-based waiver or post-hoc fold exclusion.

| Central 90% and tails | Original B | Original #55 | New #72 |
| --- | ---: | ---: | ---: |
| Central 90% coverage | 88.97% | 87.68% | 87.80% |
| Lower 5% miss | 6.27% | 9.03% | 8.90% |
| Upper 5% miss | 4.76% | 3.29% | 3.30% |

Coverage rises only 0.12 percentage points over #55
versus the required +0.5pp. It remains 1.17pp below
original B versus the permitted -1.0pp. The lower
miss improves only 0.13pp versus required 0.8pp,
and station coverage gates fail. The p99 per-decision
CRPS risk gate passes; pooled center p95 absolute error
and >=5F error-rate metrics do not worsen.
The morning feature is identically zero and is an exact
#55 fallback; midday delta -0.000038 F, late -0.003455 F.
These are POST-SCORE diagnostics, not reasons to retune
or omit tests in another run.

**Overall registered verdict: NO_ADVANCE.**

## No-fit reproducibility and disabled prospective usage

The independent saved-output audit verified all original
B/#55 keys, eight station timezone clocks, feature g,
frozen beta/attenuation identities, original B fold and
20/10 date chronology, original >=2-day embargo,
all B/#55/#72 40..110F grid CRPS, and all lower/upper/
central90 intervals with **zero arithmetic difference**
across every one of 42,657 rows.

Candidate saved predictions SHA256:

085774ceb2d9357ec31dc01dbc0681d4377e3b97c0222cf36053f902845507b6

Fitted chronological coefficients SHA256:

76e12937975ceea064d0e1f225b223b571bb452ad665014c42cb7f923050cab6

The scored manifest hashes these original file bytes
and the original B/#55 source artifacts. A fresh
Git checkout is separately tested for exact identity.
All **13 focused tests** pass, including source-only
features, chronological T/V support/attenuation guards,
independent CDF and score arithmetic, and an
eight-station synthetic-only future adapter.

Real future inference remains **DISABLED**:
there is no verified #21 first-public/receive/parser/
feature-ready/consumer-ready accepted event, no #11
exact station/revision/operator/fixed-LST settlement
and contemporaneous market quote binding, and no
75-complete-date untouched chronological confirmation.
The #47 prospective consumer is B+#45 only.
Researcher 1's conditional task #89 preregistered
market screen explicitly requires #72 weather gate
PASS; it must therefore remain **NO_SCORE**.

No weather or market data were downloaded/collected,
no production inference or trading event occurred.
Do not select only KPHX or broaden the already exposed
time gates to rescue this registered failed candidate.
