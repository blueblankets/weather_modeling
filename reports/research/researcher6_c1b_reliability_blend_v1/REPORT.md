# Researcher 6: C1+B reliability blending (development result)

**Decision: NO ADVANCE.** This preregistered single-configuration experiment
did not improve the frozen C1+B weather model. Results are exposed retrospective
weather-proxy evidence; no direct settlement or market-price evaluation was run.

## Question and scope

Can a station-specific, past-fold-only convex combination of the frozen C1 and
C1+B logistic survival curves reduce regressions from the B feature family?
The mixture adjusts neither base model, its training data, nor its 40–110°F
threshold grid. One weight per station/test fold is determined by minimizing
earlier out-of-fold, station-date-average grid CRPS with a preregistered
`0.03°F * (weight_B - 1)^2` penalty. No earlier fold within seven calendar days
of the new fold is eligible for its weight estimate. In the absence of eligible
history, the candidate exactly equals B. All weights are clamped to [0, 1].

The inputs are the **42,657 identical OOF keys**, eight stations and 28
station-specific chronological folds, 2026-02-03 through 2026-06-29. They are
the original accepted C1 full-history comparison and the B residual/innovation
family score. The script checks SHA-256 source identities, exact key/fold
and parent location/label/scale parity, and reproduces each frozen row's CRPS.
It does not access raw station/outcome data, Kalshi quotes or external networks.

## Frozen comparison

All results are equally weighted by station and by event date within station.

| Metric | Original C1+B | Reliability blend |
| --- | ---: | ---: |
| CRPS (°F) | 0.91372024 | 0.91378185 |
| Candidate minus B (°F) | — | **+0.00006161** |

The station-stratified event-date bootstrap 95% interval for the paired
candidate-minus-B contrast is **[-0.00049444, +0.00063801]°F** (2,000 draws,
seed 20261103). It includes zero and the observed difference is a small
regression. The preregistered advance gate (gain >=0.005°F with bootstrap
upper bound below zero, all stations <=+0.02°F) **failed**.

| Station | Candidate minus B station-date CRPS (°F) |
| --- | ---: |
| KATL | +0.00000000 |
| KAUS | +0.00012217 |
| KBOS | +0.00000000 |
| KDEN | +0.00014804 |
| KLAX | -0.00017277 |
| KMSY | -0.00000262 |
| KPHX | +0.00039806 |
| KSEA | +0.00000000 |

Twenty-eight fold weights were produced. The fixed estimator chose B weight
1.0 in 18 folds. On remaining folds it moved B's weight between 0.655 and
0.942, but this rarely improved its station-date score. The method provides
little new information relative to B.

## Reproduction

The frozen protocol is
`experiments/registry/researcher6_c1b_reliability_blend_v1.json`
(preregistration commit `2b7f5b4`; registry SHA-256
`b34bc20c5d1354551732399d1385083299f9fcf27280dd742b483bbd91960a22`).

```powershell
python -m pytest -q tests/test_researcher6_c1b_reliability_blend_v1.py
python scripts/research/score_researcher6_c1b_reliability_blend_v1.py
```

The three synthetic tests pass, covering station/fold chronology and seven-day
lag, analytical weight estimation, and monotone logistic-survival/contract
probability mapping. The scorer also reproduces all frozen B and C1
per-decision CRPS values within 1e-8°F.

Evidence: `scored/metrics.json` for full station, time-band, weight and
bootstrap diagnostics; `scored/predictions.csv.gz` for 42,657 per-decision
results; `scored/manifest.json` for SHA-256 identities.

## Limitations and decision

Retrospective source arrival timestamps are assumed, not observed. The
seven-day outcome lag is deliberately conservative but does not prove actual
ACIS as-of availability. Repeated 15-minute decisions are correlated, which is
why uncertainty is grouped by station-date. Historical labels are proxy daily
maxima rather than verified exchange settlement revisions; real executable
market edge requires prospective paired quotes, fees, fills, exact outcome
binding and the independent auditor. Those gates remain open on board tasks
#21 and #11.

This candidate is **not** an improvement and should not be integrated.
The next model research direction should test a genuinely nonlinear mapping of
already-available weather features or a separately predeclared causal
innovation, rather than retuning the C1/B mixture on these exposed dates.
