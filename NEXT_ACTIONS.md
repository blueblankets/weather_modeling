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

**Recent independent model-development confirmation gate (task #45):**
The frozen C1+B chronological online-width study reports a 0.013605 F CRPS
gain on exposed dates and passes its preregistered *development* gate. Preserve
the hashed prefit state and disabled-by-default shadow adapter. Once task #21
has an accepted 29-field event forecast with actual source and consumer
readiness timestamps, append this candidate as a parallel prediction and
accumulate genuinely unseen station/date outcomes under #11. Independent
review must bind event-specific labels, check midday/KDEN adverse regimes,
station and tail calibration, and source timestamp eligibility. Do not merge
the width adapter into the live model on this retrospective score alone.

**Researcher 7 composition lead (task #50, branch-only):**
The frozen no-fit #42-center + #45-width combination passes its development
numerical gate on exposed ACIS-proxy rows (0.883200F CRPS vs B 0.913720F,
#42 0.896832F, and #45 0.900116F). #42 has since been formally rejected for
registration mismatch, so this composition cannot be treated as an approved
model. Wait for the distinct, compliant OOF nonlinear candidate to be frozen
and for #21/#11 to provide real accepted event/label evidence; any future
combination requires a new registration and independent future evaluation.
Do not schedule duplicate #42/#45 audits or re-score task #50's used dates.

**New protocol-cleaner center/width development candidate (task #53):**
Researcher 7 combined frozen #48 prequential OOF nonlinear center and #45
online calibrated width without fitting or tuning. On the identical exposed
42,657 B decisions, CRPS improved to 0.888662F versus B 0.913720F, #48
0.901758F and #45 0.900116F, passing both predeclared incremental and safety
gates. Preserve its frozen code/source hashes, review #48 chronology/source
contract through its ONE assigned independent review, and prioritize real
source-ready 29-feature events (#21), bound outcomes/quotes (#11), and
untouched future paired confirmation. Midday vs #48 and several 30-day
station-folds regress; no post-hoc station/time switches. This is branch-only
research; do not change the active model.

**Recent new feature/shape tests (tasks #54 and #59):**
Task #54's direct C sidecar five-minute observation trajectory B29+C4
prequential residual booster failed the frozen incremental comparison to
#48 B29-only center (0.901877F vs 0.901758F), despite 97.65% C coverage;
do not retune from exposed dates. Task #59's no-fit transfer of earlier
calibrated #55 asymmetry to #53 prequential center and online width achieved
**0.873262F** CRPS but failed its independently frozen central 90% interval
coverage deterioration gate (90.47% baseline #53 to 88.46% triple combination).
Preserve both as registered development findings; do not loosen #59's
calibration gate, select time bands or switch cities post-score. Keep #53's
0.888662F center+width as the best numerically passed cleaner-model candidate,
subject to #48 component review and real future #21 accepted events/#11
source-certified labels/quotes. Do not promote any of these historical proxy
models to active trading.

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
