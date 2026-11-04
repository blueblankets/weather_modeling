# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-11-04**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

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

1. **Recover the 32 missing Innovation V2 source records.**
   Recover genuine source-bound GFS plus all 31 GEFS-member records for the
   KDEN 2026-07-16 ledger row, validate their immutable identities, and rerun all
   393 original keys under the already-fixed method. Do not retune against the
   exposed July-August dates or reduce the full ledger to the 392-row diagnostic.

2. **Repair NBM corrected-window source coverage.**
   Collect or recover the missing fixed-LST valid hours in a new version while
   retaining all source-certificate gates. The current 43-date / nine-ridge-row
   result is a source-coverage NO-GO and cannot support promotion. A separate
   source-only branch verified one Nov 3 12Z post-scheduled-transition QMD
   field and matching public bytes, but did not establish its RRFS/REFS
   contributors or downstream accepted-input time. Two bounded MDL dashboard
   route audits (through 2026-11-04 07:09Z) still selected a Nov 2 12Z page for
   the Nov 3 12Z target while it was inside the rolling 24h selector, so that
   route is not usable run-specific evidence. The MDL v5.1 matrix lists RRFS
   09Z, RRFSX 06Z, and REFS 06Z as expected inputs for a 12Z NBM issuance, but
   this schedule does not establish what entered the QMD field. An NCO SDM
   administrative message confirms upstream RRFS/REFS operational implementation
   effective at 12Z Nov 3, but not the exact NBM contributor set or downstream
   acceptance. Obtain a separate run-level contributor record and production-side
   accepted-input receipt for the target run; preserve the 18h versus 24h
   target mismatch before any new feature preregistration or score access. This remains behind
   P0 tasks #21 and #11 on the coordination board.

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
