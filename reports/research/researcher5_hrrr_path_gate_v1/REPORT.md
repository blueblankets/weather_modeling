# Researcher 5 #51 — conditional HRRR forecast-path center correction

**Final classification: `DEVELOPMENT_SCORED`, `ADVANCE_FRESH_CONFIRMATION_ONLY` under the numerical preregistered development gates. NOT independently confirmed, NOT eligible for operational model promotion or trading.**

| Item | Frozen result |
|---|---:|
| Baseline | Original, unchanged C1+B 29-feature ridge and logistic survival |
| New mechanism | Station-specific 5-coefficient, date-weighted, *calibration-only* ridge head on existing A HRRR future-temperature path, active only in predeclared heating regime |
| Population | 42,657 original B OOF decisions / 814 station-dates / 28 folds / 8 stations |
| Frozen B equal-station/date CRPS | 0.913720244°F |
| New model equal-station/date CRPS | 0.897771527°F |
| Candidate − B CRPS | **−0.015948717°F (−1.7455%)** |
| Predeclared 3,000 station/date bootstrap 95% CI | **[−0.020377565, −0.011726608]°F** |
| Secondary 3,000 7-consecutive-station-date moving-block bootstrap 95% CI | [−0.021938732, −0.010908532]°F |
| Stations improving | 6 of 8 |
| Head-activated decisions | 16,852 / 42,657 = **39.51%** |
| Exact B fallback | 25,805 / 42,657 = **60.49%** |
| Point, station and tail safety gates | All PASS on previously exposed development rows |
| Original B parity | All 28 folds/42,657 keys, location max 2.203×10⁻¹²°F; CRPS 1.632×10⁻¹²°F; label and scale exact |
| Fresh confirmation dates | **0**; no source-certified real 29+B + A event producer or authoritative exact settlement outcome |

The experiment was registered under `experiments/registry/researcher5_hrrr_path_gate_v1.json` and committed as `ac28830` **before** the first candidate fit. Registry SHA-256 `4764818a6b31d61f00baebaad29d3692e544b46d7b0ccd30d8e35f804e6b5b45`, checked again against its immutable commit, the scored manifest, and the no-fit output auditor. One model, one retrospective score; no post-outcome gate or feature changes. New A information is genuine pre-issued *forecast valid-time geometry* but historical forecast receipt remains assumed, not certified.

## Evidence-based mechanism selection

Coordination: Researcher 6 #48 owns prequential out-of-sample nonlinear residual boosting on B; Researcher 2 #49 owns lagged station-observation/model residual memory; Researcher 7 #50 owns rejected nonlinear center plus calibrated width composition; Researcher 4 #45 owns chronological uncertainty-scale calibration. This experiment differs: it injects four **previously omitted, existing, outcome-free HRRR forecast-path features** only when the forecast anticipates remaining daytime heating, and trains a linear correction on B's out-of-training calibration predictions rather than on its in-sample training residuals. No novel forecast source, market price, external download, or new weather observation was used.

The original feature family A unconditional C1 ridge had already been scored and rejected overall (CRPS delta −0.006664°F, KBOS −0.04511°F, KLAX +0.00481°F). Before this experiment, an unsupervised B diagnostic showed that B absolute errors were 0.84°F when HRRR predicted its peak within 60 minutes, versus 1.59°F with peak more than 180 minutes ahead. This motivated a fixed, physically conditional gate rather than revisiting unconditional feature-family A. The gate and complete ridge formula are in the committed registry, not selected from this experiment's held-out outcomes.

## Station-level behavior

| Station | Test decisions | Station-dates | Candidate − B CRPS (°F) | 95% date bootstrap CI (°F) | Head-active decisions |
|---|---:|---:|---:|---|---:|
| KATL | 4,966 | 90 | −0.023029 | [−0.037578, −0.009282] | 2,075 |
| KAUS | 3,067 | 60 | −0.029099 | [−0.044908, −0.011931] | 1,272 |
| KBOS | 6,077 | 120 | −0.005477 | [−0.012455, 0.001035] | 2,229 |
| KDEN | 6,485 | 120 | **+0.003301** | [−0.006598, 0.012621] | 2,753 |
| KLAX | 6,835 | 124 | −0.024059 | [−0.032117, −0.015812] | 2,181 |
| KMSY | 4,577 | 90 | −0.032714 | [−0.050487, −0.013504] | 1,908 |
| KPHX | 4,325 | 90 | −0.023017 | [−0.032851, −0.012988] | 1,929 |
| KSEA | 6,325 | 120 | **+0.006505** | [−0.001755, 0.015093] | 2,505 |

The six improving stations satisfy the originally frozen count criterion. KDEN and KSEA regressed on point estimates but have station-specific lower confidence bounds below zero and point deterioration below +0.020°F, so the **registered station-safety rule mechanically passes**. Those losses are still scientifically important and may recur under genuinely unseen data. Do not silently drop them or claim each city improves.

Eleven individual station-fold means deteriorated. Notable regressions: KSEA fold 4 **+0.036229°F**, KDEN fold 1 +0.017950°F, KLAX fold 1 +0.013296°F, KSEA fold 3 +0.011883°F; smaller losses also occurred in KBOS folds 3–4 and KPHX fold 3. This candidate has more fold-level instability than the earlier rejected in-sample nonlinear development result, despite passing *its own* preregistered station aggregation. No station switch is justified by those exposed folds.

## Calibration, tails, time and uncertainty

| Safety metric | Candidate − B | Registered max degradation | Pass |
|---|---:|---:|---|
| p95 absolute location error | −0.03525°F | +0.25°F | Yes |
| Fraction of decisions with absolute error ≥5°F | −0.000375 (−0.0375 pp) | +0.010 (1 pp) | Yes |
| p99 per-decision CRPS | +0.03714°F | +0.25°F | Yes |

Decision-level location MAE improved from 1.26254°F to 1.24554°F, but p99 CRPS worsened slightly, so tail risk is not universally better. At integer temperature thresholds 65°, 75°, 85° and 95°F, descriptive Brier scores improved by approximately 0.000040, 0.000065, 0.000496 and 0.000166 respectively. These numbers use already exposed ACIS proxy outcomes, do not calibrate exact Kalshi contract bins and cannot establish future reliability.

Descriptive local-time effects on the original complete row universe: 05:00–09:59 −0.02222°F CRPS (44.3% head-active), 10:00–13:59 −0.02812°F (75.9%), 14:00–19:59 −0.00188°F (7.2%). The latter is expected because the registered physical gate disables the head after 15:00; the time splits are explanatory, **not independent statistical evidence or a basis for post-hoc retuning**. Fixed B logistic scale, continuous survival monotonicity and original B maximum-so-far location floor are retained. That inherited Page-2 floor is not a proven hard bound for the exact climate settlement operator.

The main preregistered 3,000-sample bootstrap resamples **station-dates**, never 15-minute rows as independent observations, with station-balanced averaging. An additional *seven-consecutive-observed-station-date* block bootstrap acknowledges serial dependence; its upper CI remains below zero at −0.01091°F. Its consecutive sampled dates can include gaps in the original accepted station event calendar, so this is a sensitivity analysis, not an exact seven-consecutive-calendar-day block. All uncertainty intervals summarize previously exposed 2026 folds, not independent confirmation.

## Training and source integrity

The scorer reads the original immutable C1+B source and original B OOF predictions at their pinned SHA-256 values, not another owner's dirty full-history worktree. Historical C1 metadata that Git normalized from CRLF to LF are recovered from clean committed Git blobs and checked byte-for-byte against original hashes. A/B source sidecars are read from this clean checkout only. A recovered historical B manifest contained an old absolute source pathname; the derived local-only adapter rewrites **only that path** after independently verifying original B CSV hash, and fails closed on wrong local source identities. No full-history rebuild, no source collector, and no protected manifest modification were performed.

The 28 original B ridge models are reproduced on their original earlier training dates and original calibration-selected alpha/scale, and every one of 42,657 test B location/scale/label/CRPS values is matched before candidate scoring. The extra head uses only original **calibration-period B errors** (not the same rows the B ridge trained on) with one weight per event date and L2 α=25, with no additional tuning or hidden test information. Every calibration label must satisfy the original assumed source policy `local event day end +24 hours ≤ first test decision`. All 28 folds passed this point-in-time test with **zero** excluded late calibration labels, consistent with the original 2-day test embargo. The original B model itself still uses its historical fitted training boundaries, including the earlier documented pre-calibration label timing issue; this experiment preserves that baseline and cannot retroactively certify its live fit timing.

The A sidecar's HRRR path is reconstructed solely from a historically assumed-available forecast cycle, not observed future temperature values. Source issue, first consumer receipt and parser-ready timestamps are **not** historical first-party certified. Fixed-LST event membership is preserved by Stage1, separate from civil-local decision time. Exact one-minute observation/Page-2 versus NWS CLI measurement and source revision semantics remain unresolved at KAUS/KDEN/KLAX. These facts prohibit operational source-availability or Kalshi-contract claims.

## Reproducibility and independent review

`scripts/research/score_researcher5_hrrr_path_gate_v1.py --preflight-only` verifies source hashes and the original A join but performs no fitting or score. `--score` is single-run, refuses an existing frozen output and retains original B on all non-gated rows. The output artifacts live in `scored/`, including 42,657 keyed and hash-pinned weather forecast rows and fold coefficients, metrics and manifest. `scripts/research/audit_researcher5_hrrr_path_gate_v1.py` independently reconstructs saved candidate survival/CRPS, checks all original B rows and threshold probabilities, enforces the **precommitted** registry SHA from `ac28830`, checks that the scored source hash still equals the executable script, and calculates the registered supplementary seven-date-block bootstrap. It returns `PASS_OUTPUT_ARITHMETIC_NOT_INDEPENDENT_TRAINING`, with **zero** maximum candidate CRPS reconstruction error. The no-fit audit does not reproduce training and is not a fresh model/label audit.

Separate read-only worker review found no critical candidate scoring/fold/label/time/scale defect. Its substantive findings have been addressed as follows: code/results must be committed and hash-bound; the exact preregistered byte identity is checked by the separate output auditor and result commit; the seven-date-block bootstrap is now in that audit artifact; and forward deployment still requires a different/explicit model-transfer and accepted A-event source contract. No repeated development fit was triggered by this review.

## Experimental prospective software compatibility — strictly not yet confirmatory

`SHADOW_TRANSFER_PROTOCOL.md` and `shadow/TRANSFER_FROZEN.json` extract last-fold station-specific head coefficients **without refitting** and overlay them on the existing final frozen all-history C1+B shadow model. This is an *explicit post-development transfer*, because full-history B coefficients are not the same as each of the 28 frozen fold-specific B ridges. It is **not** scientifically identical to #51's historical candidate and cannot inherit the numerical development result or be promoted automatically. The `shadow/RUNTIME_ATTESTATION.json` pins exact transfer and scorer identities. The supplemental `score_researcher5_hrrr_path_shadow_v1.py` uses the original 29 B feature/source receipt validator and requires the four A HRRR path fields to identify the **same actual HRRR forecast cycle**, with feature-ready <= decision time, raw byte hashes and source station/issuer/version checks. Missing A forecasts fall back exactly to B. It performs no fitting and never accepts input labels, market prices or outcome files.

The upstream task #21 accepted event-driven producer does **not** yet produce accepted, independently certified raw-to-B+HRRR-A real events. The shadow adapter explicitly emits `SOURCE_INTERFACE_ONLY_NOT_CERTIFIED` and never classifies those rows as real confirmation. End-to-end tests use locally created clearly synthetic receipts, verify deterministic output, B fallback, cycle mismatch and late-source rejection, and have no weather/outcome meaning. External settlement/outcome task #11, a genuinely new preregistered full-history forward model identity, independently certified source receipts and a fresh 75 all-station-date sample are still required. **Operational frozen C1+B remains unchanged.**

## Final decision

**ACCEPT #51 FOR FURTHER INDEPENDENT PROSPECTIVE CONFIRMATION AS A RESEARCH DIRECTION ONLY. Do not promote.** This is the first cleanly registered Researcher 5 candidate after rejecting #42's in-sample residual-preregistration mismatch, and it produced a material (~1.75%) retrospective improvement over original frozen B on all eight stations with all registered numeric gates satisfied. It is not evidence that the same magnitude will persist on untouched future dates. Negative stations and folds, assumed source availability, ACIS proxy label fidelity, and absent real accepted event streams remain open. Any operational model transfer or recency-specific coefficient update must be newly preregistered before opening future outcomes and audited by an independent reviewer. No verified trading P&L, no production model promotion, no downloads, and no cloud spending occurred.
