# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-09-07**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | Settlement-window alignment | `codex/settlement-window-alignment-v1` | classify every important label/observation/forecast component; implement only proven corrections; quantify rebuild scope; commit and push |
| 2 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |
| 3 | Documentation authority cleanup | `codex/documentation-authority-v1` | canonical documents installed, stale global instructions archived, validation passes, branch pushed |

## Dependency-ordered queue

1. **Finish and audit settlement-window alignment.**
   Determine whether civil-local versus Local Standard Time affects only running
   observations or also forecast aggregation, labels, and the broader panel.

2. **Finish collector acceptance before bulk collection.**
   The LAV adapter and frozen local plan exist, but no bulk run is authorized by
   code completion alone. Require real-source overnight-readiness evidence and a
   measured estimate. Obtain explicit approval before new Google Cloud spending.

3. **Integrate completed audited branches.**
   Reconcile, rather than blindly merge, the settlement-bound and residual-
   innovation branches. Update status, decisions, and the research index in the
   integration commit.

4. **Rebuild only proven affected derived data.**
   Do not regenerate immutable V6 history. If settlement alignment changes panel
   semantics, rebuild the smallest affected observation/feature/panel layers and
   establish a corrected comparator.

5. **Complete the selected additional-forecast tranche.**
   Preserve official source identities and gaps. Add new model families to the
   modeling table only after source and causal-availability gates pass.

6. **Predeclare station-aware modeling.**
   Test partial pooling and station-by-source behavior without post-hoc feature
   enablement. KDEN/NBM and KSEA/HRRR-residual are hypotheses requiring new or
   otherwise untouched confirmation, not automatic station overrides.

7. **Build the full intraday residual representation only on the corrected base.**
   If still scientifically justified, use observation-triggered residual level,
   persistence, tendency, time-to-settlement, and uncertainty effects. Do not
   repeat the rejected universal exact-05 coefficient.

8. **Compare frozen weather distributions with Kalshi.**
   Begin only after the weather model, settlement operator, and evaluation dates
   are frozen. Use executable prices and preserve a prospective holdout.

## Do not start or repeat

- Do not treat exact 05:00 as the project's canonical decision point.
- Do not impose raw `max_temp_so_far_f` or a post-hoc buffer as a hard floor.
- Do not use the legacy Open-Meteo rolling ridge as a causal benchmark.
- Do not adopt NBM globally or at KDEN from the exposed development result.
- Do not promote KSEA residuals from the exposed exact-05 result.
- Do not rerun immutable V6 full history for ordinary feature additions.
- Do not launch paid/cloud collection without the applicable approval and cost
  boundary.

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
