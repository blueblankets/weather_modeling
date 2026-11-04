# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-09-11**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Experiment coordination integration (not a research experiment)

The `codex/multi-agent-experiment-safety-v1` branch introduces a local agent
board and candidate/evaluator contract; it has not modified the accepted model
or authorized trading. The project owner must independently review the branch
and, before any **genuinely sealed** evaluation, provision an isolated CI or
private GCS evaluator whose credentials, labels, rows, fold dates, storage
location, and hidden data are inaccessible to experiment workers. Configure a
strict cloud-cost ceiling and evaluator-only submission/version ledger; audit
the full boundary and submission budget in that private environment. Until
then, local mock results are plumbing tests, never promotion evidence.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |

## Authorized controlled model experiment

1. **Freeze C1 and isolate an adaptive discrete settlement head.**
   Use the authoritative corrected RPS `0.08820`, identical C1 centers, folds,
   labels, and row eligibility. Fit integer-settlement probabilities with only
   causal weather, observation, trajectory, forecast-state, station, and regime
   inputs. Evaluate late-day calibration explicitly and reject the candidate if
   pooled improvement hides material station regressions.

2. **Change the center only after the head result is frozen.**
   Preserve the accepted head and separately test a station-aware center using
   existing forecast/LAV/observation trajectory evidence. Report head-only,
   center-only, and combined effects without adding oracle fractions.

## Dependency-ordered queue

**Researcher 5 task #42 confirmation dependency (branch-only, November 2026):**
after task #21 supplies an independently accepted receipt-stamped raw-to-29-feature
event and task #11 binds settlement-correct new outcomes, retain the original
nonlinear overlay as a shadow-only **research control** alongside frozen C1+B.
The original #42 registered OOF-residual hypothesis is **REJECTED for advancement**
because its implemented in-sample training target failed independent registration
compliance (task #46). Any compliant cross-fitted candidate needs a **new precommitted
experiment and genuinely untouched 75-date all-station confirmation**, using the
same or stricter frozen gates. The tested deployment adapter is currently
`SOURCE_HASH_READY_INTERFACE_ONLY_NO_CONFIRMATION`; the evaluator reports 0/75
eligible dates. Require independent audit of time availability, outcome
operator, training cutoffs, regressing folds, and versioned model/source hashes
before promotion. Do not tune the 28 already exposed development folds.

**Researcher 5 #51 conditional HRRR-path follow-on:** Numerical historical
development gates passed on 42,657 exposed frozen B keys, but the test contains
no fresh receipt-certified source events. Task #21 must extend its raw-to-29 B
producer to produce A's four HRRR forecast path columns from the **same
receipt-stamped, parser-ready HRRR cycle** used by B, and verify upstream
raw-to-feature lineage before any new shadow row is eligible. Task #11 must
independently bind versioned authoritative weather outcomes. The no-fit
`researcher5_hrrr_path_gate_v1/shadow` transfer demonstrates compatibility only,
and is *not* the exact historical OOF model because it uses the all-history B
coefficients; a genuinely new preregistration and 75 complete eight-station
unseen dates are required for promotion consideration. Do not disable KDEN or
KSEA after their exposed regressions, or tune a new gate against these scores.

**Closed distinct Researcher 5 experiments #56 and #63:** #56's signed
HRRR-path×GFS/GEFS displacement center correction failed its required practical
station-date and KSEA safety gates. #63's no-fit equal-weight NWP forecast
geometry mixture worsened weather CRPS in all eight stations; a descriptive
early-day benefit must not become a post-hoc gating rule on the same exposed
dates. Stop further sweeps, fitting or rerunning on these 42,657 historical
decisions without a genuinely new preregistered question and preferably new
untouched dates. Retain accepted B unchanged and keep #51 only for independent
future source-certified confirmation; #42 remains rejected for preregistration
noncompliance. Task #21 still owns native raw-to-29 B accepted-event producer;
if needed for #51 future work, source- and extractor-attested same-cycle A HRRR
path derivation requires its own honest upstream proof. Task #11 still owns
source-correct, settlement-correct outcome/quote and latency execution proof.

**Researcher 5 #64 is rejected, not a deployment candidate.** Its
chronological T-fit/last-ten-V-validation gate reduced #51's 11 adverse folds
to one, but the full historical paired CRPS benefit was only −0.008721°F,
short of the locked −0.010°F minimum. Do not retune the V period, safety
criteria, station flags or HRRR path basis using the exposed 42,657 folds.
Retain #51 for genuinely new confirmation only; accepted C1+B remains
unchanged. Native #21 event manifests bind original event bytes but do not
carry the model_input `feature_lineage`; original event JSON is necessary to
prove an A HRRR path cites the same `source_id`, forecast cycle and raw SHA as
B. #21 receipts also lack the legacy #51 `parsed_ready` and `feature_ready`
timestamps: never fabricate them or claim the two protocols are equivalent.
The first real accepted same-cycle B+A event and authoritative #11 outcome
remain blockers to actual prospective evaluation.

**Downstream native #21 source-format compatibility (Researcher 5, no fit):**
`scripts/research/verify_researcher5_native_hrrr_shadow_v1.py` now verifies a
declared accepted event's original `event_json_path` and canonical event ID,
rechecks original 29-feature B lineage and raw-source SHA/cycle/receipt fields,
then checks a separately hash-bound HRRR A extractor/ready-time record without
fabricating the legacy #51 parser stages. It computes an explicitly unconfirmed
B + #51 transferred-head paired forecast for research-only inspection, and
falls back exactly to B when A is explicitly missing. This does **not**
authenticate producer receipts or ledger, validate real source-to-feature
derivation, obtain a new accepted event, or add #51/#64 to the operational
#47 first cohort. Full contract and tests:
`reports/research/researcher5_hrrr_calibration_split_v1/NATIVE_21_A_BRIDGE_HANDOFF.md`.

**Researcher 5 #68 and #71 development decisions (November 4, 2026):**
#68 issued HRRR supplemental future cloud/moisture change was rejected after
one complete B OOF score: −0.008980°F versus unchanged −0.010°F practical gate,
9 adverse folds, 6/8 stations improve, KDEN/KSEA regress. Source proof
62,472/62,472 historical assumed-issued paths; true first-receipt unknown.
#71, independently preregistered before #68 outcome, tested *issued hourly
HRRR temperature heating-rate curvature*, likewise rejected at −0.007413°F,
9 adverse folds, KDEN/KSEA losses, 6/8 station improvements, with 30,053/42,657
exact B fallback decisions. Its initial partial in-memory scoring invocation
was interrupted and the same unchanged frozen scorer then completed: disclose
the two invocations as a strict one-attempt protocol deviation. Do not use
either result to choose a station, daytime cutoff, activation policy, or
new cloud/curvature mechanism on these already-exposed original folds.
#51 remains an unconfirmed historical lead and frozen C1+B remains the model.

**R5-owned source-integrity bridge completed separately:** clean branch
`codex/researcher5-native-ledger-attest-v1` at `4cc68f9` extends the previous
#64 native #21 A research adapter with read-only **actual EVENT_LEDGER +
SHADOW_RUN + model-ledger replay and artifact-hash checks**. Seven tests passed
using actual #21 producer `process_event()` on disposable synthetic sources.
This is stronger *local acceptance proof* than trusting a declared accepted
manifest, but **not authentic source-first-receipt timing, raw→29/A correctness,
new frozen #51 prediction-model training identity, new accepted real input or
#11 outcome/market binding**. #47 already owns immutable append/restart and
delayed outcome supervision. Do not duplicate it or add #51 to the current
frozen B+#45 first cohort after its first accepted event. Next meaningful gate:
require #21 owner-verified real same-cycle raw-to-29 + actual HRRR A extractor
ready timestamp and authenticated receipt; require #11 exact authoritative
operator outcome and settlement/quote lineage on genuinely unseen dates before
any independent #51 improvement claim. Coverage presently zero.

1. **Recover the 32 missing Innovation V2 source records.**
   Recover genuine source-bound GFS plus all 31 GEFS-member records for the
   KDEN 2026-07-16 ledger row, validate their immutable identities, and rerun all
   393 original keys under the already-fixed method. Do not retune against the
   exposed July-August dates or reduce the full ledger to the 392-row diagnostic.

2. **Repair NBM corrected-window source coverage.**
   Collect or recover the missing fixed-LST valid hours in a new version while
   retaining all source-certificate gates. The current 43-date / nine-ridge-row
   result is a source-coverage NO-GO and cannot support promotion.

3. **Finish collector acceptance before bulk collection.**
   The LAV adapter and frozen local plan exist, but no bulk run is authorized by
   code completion alone. Require real-source overnight-readiness evidence and a
   measured estimate. Obtain explicit approval before new Google Cloud spending.

4. **Obtain fresh Residual V1 confirmation.**
   Predeclare an untouched temporal or geographic confirmation set for the
   corrected current-run residual feature. The narrow retrospective gate reversal
   on exposed dates is not promotion evidence.

5. **Resolve the ASOS five-minute operator limitation.**
   Bind the one-minute Page-2, running five-minute climate-extremum, final CLI,
   and payout revision semantics before certifying any hard lower bound or exact
   settlement label.

6. **Complete the selected additional-forecast tranche.**
   Preserve official source identities and gaps. Add new model families to the
   modeling table only after source and causal-availability gates pass.

7. **Predeclare station-aware modeling.**
   Test partial pooling and station-by-source behavior without post-hoc feature
   enablement. KDEN/NBM and KSEA/HRRR-residual are hypotheses requiring new or
   otherwise untouched confirmation, not automatic station overrides.

8. **Build the full intraday residual representation only on the corrected base.**
   If still scientifically justified, use observation-triggered residual level,
   persistence, tendency, time-to-settlement, and uncertainty effects. Do not
   repeat the rejected universal exact-05 coefficient.

9. **Compare frozen weather distributions with Kalshi.**
   Begin only after the weather model, settlement operator, and evaluation dates
   are frozen. Use executable prices and preserve a prospective holdout.

## Do not start or repeat

- Do not treat exact 05:00 as the project's canonical decision point.
- Do not impose raw `max_temp_so_far_f` or a post-hoc buffer as a hard floor.
- Do not use the legacy Open-Meteo rolling ridge as a causal benchmark.
- Do not reuse the shifted weather-bracket formulas `1-S(c-1)`,
  `S(f-1)-S(c)`, and `S(f)`.
- Do not adopt NBM globally or at KDEN from the exposed development result.
- Do not promote KSEA residuals from the exposed exact-05 result.
- Do not promote corrected Residual V1 without fresh confirmation.
- Do not treat the 392-row Innovation V2 diagnostic or nine-row NBM ridge result
  as a complete corrected-window experiment.
- Do not rerun immutable V6 full history for ordinary feature additions.
- Do not launch paid/cloud collection without the applicable approval and cost
  boundary.

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
