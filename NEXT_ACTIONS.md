# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-11-05**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | Additional forecast collector | `codex/additional-forecast-collector-v1` | live real-source smoke, forced interruption/resume, corruption recovery, idempotence, endurance test, measured runtime/storage estimate, and safe launch recommendation |
| 2 | RRFSv1 temperature source feasibility | `codex/rrfs-operational-temperature-feasibility-v1` | preserve the completed 2026-10-29 00Z pre-implementation parallel TMAX audit covering f01-f32; NCO confirms the 2026-11-03 12Z operational transition, and a Nov 4 00Z production cycle now has verified f06-f32 coverage spanning all eight Nov 4 fixed-LST target windows from the observed `/prod/rrfs.YYYYMMDD/CC/` layout, locally retrieved before the earliest target interval; Nov 4 06Z/f006 and f007 production fields were locally received from S3/NOMADS at 10:10Z and 10:51Z, about 50 and 69 minutes before their respective 11-12Z and 12-13Z intervals; these same-cycle receipts are not first-public or accepted-input proof; after the upstream C1+B event-schedule/producer clean handoff, establish recurring accepted-input receipts before eligible event-driven decisions; do not score before the canonical schedule and a separate one-feature predeclaration are fixed |

**Current collection direction:** public-source collection is authorized under
the supplied continuous-experiment prompt, within its source, cost, storage, and
rate-limit boundaries. The separately bounded Nov 5 12Z RRFS observer is
scheduled to begin at 13:45Z; preserve its frozen config and do not duplicate its
requests. The Nov 4 18Z index watcher was stopped before its frozen cutoff; its
partial ledger is not a completed availability trial.

## Next model experiment

Choose a materially distinct hypothesis from the active P1/P2 research paths,
using causally available inputs and exact C1+B fallback where appropriate.
Do not repeat the rejected discrete-head / soft-prior family; its audited result
is indexed in `reports/research/INDEX.md`. Brainstorming and source-feasibility
work can proceed immediately. Create, commit, and push the experiment
registration before the first candidate score. Researcher 3 should not duplicate
the R1-owned NDFD task #13 or R2-owned event producer #21; the bounded GOES FSC
sample on #99 currently supports no model score.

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
- Do not treat the 392-row Innovation V2 diagnostic or nine-row NBM ridge result
  as a complete corrected-window experiment.
- Do not rerun immutable V6 full history for ordinary feature additions.
- Do not launch paid/cloud collection without the applicable approval and cost
  boundary.

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
