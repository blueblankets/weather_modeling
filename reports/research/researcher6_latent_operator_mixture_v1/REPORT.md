# R6 #95: Assumption-conditioned two-mode operator-discrepancy forecast

**Registered historical-development verdict: NO_ADVANCE;
source-certified causal gate: NO_SCORE.** Every chronological fit
failed its preregistered past-only skill/support/coverage gate,
so all 66 weekly × civil-clock-band states use exactly original
#55. No source/outcome download or model promotion occurred.

**Governance amendment:** The original Stage1 historical
as-of sensor maximum has **no independently authenticated
first-public, local receipt, parser-ready or consumer-ready
timestamp** per February–June 2026 decision. Earlier source
construction and source-hash parity show only that the values
were *derived as though available then*, not that they arrived
by the decision deadline. The shared project directive's
P2 source-eligibility gate therefore prevents treating
the numeric candidate score as **causally eligible**.
The original one-shot numbers are preserved transparently
as an **assumption-conditioned retrospective diagnostic**,
not deleted, retuned or promoted. See
CAUSAL_ELIGIBILITY_AMENDMENT_001.md.

## Distinct hypothesis and preregistration

Prior #70 found Stage1 as-of intraday observed maximum above
ACIS proxy final daily high for 15.51% of all original decisions
(38.27% late afternoon). Rather than treating that source
maximum as an exact target lower bound, #95 hypothesized a
**latent cooler verification regime**. The candidate mixes
two complete, separately centered probability distributions:

    Snew(t) = (1-w)*S55(t;mu,s,e) + w*S55(t;mu-2F,s,e)

The original B center mu and scale s and #55 pretest signed
skew e stay frozen. The cooler component is exactly 2°F
lower with the same shape and spread. Weight
w=lambda*(0.25+0.75*late*near), with
near=clip(1-(mu-original_asof_source_max)/2,0,1),
late=clip((civil_hour-12)/5,0,1).
All covariates are present at the original decision; no
final-day target or later observation enters inference.
This is NOT width/skew adjustment, a single shifted center,
a calibrated beta CDF, R7 candidate composition, or a
hard as-of maximum clamp. The numerical 2°F offset is a
fixed scientific hypothesis, **not a learned empirical law**.

Literature: [Jobst (2026), mixture regression forecast
postprocessing](https://doi.org/10.1002/env.70145),
[Bimodality in ensemble temperature
forecasting](https://wcd.copernicus.org/articles/2/1209/2021/index.html)
and [Gneiting et al. (2007), calibration and
sharpness](https://academic.oup.com/jrsssb/article/69/2/243/7109375).
None establishes that a -2°F mode or this mixture
should work on these historical ACIS proxy labels.

The complete registry and all gate definitions were
committed BEFORE the only evaluation at commit
**9d3f224**, SHA256:

    adf37122a1b219854368c55584c7354fea04ac51697634169fde086a1de7baea

The entire scorer and six synthetic prescore tests were
committed at **f8a9313** before opening the score.
No postscore parameter/feature/weight/gate change.

## Past-only training and source limitations

Each calendar Monday and each of the three original station
civil-time bands chooses lambda from the frozen grid
{0,0.10,0.20,0.30,0.40} by station-date balanced original
40..110°F grid CRPS on only the frozen original #55
out-of-sample station/days with event date no later than
**Monday minus seven calendar days**.
Penalize the prior score by 0.005°F times lambda².
Nonzero requires >=60 past station-days, >=6 stations,
>=7 earlier days per represented station, >=0.004°F
prior CRPS improvement, >=5 station improvements,
prior 90% coverage decrease no more than 0.2pp,
prior lower miss drop >=0.3pp and prior upper miss
increase <=0.5pp. Otherwise exact lambda=0 fallback.
All 28 original B/#55 chronological test folds and the
source model's original >=2-day calibration/test embargo
are retained. No complete-case row exclusion.

Original as-of temperature maximum comes from original
#70 predictions SHA-verified back to the original V5
Stage1 panel, not a final source maximum. Crucially the
original Stage1 first-public/receipt/parser/feature-ready/
consumer-ready and seven-day ACIS label publication times
were historically assumed, **not source-certified**.
Task #11 has not certified exact Kalshi station, observed
temperature precision/operator, fixed-LST day or outcome
revision parity. This is exposed ACIS proxy development,
not settlement-exact or future independent confirmation.

## One registered full-population score

| Model | Station/date-balanced CRPS (°F) | Central-90% coverage |
| --- | ---: | ---: |
| Frozen original C1+B B | 0.91372024 | 88.97% |
| Frozen #55 two-piece logistic | 0.89079285 | 87.68% |
| **New #95 cooler latent mixture** | **0.89079285** | **87.68%** |

All original **42,657** decision keys, **28** station folds,
**814** station-event dates and **8** airports were evaluated.
New minus #55 **0.00000000°F**, paired date 95% CI
**[0.00000000,0.00000000]°F** and non-gating
7-observed-date moving-block CI likewise [0,0].
New minus frozen B **-0.02292740°F**, paired CI
**[-0.03174782,-0.01414796]°F** and non-gating
seven-day CI **[-0.03343191,-0.01185582]°F**.

All **66 week-band fits fell back to lambda=0**.
19 failed minimum prior support; 47 had sufficient
support but failed the frozen CRPS or tail/station
calibration test. Exactly **zero** of the 42,657
decision distributions changed. No nonzero mixture
parameter was selected using the original test target.

For context, the strongest earlier-forecast calibration
CRPS gains, all on the morning band, reached approximately
**-0.00230°F**, with only 3–4 improving prior
stations, missing both the fixed -0.004°F
gain and >=5-station gates. Replacing these
gates or selecting just the most favorable stations
after the evaluation would violate registration.

Because new distribution equals #55 exactly, empirical
lower and upper misses remain **9.03%** and **3.29%**
respectively, and central90 coverage remains **87.68%**.
No station has incremental improvement against #55;
the registered broad-station and coverage requirements
fail. Against the frozen B, all eight station means
improve, but four source folds regress, with KSEA
fold3 +0.0797522867°F slightly exceeding the
registered +0.079750°F maximum. The p99
per-decision CRPS/median-error safety gates pass.
Overall verdict **NO_ADVANCE**.

## Immutable outputs and independent audit

Original B prediction SHA:
    1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c
Original #55 SHA:
    88450c3bb59007c3967d83483cd8d678f809133a5cbaa3c817446e7cf532bb46
Original #70 source maximum SHA:
    489058a169eba9bb427f80657802c05babf120ea117b81fa9fc1f502f7465712

New original population predictions SHA:
    ee05422eadb535d9ffa3f9e20ff5713ad5b2f43cf9a8a6674831acec0df03acd
Weekly fit-state SHA:
    1c1de668335688531de31e230d858046daacedd52ff708c6e6b7f037bbb4e73d
Metrics SHA:
    698f405622b3ee827ac00a7e7b28d41496c9c802e4e41a70f9a7ef74e836b431

The independent no-training saved-output audit recovered
all 42,657 full-grid B/#55/new proper scores, all
continuous 90% interval indicators and 28 source-fold
chronology, original UTC/civil clock bands and
#70 same-decision source maximum, registered
causal near/late feature and weekly 7-day
source-label embargo. Its maximum original B
CRPS difference is **1.78e-15°F**, original
#55/new exactly zero. It does not repeat the
candidate training/grid selection or claim fresh
outcome confirmation. All **12 focused tests**
passed; the separate eight-station prospective
interface is **DISABLED**, rejects every real
inference event and has zero authenticated accepted
#21 events in the original frozen B ledger.

Use existing data without weather downloads:

    python -m pytest -q tests/test_researcher6_latent_operator_mixture_v1.py tests/test_audit_researcher6_latent_operator_saved_v1.py tests/test_shadow_researcher6_latent_operator_v1.py
    python scripts/research/audit_researcher6_latent_operator_saved_v1.py
    python scripts/research/shadow_researcher6_latent_operator_v1.py

Do not retune the rejected candidate. The critical
unresolved blocker for any future economic claim is
authentic source timestamp and target settlement-operator
binding through #21/#11, plus a genuinely unseen 75-day
eight-station prospective cohort. **Frozen C1+B remains
the operational model.**
