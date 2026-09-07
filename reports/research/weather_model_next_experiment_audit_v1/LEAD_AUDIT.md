# Lead audit of Luna Max weather-model research audit v1

Date: 2026-09-06

Status: **PARTIAL PASS FOR EVIDENCE PRESERVATION; NO-GO FOR MODEL EXECUTION**

## Accepted work

- The six pre-existing untracked scripts/report families were preserved rather
  than overwritten or silently promoted.
- Their exploratory status and the non-authoritative ACIS label limitation are
  now explicit.
- The diagnostic CSVs reproduce, and the committed deliverable/input hashes in
  the audit manifest match the current bytes.
- The claimed existing focused suite independently reproduces: 74 passed and
  17 pre-existing resource warnings.
- The NBM attempt did stop before scoring at the source-recheck/evaluator input
  identity comparison. No NBM score was fabricated.

## Corrections

1. KATL fold 1 contains 29 unique exact-05:00 decisions on 29 of its 30 test
   dates, not 116 decisions. The 116 figure is threshold-expanded and cannot be
   used as an exact-decision count.
2. This checkpoint initially classified the legacy comparison as causally
   unverifiable. The follow-up `legacy_openmeteo_validity_v2` audit resolved
   the construction by exact API replay and classified the benchmark as a
   hard drop: its full-day stitched inputs contain post-decision information.
3. The 74-test command exercises existing NBM, adapter, and V5 trainer tests.
   It does not directly test the three newly preserved diagnostic programs.
4. The source-ablation manifest contains machine-specific absolute paths and
   does not itself bind the config, all eight training views, program, and
   output hashes. Its CSV reproduction is useful, but the artifact remains an
   exploratory diagnostic rather than a portable experiment package.
5. Source-ablation C0-C3 replace V5 `remaining_max` values with reconstructed
   full-local-day maxima. On the 1,949 exact-05:00 join, full-day and retained
   remaining maxima differ on 28 HRRR rows and 88 GFS rows; the largest GFS
   difference is 21.87 F. Comparisons among C0-C3 still isolate their declared
   full-day source substitutions, but C0 must not be called an exact V5-input
   reconstruction.

## Incomplete requested scope

The worker did not complete the requested external NOAA product feasibility
audit, the geographic-v2/V6 grid/interpolation/product decomposition, or a
quantified trajectory/run-revision coverage analysis. It marked MOS, LAMP,
probabilistic NBM, and NDFD as merely absent from the repository. Absence is
not the same as an archive/capability finding.

The first missing portion is completed in `EXTERNAL_SOURCE_FEASIBILITY.md`.
The geographic extraction decomposition remains unresolved and is not needed
to run the residual-only experiment. It remains required before any broad
geographic-v2 migration.

## Model-experiment decision

The residual feature family remains the smallest sensible next experiment,
but the worker's first predeclaration was not executable: it had the wrong
05:00 count, no single primary metric, no advance/reject rule, no paired
comparator reconstruction rule, and incomplete residual missingness handling.
The corrected predeclaration resolves those points while preserving the
experiment as retrospective and non-settlement-authoritative.

Do not run it until the corrected design is separately committed and reviewed.
