# Researcher 7 — frozen nonlinear-center + calibrated-width composition

**Board task:** #50 | **Branch:** `codex/researcher7-composite-center-width-v1`

**Registered numerical gate: PASS — ADVANCE_FRESH_CONFIRMATION_ONLY.**
The combined logistic distribution improves visible retrospective proxy-label CRPS over frozen C1+B and **both** saved component predictions. This is a new experimental candidate; it is **not an accepted replacement model**. The nonlinear component's own registered-training mechanism was formally rejected by Researcher 5 after the independent #46 review, even though its implemented historical predictions are reproducible. Consequently, the combined score is exploratory development evidence and cannot authorize promotion, live deployment, or a Kalshi edge claim.

## Fixed mechanism and research rationale

Task #42 fitted a gradient-boosted adjustment to the C1+B forecast location while holding its logistic scale fixed. Task #45 fitted earlier-out-of-fold-day hierarchical time-of-day scale multipliers while holding the C1+B location fixed. The two components therefore changed separate parameters of the same family of predictive distributions. Research on ensemble model output statistics (Gneiting, Raftery, Westveld, Goldman, *Monthly Weather Review*, 2005, DOI:10.1175/MWR2904.1) motivates modeling bias and dispersion separately.

Our **single fixed composition** uses the unchanged #42 `candidate_location_f` and unchanged #45 `candidate_scale_f` on every matched original decision key:

```text
P(T >= integer threshold k) = sigmoid((#42 center_F - k) / #45 scale_F)
k = 40, 41, ..., 110 F
```

No feature is added; no coefficient, blend, station switch, time switch, fitting schedule, width multiplier, or nonlinear booster is changed. Temperatures below 40 and at/above 110F are represented by open tail masses, with nonnegative integer-bin probabilities summing to one. The original C1+B is the frozen control, and #42/#45 separately are the **two primary incremental comparators**.

## Preregistration and local-only inputs

- Board claim #50; immutable registry `experiments/registry/researcher7_composite_center_width_v1.json`, committed before scoring at `463508c`, SHA-256 `39e1f87abea6d0339a9ff6a6914f6ede164eaa9289f17abbffb87338a92b083b`. Registry validated/frozen successfully.
- Scorer and tests committed before scoring at `873e7da`, scorer SHA-256 `f65b11be734d186ece47c43d2d1deaef59b937c6f80016019b3c1afb298ab279`.
- Parent frozen C1+B predictions SHA-256 `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.
- #42 scored rows SHA-256 `55a48f98607743df6f3e034fa1d2ceafae1fa41c9b7540d82c19a39d41cd35ca`, available from the separately committed `codex/researcher5-nonlinear-c1b-v1` branch.
- #45 scored rows SHA-256 `70b12a3d69d89b48e9a18cbc27b1aa872ab2a266dafd6567053ecd93984938bc`, present in this worktree via the base commit `84a7805`.
- All 42,657 exact station/fold/event-date/decision-time keys match, spanning 814 station-dates, eight stations, 28 chronological station folds and 2026-02-03 through 2026-06-29. The scorer hash-checks all three sources and reconstructs all three stored per-row comparator CRPS scores with tolerance 1e-6F. The complete pre-score preflight passed.

All inputs existed locally. **No new weather data was downloaded or collected**, and no source collector or another agent's worktree was modified. Historical decision-time availability assumptions and the ACIS proxy label remain inherited from both original source experiments.

## Registered development result

The score is the sum of squared survival-probability errors on integer thresholds 40..110F, averaged over intraday decisions **within each station-date**, then averaged across dates within station, then **equally over all eight stations**. Negative candidate-minus-comparator deltas are improvements. The registered uncertainty draws 4,000 bootstrap replicates of entire station-dates within each station (seed 20261103), preserving repeated intraday-row dependence.

| Prediction | Equal station-date CRPS (F) | Candidate minus comparator (F) | 95% bootstrap CI (F) |
|---|---:|---:|---:|
| Frozen C1+B | 0.913720 | −0.030520 | [−0.036462, −0.024805] |
| #45 calibrated width only | 0.900116 | −0.016915 | [−0.021349, −0.012509] |
| #42 nonlinear center only | 0.896832 | −0.013632 | [−0.016709, −0.010584] |
| **#50 center + width** | **0.883200** | — | — |

Relative to B, the composition improves CRPS **3.34%**. Its **incremental** gain is **1.88% relative to #45** and **1.52% relative to #42**. Both primary incremental paired differences exceed the preregistered 0.005F practical threshold, and both bootstrap intervals have an upper limit below zero.

Every station's aggregate CRPS improves over **both** component models, though individual date-block intervals can cross zero.

| Station | Station-dates | Δ vs B (F) | Δ vs #45 width (F) | Δ vs #42 center (F) |
|---|---:|---:|---:|---:|
| KATL | 90 | −0.037384 | −0.021370 | −0.015403 |
| KAUS | 60 | −0.020723 | −0.001567 | −0.019733 |
| KBOS | 120 | −0.022930 | −0.013346 | −0.009086 |
| KDEN | 120 | −0.011040 | −0.010270 | −0.003567 |
| KLAX | 124 | −0.060041 | −0.042978 | −0.015598 |
| KMSY | 90 | −0.036668 | −0.015045 | −0.021634 |
| KPHX | 90 | −0.031368 | −0.025158 | −0.005754 |
| KSEA | 120 | −0.024005 | −0.005587 | −0.018282 |

**Preregistered safety tests:** all pass. No station aggregate deteriorates by more than 0.02F against B or either component. Row p99 CRPS improves to **4.85001F** from **4.94443F** (#45) and **4.94705F** (#42). Observed central nominal 90% interval coverage is **90.75%**, versus **90.21%** (#45), **89.34%** (#42), and **88.97%** (B), within the registered 3 percentage-point calibration tolerance. All discrete bracket masses normalize.

## Failure cases and limits

The combined score **worsens against #42 in the 10:00–14:59 civil-local time band**, by +0.003801F per decision. It improves over #42 by −0.006069F at 05:00–09:59 and −0.046354F at 15:00–19:00. This is an exposed post-score diagnostic, not permission to choose a time-of-day switch. Five original station folds have a positive difference versus at least one component (including KDEN folds 3 and 4, KAUS fold 1 and KSEA fold 1); the KDEN fold 3 composite even regresses +0.009658F versus B. No per-fold tuning or selective suppression was performed.

All historical folds and dates were already exposed in preceding experiments. The confidence intervals quantify date variation **conditional on this fixed, repeatedly studied retrospective sample**; they do not adjust for model selection across research tasks and do not prove skill in 2027 or another weather season.

**Material prerequisite failure:** the independent #46 audit reproduced #42's implemented score but found that the nonlinear booster was trained on in-sample ridge residuals rather than the predeclared out-of-sample residual mechanism. #42 was therefore marked **REJECTED for registered-model advancement**. #50 intentionally consumes #42's immutable historical predictions and does not repair that defect. A new properly registered nonlinear learner trained on earlier OOF residual targets, as pursued by Researcher 6, would require **its own new** composition registration and untouched evaluation before being considered a replacement.

Historical feature-source availability is based partly on assumed publication lags. The ACIS daily-high labels are proxies, not verified exact Kalshi contract settlement outcomes. The project still lacks a fully accepted raw-to-29-feature event producer (#21) and prospective source-bound outcome/quote stream (#11). This experiment does not read market prices, payouts, bid/ask quotes, fees, fills or execution records. Its 40..110F weather survival representation cannot by itself establish contract-level skill or trading profitability.

## Reproduce and handoff

From this checkout, with the existing #42 committed result available locally at the indicated adjacent worktree path:

```powershell
python -m pytest -q tests/test_researcher7_composite_center_width_v1.py
python scripts/research/score_researcher7_composite_center_width_v1.py --nonlinear-predictions ../researcher5-nonlinear-c1b-v1/reports/research/researcher5_nonlinear_c1b_v1/scored/scored_rows.csv.gz --preflight-only
```

The one-score guard prevents overwriting the committed results. To reconstruct in a separate clean checkout, provide a byte-identical #42 result via `--nonlinear-predictions`, verify the three pinned input hashes, and execute the scorer **once in the fresh output directory**. Outputs in `scored/`: `predictions.csv.gz` (SHA-256 `a1941bede689558c7e01d8eda11a920d4c20d5c0b8cc942e0878d84eb0ca01e9`), `metrics.json` (SHA-256 `32007da269658dbdd0fdfeeebe8e92c61feea0b5a7f1a8f6a24617baea3de617`), and `manifest.json`.

**Decision:** retain as a **distinct, predeclared and numerically positive exploratory combination**. No accepted-model promotion, no production change, and no request for a duplicate audit of #42 or #45. The most useful next increment is a separately registered composition using a protocol-compliant OOF nonlinear center and genuinely future event/outcome evidence, after active owners #21 and #11 unblock the necessary source and settlement contracts.
