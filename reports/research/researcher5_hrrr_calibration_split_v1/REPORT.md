# Researcher 5 #64 — Split-calibration HRRR-path reliability gate

**Final registered verdict: REJECT / NO_ADVANCE.** The split-calibration gate sharply reduced the number and severity of fold regressions but did **not** reach the unchanged practical improvement threshold against the original frozen 29-feature C1+B weather model. Do not loosen the precommitted validation threshold, selectively activate KDEN or KSEA, or promote the candidate. Frozen C1+B remains unchanged. Original #51 remains a distinct promising, exposed-development-only candidate; original #42 remains rejected for preregistration noncompliance; signed #56 and NWP-mixture #63 remain rejected.

## Precommit protocol and exact source contract

New registry `experiments/registry/researcher5_hrrr_calibration_split_v1.json` was committed and pushed at **`c21069d` before any candidate fit**, SHA-256 `8b7763c6b9e94dd446548de93d0eb7ba3bb4c53b8c94a89e3107d30b00440696`. Scorer and five synthetic unit tests were frozen separately before score at **`dc6702c`**. The original #51 physical HRRR forecast-path gate, five feature scaling, α=25, no-intercept calibration ridge, correction ±1°F, station-specific B logistic width, and maximum-so-far location floor were unchanged. The experiment changes **only whether each fold's trained head is activated**, determined using date-separated calibration results before the test starts.

For each original frozen B station/fold, identify all calibration rows whose event label is assumed published (end of local event day +24h) at or before the **first original test decision**. `T` is all but the final ten distinct eligible calendar dates; `V` is the last ten dates. Require at least 15 earlier T dates (so original KLAX folds 1/2 must exactly fall back to B), and fit the HRRR head on T residuals relative to B's existing out-of-training predictions using equal-date weights. Apply to V *without refitting*, then turn it on for the full outer test fold **only** when V CRPS improves on average by at least 0.005°F, ≥7/10 V dates improve strictly, each chronological five-date half improves on average, and ≥5 V dates contain a physical-gate-eligible decision. Otherwise use exact B for the whole test fold. B's original alpha and scale selection still uses its complete original calibration period as before; **V is independent of the new head fitting, not untouched by frozen B's model selection**.

Historical A/B same-HRRR-cycle forecast provenance was independently rechecked on **55,673 required calibration/test keys**, against the existing label-free **62,472-key** original source proof from #56. The four signed A path values and first three B model offsets are matched with their original issued HRRR forecast cycle, and source input hashes are pinned. This proves consistency with original **assumed issuance availability**, not true first local receipt, parser-ready/feature-ready time, authoritative settlement version, or trading feasibility. No new data, forecasts, quotes or observations were collected or downloaded.

## Frozen OOF result (all original dates, no dropped rows)

| Metric | Frozen B | Candidate #64 |
|---|---:|---:|
| Equal-station/date CRPS | 0.913720244°F | **0.904999038°F** |
| Candidate minus B CRPS | — | **−0.008721206°F** (−0.9545%) |
| Station/date 3,000-bootstrap 95% CI for paired delta | — | **[−0.011050254, −0.006403145]°F** |
| Seven-consecutive-observed-station-date 3,000-bootstrap 95% CI | — | [−0.012154836, −0.005295156]°F |
| Original 28 station folds | 28/28 | 28/28; **9 active, 19 exact-B** |
| Original B decisions | 42,657 | **42,657, exact key parity** |
| Distinct station-dates | 814 | 814 |
| Physically head-active test decisions | — | 5,518 / 42,657 (12.9%) |
| Exact B fallback test decisions | — | 37,139 / 42,657 (87.1%) |
| Station point improvements | — | **6/8** (KBOS/KDEN exactly unchanged) |
| Original p95 location error, ≥5°F error rate and p99 CRPS tail safety | — | PASS |
| Registered additional fold-risk guard | — | PASS, only **1** fold > +0.005°F; worst +0.010094°F |
| **Unchanged primary practical threshold** | — | **FAIL**: requires at least −0.010°F |

All original B locations, labels, logistic scales and weather CRPS reproduced before candidate scoring to a maximum error of 2.203×10⁻¹²°F (location), 1.632×10⁻¹²°F (CRPS), and exactly zero (scale/label), preserving the original accepted 28 folds. The candidate improves substantially on many activated folds but the conservative no-fit selection rejects most folds. The registered **overall advancement rule fails** despite a negative bootstrap interval and safer folds. Neither a statistical negative CI alone nor station/tail pass can waive the minimum practical benefit.

## Stations, folds, time regimes and calibration

| Station | Paired CRPS difference vs B (°F) | Date-bootstrap 95% CI (°F) | Interpretation |
|---|---:|---|---|
| KATL | −0.015478 | [−0.025295, −0.006244] | Two folds active, third B fallback |
| KAUS | −0.014282 | [−0.022954, −0.005545] | First fold active, second B fallback |
| KBOS | **0.000000** | [0, 0] | All folds B fallback; no gain/loss |
| KDEN | **0.000000** | [0, 0] | All folds B fallback; #51 regressions avoided but no gain |
| KLAX | −0.017531 | [−0.022872, −0.012153] | Short-support first two folds B fallback; last two active |
| KMSY | −0.010532 | [−0.020750, −0.000335] | Last fold active |
| KPHX | −0.010857 | [−0.016785, −0.005314] | First fold active |
| KSEA | −0.001090 | [−0.006768, +0.004856] | Second/third active; third **regresses** +0.010094°F |

Only one individual fold regressed at any positive level: **KSEA fold 3 +0.010094°F**, despite its validation head activating from seven past-date improvements. This is a valuable warning that ten short, serially dependent calibration dates cannot guarantee out-of-sample performance; avoid interpreting the selection rule as an independent 95% test. KSEA fold 4 and all KDEN folds fall back to B, resolving most prior #51 fold harms but also losing much of the material signal. Original #51's development CRPS delta was −0.015949°F, versus −0.008721°F here. Their +0.007228°F difference on **the same exposed** rows is a descriptive comparison only, not an incremental independent test or a reason to retune #64.

The 65/75/85/95°F Brier scores all improve slightly relative to B (65: 0.019754→0.019701, 75: 0.021550→0.021371, 85: 0.020526→0.020415, 95: 0.002676→0.002616); the fixed original B logistic scale remains unchanged. Tail differences: p95 absolute location error **−0.00599°F**, ≥5°F absolute error frequency **+0.0000938** (a slight worsening), and p99 per-decision CRPS **+0.02976°F** (slightly worse), all within original registered safeguards. Descriptive local-time CRPS deltas are −0.01152°F (05–09), −0.01614°F (10–13), and −0.00102°F (14–19), with physical/fold activation concentrated before 14:00. These are already exposed outcomes; no times, thresholds, or city switches were selected from these diagnostics.

## Reproducibility, code review, and operational implications

`scripts/research/score_researcher5_hrrr_calibration_split_v1.py` is the single locked development scorer. Its `--preflight-only` mode verified all original pinned inputs and original source proof without a candidate score, and `--score` refuses an already existing scored manifest. It fits only the T head using original B calibration locations and labels, keeps V strictly validation-only, and retains the original test universe unfiltered. All candidate scored rows, fold T/V supports and chronological selection decisions, numerical safety metrics and hashes are in `scored/`. A separate `scripts/research/audit_researcher5_hrrr_calibration_split_v1.py` reconstructs the **42,657** saved candidate CRPS values and probabilities (max error 0), verifies exact B fallback on 37,139 rows, original B identities, precommitted registry and scorer SHA, and seven-day block uncertainty. Five focused synthetic tests cover input availability, short calibration periods, T/V isolation, active/inactive physical gating and immutable preregistration; all passed. This no-fit check is **not independent retraining** and does not create a new holdout.

**#64 is REJECTED** under its own frozen improvement rule. It must not be attached as a deployable future candidate or used to alter current #51. Its 9-head selection and exact fallback implementation are retained as a controlled negative development experiment. #51 remains Researcher 5's stronger numerical development candidate, but has KDEN/KSEA and fold regressions, source-availability assumptions, and no fresh source-certified acceptance dates; its transferred all-history B+last-fold head is structurally different from the original OOF model and does not inherit #51's historical score.

The next scientifically defensible high-value action is not further threshold search over these same 42,657 repeatedly exposed outcomes. Source owners #21 and #11 must establish a receipt-stamped raw-to-29 B + **same-cycle HRRR A** derivation and the authoritative weather/settlement/quote binding, followed by genuinely untouched station-date evidence. Current #21 event envelopes preserve raw feature lineage in the original event JSON but **omit it from the accepted manifest**, and do not provide #51's legacy parser/feature-ready timestamp contract. Any downstream #51 native event bridge must verify the immutable original event and A source ID/cycle/raw hash, not fabricate those timestamps. Frozen operational C1+B remains the sole baseline and no trade or production update is justified.

**Post-score, no-fit integration handoff:** The separate `NATIVE_21_A_BRIDGE_HANDOFF.md` now documents an implemented, standalone research-only native #21 declared-accepted-event + source-bound A record verifier and B/#51 frozen-transfer scorer. It cryptographically checks the original accepted-manifest-bound event JSON, exact B feature lineage and A source ID/forecast cycle/raw SHA, native receipt and A extractor/ready time, and exact B fallback. Synthetic fixture tests pass; no actual #21 source event or #11 label is accessible, and native accepted-event ledger authenticity/feature derivation remain upstream. It does not implement, rescore or promote rejected #64, and does not claim #51's OOF skill for the transferred B coefficients.
