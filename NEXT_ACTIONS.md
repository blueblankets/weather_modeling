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

**Downstream prospective measurement implementation (task #47):**
`codex/researcher4-width-prospective-v1` now implements the optional
hash-bound #21 accepted-event consumer, immutable C1+B+width captures,
delayed source/version-certified outcome matching, and frozen 75/90-day
successor evaluation. See `reports/research/researcher4_width_prospective_v1/`
for protocol, runbook and readiness audit. Its local live event/outcome count
is zero; the original Sept 2026 frozen horizon cannot be backfilled. After
#21 delivers a real event, run the downstream scanner/monitor and preserve
all journal/source artifacts. #11 independently binds accepted final label
operator/source/revision. First fresh evidence requires the new fixed
90-day capture window + 7-day label grace, 75 complete dates, station/tail/
calibration gates and independent source audit. **Do not promote #45** based
on historical weather scores or synthetic smoke tests.
The successor foreground operational route is now
`scripts/research/run_researcher4_width_service_v1.py once|watch`;
it freezes #21 producer identity before any capture, processes delayed #11
certificates after accepted forecasts, recovers idempotently on restart,
reports missed/late events and stores the capture journal in shared
`data/raw` rather than in an ephemeral worktree. See the updated runbook.
Do not claim that the watcher is already running, or substitute a fake
source-ready certificate for the blocked #21/#11 upstream handoff.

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
