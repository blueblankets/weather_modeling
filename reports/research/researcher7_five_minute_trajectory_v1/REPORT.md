# Researcher 7 — five-minute trajectory in prequential residual learning

**Board #54 | Outcome: REJECT for incremental predictive gain | Branch: `codex/researcher7-five-minute-trajectory-v1`**

This separate, preregistered experiment added the four already-collected five-minute observed temperature increments to an out-of-sample (OOF) nonlinear residual learner on the frozen 29-feature C1+B model. It does **not** improve upon Researcher 6's original prequential B29-only booster (#48), despite having near-complete source coverage. All 42,657 frozen decision keys were scored using exact B fallback for missing C data. The experiment is retrospective ACIS-proxy development, never independent confirmation or a production/market model.

## Hypothesis, source and timing

An observed 0–20-minute temperature tendency or acceleration may help predict the remaining maximum beyond the HRRR/GFS observation–forecast residuals already present in B. This tests C observations **inside** the prequential residual booster rather than mixing independently scored A/B/C distributions (previous rejected #43), using long lagged forecast residuals (#49), HRRR future forecast path (#51), or annual-cycle corrections (#52).

The 29-feature original frozen B ridge and B logistic width are unchanged. For each of the 28 station-folds, the original #48-style four 21-calendar-day OOF target blocks end seven days before outer calibration. Their first-stage ridge models are trained at least seven days prior to their target blocks; target rows and calibration/test labels never enter ridge training for their own residual targets. The booster fits OOF residuals on B29 plus C4 for C-complete dates only. It has 40 iterations, learning rate .05, seven leaves, minimum 120 rows/leaf, L2=100, random seed 20261103; calibration alone selects blend from {0,.25,.5}. Date-level sample weights are preserved. When C is missing at calibration/inference, the update is precisely zero and the original frozen B CDF is used. No hyperparameter tuning followed the score.

**Frozen evidence**: registration commit `028f95b`, SHA-256 `12633204a4a945732c1ba7c25d005617379d891dc4792c5854a1c188f2b857b6`; pre-score script/test commit `c1818f0`; five focused unit tests passed. Original B prediction SHA `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`. Original C source `sidecars/C.csv.gz` SHA `7138c4b11814aa8908b76efa1c1123a5b9deece45297faa49c91af32f965f485`, manifest SHA `c421532f56db927d08456cb896de4c0bfc1a8e328dbbb47a6050a58b77bab669`. Frozen original B source sidecar SHA `4c6cb42ab2a35b5b0a6863c32034444065c2555e94626e17397bf2f75ae88375`. Original #48 OOF center comparison SHA `2fa334b0cf33e144cf4cc07f088850c1677751efb8eec8ca24f3074f6258feb0` at owner commit `3831ebb`; #45 width comparator SHA `70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc`. All hashes, exact decision keys, 28 B ridge folds and source eligibility were checked before fitting.

Source-only preflight and the full scorer found exactly **41,654/42,657 C-eligible decisions (97.65%)**. The missing **1,003** receive the exact original B survival and CRPS. KLAX has the lowest eligible share **6,122/6,835 (89.57%)**, above its preregistered 85% station floor, and the overall 90% floor passes. All other stations exceed 97%. No rows were dropped, backfilled or reweighted based on outcome.

## Registered score

Primary score is integer-temperature threshold-grid survival CRPS for 40–110°F. Average repeated 15-minute decisions within each station-date, then days equally per station and all eight stations equally. Negative paired deltas denote improvement. Confidence intervals resample whole station-dates (4,000 draws, seed 20261103).

| Forecast | CRPS (°F) | #54 candidate minus comparator (°F) | Paired 95% CI (°F) |
|---|---:|---:|---:|
| Original B | 0.913720 | −0.011843 | [−0.015535, −0.008158] |
| **#48 B29-only OOF center** | **0.901758** | **+0.000118** | **[−0.000424, +0.000697]** |
| #45 width-only | 0.900116 | +0.001761 | [−0.002935, +0.006335] |
| **#54 B29+C4 OOF center** | **0.901877** | — | — |

The candidate does improve 1.30% against B, but it **fails** the frozen requirement of at least −0.015°F versus B and −0.003°F versus #48, with both paired CI upper bounds below zero. Its incremental difference versus #48 is actually slightly **positive**, and the 95% interval crosses zero. It also scores worse than width-only #45. **REJECT**, without tuning or selective station switches.

Eligible-C-only rows (41,654 decisions) yield candidate-minus-B −0.012091°F, CI [−0.015934,−0.008227], and candidate-minus-#48 −0.000109°F, CI [−0.000607,+0.000378]. This conditional evidence still does not support meaningful incremental skill; the registered all-decision score with B fallback remains primary.

Six stations improve relative to B, while KAUS and KSEA default to B; no original station was excluded. Against #48, station mean CRPS differences are small: KATL +0.00026, KBOS +0.00055, KLAX +0.00049, KDEN −0.00017, KMSY −0.00014, KPHX −0.00003, KAUS and KSEA approximately zero. The frozen station and tail **safety** gates pass, but the required effect-size/CI gate fails.

| Secondary diagnostic | B | #54 |
|---|---:|---:|
| p95 center absolute error (°F) | 3.69424 | 3.64829 |
| Center errors ≥5°F | 2.05% | 1.96% |
| p99 per-decision CRPS (°F) | 5.04892 | 4.99497 |
| Empirical central 90% interval coverage | 88.97% | 89.26% |

The result rejects this exact fixed B29+C4 prequential residual architecture on **exposed** 2026 dates. It does not establish that recent observations have zero predictive information in other regimes or alternate model classes, and it does not authorize post-result feature selection. Forecast/observation readiness for the historical Stage1 sources was assumed rather than fully receipt-proven; ACIS is a proxy rather than a bound Kalshi payout label. There are no market quotes, spreads, fees, fills, live forecasts or executable edge results. Researcher 7 neither audited nor reran #48's original model; only saved source predictions were used as a comparator.

## Artifacts and recommendation

Scored artifacts under `reports/research/researcher7_five_minute_trajectory_v1/scored/`:

- `predictions.csv.gz`: SHA256 `455edaff5dc0e2565ada754478079e6a4fb1a1e64b5dc9ef7902d49eb2b739bf`
- `metrics.json`: SHA256 `b3d6472afced678a078e4b54393c7db9fc087b5b016064b88c833ad1a3c96f5e`
- `folds.json`: SHA256 `49dcb2c992f1c42fb17c5a72510a5102201f65a183bd7da20ec50ed27bacf1bd`
- `manifest.json`: exact input/registration/score identities and eligibility.

To verify source identities without another model score:

```powershell
python -m pytest -q tests/test_researcher7_five_minute_trajectory_v1.py
python scripts/research/score_researcher7_five_minute_trajectory_v1.py --prequential-predictions ../researcher6-prequential-residual-v1/reports/research/researcher6_prequential_residual_v1/scored/predictions.csv.gz --width-predictions ../researcher4-online-width-v1/reports/research/researcher4_online_width_v1/scored/predictions.csv.gz --preflight-only
```

**Do not promote or retune #54.** Retain #53's 0.888662°F protocol-cleaner center-plus-width combination as Researcher 7's strongest numerically successful result, pending independent #48 review, real accepted weather-source events (#21), future source-bound outcomes/quotes (#11), and untouched station-dates.
