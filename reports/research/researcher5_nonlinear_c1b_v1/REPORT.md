# Researcher 5 — nonlinear residual correction of the frozen C1+B weather model

**Decision: ADVANCE_FRESH_CONFIRMATION_ONLY.** A single preregistered retrospective weather-model development experiment passed its predeclared pooled, station, and tail safeguards. Independent reconstruction of the saved decision-level scores passed. **This is neither independently confirmed generalization nor a deployable Kalshi or trading edge.** No external data was downloaded and no market prices, payouts, quotes, or trades were read.

| Item | Value |
|---|---|
| Board task / owner | `#42` / Researcher 5 |
| Git branch | `codex/researcher5-nonlinear-c1b-v1` |
| Registration / immutable freeze | `experiments/registry/researcher5_nonlinear_c1b_v1.json`, commit `99f6f6f`, SHA-256 `e1205b3946867ad38ee4a12d59d51b0730edce149dc86398408f19ca8436e683` |
| Scorer code checkpoint | `7fc24a7`, followed by hash-reference fix `b901025`; scorer SHA-256 `7577a4e3a183793895c5428163d9ecc012b4cfb4eca72fe1413add110b8b4495` |
| Reference model | Original accepted 29-feature C1+B ridge center and station/fold logistic width, unchanged |
| Test population | 42,657 development decisions, 28 existing station/folds, 8 stations, 814 station-dates, local event dates 2026-02-03 through 2026-06-29 |
| Retrospective label | Original ACIS daily-high proxy; not a certified current contract settlement source |
| Result | **Pass preregistered development advancement gate; invite independent prospective confirmation** |

## Falsifiable mechanism and exact intervention

The C1+B model learns a *linear* forecast-residual correction from 29 existing variables, including four source-defined observation-versus-forecast residual/innovation features, with an absorbing observed-maximum location floor and a calibrated logistic uncertainty scale. A small tree model can represent nonlinear relationships in the same inputs without collecting new data or changing the forecast availability assumptions. For example, the consequence of a forecast–observation temperature discrepancy may depend on the concurrent cloud, spread, current temperature, or remaining-day maximum information. This physical interpretation remains a hypothesis: no feature-specific causal mechanism has been established by the score.

For every original station/fold, the implementation refits the exact prior ridge and its scale on the unchanged source-defined training/calibration schedule and reproduces all original B out-of-fold locations, scales, and CRPS values. It fits exactly one `HistGradientBoostingRegressor` on **earlier training dates only**, targeting observed ACIS daily-high residuals after the B ridge location and preserving the same source features and date weights. The model is fixed at 40 boosting iterations, learning rate 0.05, 7 leaf nodes, minimum 120 samples per leaf, L2 penalty 100, no early stopping, and seed 20261103. Each fold chooses a scale factor in `{0, 0.25, 0.5}` on the original chronological calibration dates, using the original B logistic width and minimizing date-averaged calibration CRPS; ties select the smaller weight. This selection is completed before test labels are scored. The resulting location is clipped and floored by the original model rules.

Calibration chose a 0.5 correction blend in 24/28 folds, 0.25 in 2, and zero in 2. The fact that 0.5 is frequently the largest allowed weight is **not** permission to enlarge the grid on the exposed data. An increased correction amplitude, alternate booster size, or change to the floor would require a newly registered hypothesis with fresh evidence.

The original 28 frozen B folds were reproduced on exactly the same 42,657 decision keys before scoring: maximum location difference `2.203e-12°F`, CRPS difference `1.633e-12°F`, and scale difference zero. Frozen comparator input SHA-256: `1f1cb3b930ff6312bb1ac38926b5b65fd0b7c9def9a52e6d0e9b3c1c7cc7660c`.

## Weather score: single registered evaluation

The primary scoring unit is the **station-date**: average each day's decision CRPS, then average dates within a station and stations equally. The frozen primary uncertainty method samples station dates with replacement separately within each station (3,000 draws; seed 20261103). Negative differences are improvements.

| Metric | Frozen C1+B | Candidate | Candidate − B |
|---|---:|---:|---:|
| Equal-station, equal-date CRPS | 0.913720°F | **0.896832°F** | **−0.016888°F (1.85% relative)** |
| Mean per-decision absolute location error | 1.262537°F | **1.222996°F** | **−0.039541°F** |

The station-stratified date bootstrap 95% interval for the CRPS difference is **[−0.021513, −0.012289]°F**, strictly below zero. Both the practical improvement of at least 0.010°F and the upper-bound-below-zero requirements pass.

| Station | Station-dates | Decisions | B CRPS, °F | Candidate CRPS, °F | Candidate − B, °F | 95% date bootstrap interval, °F |
|---|---:|---:|---:|---:|---:|---:|
| KATL | 90 | 4,966 | 1.05313 | 1.03115 | −0.021981 | [−0.033021, −0.011395] |
| KAUS | 60 | 3,067 | 0.97205 | 0.97106 | −0.000990 | [−0.027973, +0.024718] |
| KBOS | 120 | 6,077 | 1.09450 | 1.08065 | −0.013844 | [−0.021680, −0.006284] |
| KDEN | 120 | 6,485 | 0.93855 | 0.93108 | −0.007473 | [−0.021162, +0.005952] |
| KLAX | 124 | 6,835 | 0.90002 | 0.85557 | −0.044443 | [−0.055035, −0.033902] |
| KMSY | 90 | 4,577 | 0.81702 | 0.80199 | −0.015035 | [−0.025403, −0.004788] |
| KPHX | 90 | 4,325 | 0.65596 | 0.63035 | −0.025614 | [−0.032162, −0.018826] |
| KSEA | 120 | 6,325 | 0.87853 | 0.87281 | −0.005723 | [−0.010364, −0.001405] |

All eight stations improve by point estimate and none breaches the frozen +0.02°F station deterioration guardrail or has an entirely positive 95% interval. **KAUS and KDEN have intervals that cross zero**; their individual improvement is unconfirmed. The pooled improvement is driven unequally by stations, with the largest CRPS difference at KLAX.

The audit additionally retained **every one of the 28 original fold-level contrasts** in `scored/INDEPENDENT_OUTPUT_AUDIT.json`. Of these, 23 fold contrasts improve, three regress, and two Seattle folds are essentially unchanged because the calibration rule selected zero correction. The regressing blocks are KAUS fold 1 (+0.007469°F), KDEN fold 4 (+0.022017°F), and KSEA fold 1 (+0.002706°F), each over 30 dates. A global station-level pass does not imply that every 30-day period improves. The KDEN fold 4 worsening deserves special inspection before deciding whether the correction transfers to novel weather regimes; this is a post-score observation and is **not** a basis to retune or suppress a fold.

The frozen tail safeguards all pass: p95 absolute location error changes by **−0.07069°F** (allowed up to +0.25°F), frequency of absolute location errors ≥5°F changes by **−0.001172** (allowed up to +0.01, i.e. +1 percentage point), and p99 per-decision CRPS changes by **−0.10187°F** (allowed up to +0.25°F).

The registered uncertainty procedure resamples station dates independently. As a **post-score, non-gating sensitivity check** for cross-station dependence on shared weather days, resampling whole calendar days jointly across stations yields a 95% interval of **[−0.022002, −0.011937]°F**, also below zero. This supports the direction of the retrospective pooled finding but does not remedy label availability, temporal reuse, or fresh-sample limitations. Do not treat this post-score diagnostic as a separate preregistered hypothesis test.

## Independent output audit

`scripts/research/audit_researcher5_nonlinear_c1b_v1.py` reads the saved candidate row file and original frozen B predictions **without importing or rerunning the candidate training code**. It verified all 42,657 unique keys, eight station identities, 28 folds, 814 station-dates, exact source labels and comparator locations/widths, original B CRPS, reconstructed logistic survival probabilities, per-row candidate CRPS, station/date aggregate scores, registered bootstrap draws, tail metrics, and the advancement verdict. Its saved report also includes all 28 fold-level deltas and station-level absolute proper scores and date counts. Candidate survival reconstruction differed by at most `5.00e-10` probability (due to output decimal formatting), CRPS reconstruction differed by **0.0**, and integer-bracket probability normalization error was at most `2.22e-16`. Verdict: `INDEPENDENT_OUTPUT_RECONSTRUCTION_PASS`.

Artifacts: `scored/PARENT_REPRODUCTION.json`, `scored/metrics.json`, `scored/manifest.json`, `scored/INDEPENDENT_OUTPUT_AUDIT.json`, and `scored/scored_rows.csv.gz`. Scored-row SHA-256: `55a48f98607743df6f3e034fa1d2ceafae1fa41c9b7540d82c19a39d41cd35ca`. Focused unit tests: **3 passed**; Python compilation and Git diff whitespace checks passed.

## Evidence limits and coordination

These 2026 development dates have been visible in prior C1+B studies. Contemporaneous task #40 (time-dependent forecast residual interactions) and #41 (C1/B reliability blending) evaluated different hypotheses on the same exposed decision surface. Their experiments do not constitute independent confirmation of this result and should not be used for post-hoc method selection. A separate reviewer needs to inspect the training-time feature and outcome availability constraints, especially weather-source version/receipt time and any station-date leakage, before committing an operational follow-up.

Only existing local data were read. All derived weather signals use the preexisting Stage-1 and accepted +30-minute LAV availability convention. Historical first-consumer-ready forecast timing has not been independently certified for all features. Original ACIS daily-high labels are a proxy; current Kalshi daily-high settlement rules can involve The Weather Company and exact event-specific observation identities and revisions. No market quote, bid/ask, fee, fill, payout, or executable trade test was performed. The saved logistic survival representation can be converted to normalized integer-temperature brackets, but this alone is not settlement alignment. No other worktree or protected input was edited.

One source reproducibility issue arose: the fresh Git worktree contains several frozen JSON blobs that have lost the original terminal LF and hence do not match the original frozen SHA/size declarations (e.g. C1 `folds.json`, B sidecar `B.MANIFEST.json`). The scorer explicitly reads SHA-pinned byte-identical originals from the preexisting full-history worktree **read-only**; it never rewrites source evidence or bypasses hash validation. Those exact bytes need to be published to an approved immutable store or clean committed artifact, or have their source reproducibility formally remediated, before an independent clean-room rerun. This procedural issue is a reproducibility blocker for an isolated reviewer, even though source identities and candidate result reconstruction passed locally.

Next, route the unchanged candidate architecture and identities for **independent fresh station-date, source-availability, and settlement-label confirmation**. The accepted-event 29-feature producer (#21) and prospective paired shadow/market evaluation (#11) remain the highest-priority operational gates. Do not replace the frozen C1+B baseline or claim an actionable market edge from this retrospective score. Researcher 5 task #42 can be classified as `development_scored` with a request for independent audit; the score is *not* a final accepted production decision.
