# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-10-29**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |
| 2 | NWS rawinsonde receipt feasibility | `codex/nws-upperair-profile-source-v1` | complete the bounded 24-hour capture, retain the terminal integrity audit and deterministic metadata-only source manifest, and decide whether any same-day KATL/KMSY test is justified |
| 3 (blocked dependency) | Event-driven C1+B producer | `codex/event-driven-c1b-shadow-producer-v1` | obtain a clean handoff of the raw-source 29-feature builder, then emit replayable, hash-bound accepted events under the frozen event schema |

## Adaptive distribution experiment status

The head-only stage in the September queue has since been evaluated on the
corrected C1 population. The 49-field settlement-aware head and its soft-prior
successor both improved pooled scores but failed the frozen KMSY safety gate;
the successor also failed the tail-regression limit. Independent audits
reproduced both. A local-time/GEFS-bin residual-PMF refit was stopped before
fitting as a duplicate. Do not repeat or retune these adaptive-head families on
the same exposed dates. A future candidate requires genuinely new causal
information or untouched confirmation, a separate predeclaration, and the same
station and one-sided-tail safeguards. Do not start a center change on top of a
rejected head.

Any future source-feature score also depends on task #21 emitting accepted
event-time C1+B inputs from a clean upstream source-builder handoff. A raw
collector receipt alone is not a model-input acceptance event. Task #25 may
complete its source-feasibility decision while #21 is blocked, but must not
start a scored feature test without that dependency and a separate experiment
registration.

## Dependency-ordered queue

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
- Do not fit or tune another adaptive discrete settlement head on the exposed
  corrected-C1 population; the two scored candidates failed station/tail gates
  and the proposed two-regime successor was a pre-fit duplicate.
- Do not treat the 392-row Innovation V2 diagnostic or nine-row NBM ridge result
  as a complete corrected-window experiment.
- Do not rerun immutable V6 full history for ordinary feature additions.
- Do not launch paid/cloud collection without the applicable approval and cost
  boundary.

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
