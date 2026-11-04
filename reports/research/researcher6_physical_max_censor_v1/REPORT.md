# Researcher 6 #70 — Censored daily-high distribution at observed maximum

**NO_ADVANCE: SOURCE_OPERATOR_INCONSISTENT_NO_ADVANCE.** This new
physical extreme-value distribution fails when verified against the
existing historical ACIS proxy. This does not disprove the maximum
lower bound for an observation and outcome from the **same operator**.
It demonstrates that the Stage1 intraday source cannot currently
be assumed to equal the settlement operator.

## Frozen mechanism and scientific motivation

The protocol was frozen before candidate scoring at commit **f22659e**,
SHA-256 **7daa73f6e5ec2c2bcc16a7b1d82c70664a821235a1b79e432cc4bfed8d6913de**.
Pre-score code/tests were committed at **9be9345**. An initial
**partial** execution stopped before saving any predictions
because the source guard incorrectly equated raw operator base
with the separately fitted B ridge parent prediction. The guard
was corrected at **f719fce**, without changing the frozen
hypothesis, formula or advancement gate. One complete scored
evaluation followed.

The original B model floors its predicted **center** at the
as-of running high, but the original B/#55 full logistic CDF
can still assign probability below that high. Task #70 tests
the physically supported random maximum Y=max(m,X) with
m = source-observed running high at the original decision,
and X = frozen #55 signed logistic:

**Survival Snew(t)=1 for integer t<=m, else S55(t), t=40..110°F.**

This is an extreme-value censoring transformation with an
atom at m; **no center, scale, skew or tail parameter is fit**.
No station/time band is selected. The original B
29-feature source, B location and scale, #55 earlier fitted
skew, full 28 original chronological folds and all 42,657
original decisions are SHA-locked. The raw maximum comes
from the as-of original Stage1 source row, never from the
future verification label.

Jolliffe (2017), *Probability forecasts with observation error:
what should be forecast?* https://doi.org/10.1002/met.1626,
explains why an observation and verification can be different
random variables. Original first-public, receipt, parse-ready
and consumer-ready times are historically **assumed** rather
than independently certified; no new data were downloaded.

## Exact full-population historical results

| Original 42,657 decisions | CRPS, °F | Central 90% empirical coverage |
| --- | ---: | ---: |
| Frozen C1+B B | 0.91372024 | 88.97% |
| Original #55 signed-skew logistic | **0.89079285** | 87.68% |
| New #70 physical maximum censor | **0.93912646** | **72.80%** |

New minus original #55 **+0.04833361°F**, paired
station-date 95% CI **[+0.03787219,+0.05904252]°F**,
non-gating 7-consecutive-observed-date moving-block CI
**[+0.03727429,+0.05750972]°F**.
New minus B **+0.02540621°F**, paired date 95% CI
**[+0.01090850,+0.03942128]°F**, non-gating
moving-week interval **[+0.00936101,+0.03983417]°F**.
**17 original B folds regress**. The source/operator,
CRPS, coverage, station and fold advancement gates fail.

### Source-operator contradiction — principal discovery

In **15.51%** of the exact original 42,657 decisions,
the full-day ACIS final label was **lower than** the
maximum already observed by the intraday source.
In **15.48%**, the disagreement contradicts at least one
integer 40..110°F temperature threshold. At least one
conflict occurs on **383 of 814 station-event days**.

| Civil-local time band | ACIS label below source maximum | New minus #55 CRPS | Coverage #55 → new |
| --- | ---: | ---: | --- |
| Morning 05:00–08:59 | **0.29%** | **−0.00406°F** | 78.98% → 78.84% |
| Midday 09:00–13:59 | **3.77%** | **+0.00150°F** | 85.79% → 82.52% |
| Late 14:00–19:00 | **38.27%** | **+0.13439°F** | 96.09% → 58.92% |

The censor changed **751,913 integer survival cells**
over **39,356** decisions. Station mismatch rates
include **KLAX 27.15%** and **KPHX 20.88%**.
The discrepancy could reflect differences in reporting
sensor, local station, precision, time window,
or measurement/verification definitions; this experiment
does not prove a single explanation. For an **exact
same-operator** target, a daily maximum truly cannot
fall below its own already-achieved high. In this panel,
the source and ACIS proxy cannot safely be equated.
The physical rule must **not** be used as a Kalshi
settlement support bound without task #11 operator
identity and fixed-LST time-window evidence.

The historical negative #60/#61/#65 predictions
and #48 prequential centers were frozen comparators
and not retrained. The single no-fit #48+same physical
censor arm is secondary and not a fitted combined
model or independent validation.

## Source proof, arithmetic audit and deployment

Original Stage1 manifest SHA-256:
**3c9f3d456b4a90efaae1867c2446cd7310f7b8d53c162cdf5c799095885b3325**.
Original B sidecar SHA-256:
**4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375**.
Original B scored decisions SHA-256:
**1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c**.
Original #55 decisions SHA-256:
**88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46**.

New #70 predictions SHA-256:
**489058a169eba9bb427f80657802c05babf120ea117b81fa9fc1f502f7465712**;
original scored metrics SHA-256:
**8d10e37b5083c487fd616a06993ce25c64c8e20b41f6c196ccdb3da6f70f5476**.
The separately implemented training-free saved-output
audit reconstructed **all 42,657 B/#55/new CRPS**
and censor-tail/central90 indicators with maximum
arithmetic discrepancy **0.0**, verified original
#55 chronology, model hashes and all original keys,
and independently calculated serial-week uncertainty.
Ten focused tests passed, including monotone 72-bin
temperature mass and disabled synthetic-only shadow.

The disabled shadow accepts only synthetic station/clock
and source/receipt-ready examples. The frozen original
B model and operator-maximum field are SHA-pinned;
**zero genuine future accepted #21 events**, zero
source-certified #11 outcomes or exact market bracket
maps, and no model/trade promotion. The historical
July 2026 slice was already consumed and is not
fresh confirmation. Frozen C1+B stays operational.

Use the committed scorer, audit and tests with
existing local data only; do **not** collect/download
further weather data or treat the source observed max
as settlement-confirmed.

**Next distinct experiment opportunity:** fit a
chronological, station/time-aware model of the
*source-to-ACIS observation-operator discrepancy*,
as a conditional predictor instead of imposing a
hard support rule. Preregister independently; do
not gate only morning rows after seeing these results.
