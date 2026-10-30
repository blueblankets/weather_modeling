# Next Actions

Status: **CANONICAL ACTIVE QUEUE**
As of: **2026-10-30**

This file contains only active, dependency-ordered work. Detailed history belongs
in research reports and the archive.

## Active workers

| Priority | Task | Branch | Completion condition |
|---:|---|---|---|
| 1 | LAV availability and downstream eligibility | `codex/additional-forecast-collector-v1` at `92973ba` | Full-root collection acceptance passed; establish historical first-publication/receipt semantics before causal use, and keep archive use retrospective-only until then |

## Controlled model experiment status

The planned C1-preserving adaptive discrete settlement head and its bounded
soft-prior successor have been evaluated on exposed retrospective development
data. The pushed successor at `codex/settlement-distribution-representation-v2`
(commit `775863a`) is independently audited and **REJECTED**: bracket RPS
improved overall (`0.08820` to `0.07852`), but KMSY worsened by `+0.00690`
(95% CI `+0.00302` to `+0.01086`) and tail RPS worsened by `+0.00475`, above
the frozen `+0.001` materiality limit. Full scope and diagnostics are in
`reports/research/settlement_distribution_representation_v2/REPORT.md`.

Do not rerun this head/soft-prior family on the exposed dates or proceed to a
center change on top of the rejected candidate. No replacement confirmatory
model experiment is authorized yet. Keep C1 as the comparator; a successor
requires a distinct, predeclared mechanism and untouched confirmation while
preserving the KMSY and tail safeguards. This closes only the tested arms and
scope; it is not a rejection of all future distribution research.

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

3. **Certify historical LAV availability before causal model use.**
   Full-root collector acceptance is complete on branch
   `codex/additional-forecast-collector-v1` at `92973ba`; the manifest still has
   `availability_certified=false`. Historical archive retrieval does not establish
   first-publication time. Use the archive for retrospective development only
   unless a source-bound availability rule is demonstrated.

4. **Obtain fresh Residual V1 confirmation.**
   Predeclare an untouched temporal or geographic confirmation set for the
   corrected current-run residual feature. The narrow retrospective gate reversal
   on exposed dates is not promotion evidence.

5. **Resolve the ASOS five-minute operator limitation.**
   Bind the one-minute Page-2, running five-minute climate-extremum, final CLI,
   and payout revision semantics before certifying any hard lower bound or exact
   settlement label.

6. **Evaluate LAV feature value only after the source gate.**
   The full archive is accepted, but causal availability is unproven. Do not use
   it as an as-of predictor until timing is bound. Any development screen must
   remain explicitly retrospective and preserve an untouched confirmation set.

7. **Predeclare station-aware modeling.**
   Test partial pooling and station-by-source behavior without post-hoc feature
   enablement. KDEN/NBM and KSEA/HRRR-residual are hypotheses requiring new or
   otherwise untouched confirmation, not automatic station overrides.

8. **Pursue a distinct, externally sourced signal for large center errors.**
   Review active source investigations and establish source timing and identity
   first; then preregister one candidate with untouched confirmation. TR V1
   failed its frozen gate (D014); do not retune its tested feature family or
   use its exposed dates for confirmation.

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
- Do not rerun or retune trajectory-state TR V1 on exposed 2025-09-01 through
  2026-06-29 decisions (D014).

The previous queue is preserved at
`docs/archive/NEXT_ACTIONS_pre_2026-09-07.md`.
