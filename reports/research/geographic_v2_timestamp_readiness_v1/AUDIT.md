# Lead audit: geographic-v2 timestamp readiness

Accepted on 2026-09-06 for offline source characterization. This completes the
Luna Max implementation, worker handoff, independent lead audit, and local
repair loop. It does not authorize or report a model evaluation.

## Answer to the timestamp question

Geographic v2 retains recorded NOAA GRIB/index Last-Modified timestamps,
retrieval timestamps, ETags, and byte-integrity evidence for HRRR and GFS.
The earlier configured-publication-delay finding belongs to the separate V6
source lineage. Extending that finding to geographic v2 was incorrect.
Recorded Last-Modified metadata does not establish contemporaneous receipt by
the research system, and retrieval time must not be substituted for it.

This audit establishes neither the cause of earlier model performance nor
whether additional forecast families improve it. No model was fitted or
scored. Such a claim needs a separately declared, comparable model experiment.

## Independent evidence and repairs

- All 42 input files match the fixed source manifest. The inventory contains
  48,480 unique jobs: 48,475 complete, five unresolved. The 53 historical error
  rows are not 53 unresolved jobs; 44 unique failed jobs later recovered.
- The eight target snapshots contain 465,360 rows. Luna's machine validation
  had this correct; its written handoff and workflow incorrectly said
  1,163,400. Lead corrected those descriptions.
- Lead independently reconstructed the latest qualifying runs from the
  source summaries, then read and hashed the original eight snapshot files.
  All 4,848 emitted daily selections match the independently reconstructed
  run, maximum temperature, whole-trajectory availability, and hour count.
- Coverage is eight stations, 303 dates, and two forecast families, with
  116,352 selected hourly records. Day lengths are 4,820 trajectories of
  24 hours, 14 of 23 hours, and 14 of 25 hours.
- Lead found `utc_day_end` incorrectly held the last hourly valid timestamp.
  The repair makes it the exclusive next local midnight. Three regression
  cases cover normal and both DST transition days. This changes boundary
  metadata only; the selected forecasts and temperatures do not change.
- After regeneration, every daily boundary and ordered source-row hash list
  matches the original data reconstruction. All 116,352 emitted records
  recompute to their original source hashes, in the original hourly order.
  All output hashes and the program hash agree with the output manifest.
- Candidate-ledger and selected-source gzip hashes are unchanged by the fix.
  The 12 focused tests and Ruff checks pass; the diff has no whitespace errors.

The fixed implementation was committed and pushed as
`1d081250f578c865f9390783e0d97540408c3d12` before regenerating the final evidence.
The authoritative final program and output hashes are in `manifest.json`.

## Process and remaining limits

Luna committed implementation before execution, but automatic review rejected
its pre-execution push. It proceeded with offline source outputs before a
successful push, contrary to the task's requested sequence. Lead documented
the deviation, verified the exact destination and explicit user authorization,
and successfully pushed the history and repair through the normal repository
path. No alternate publication path or model test results were involved.

The original collection remains globally incomplete and its full-experiment
NO-GO is preserved. Five unresolved jobs do not prevent complete selected
coverage for this eight-station subset. A fresh source recheck required before
evaluation has not been performed. The audit makes no GEFS qualification or
implicit substitution into V6. Next work must explicitly freeze the intended
model inputs and resolve the applicable evaluation gates before scoring.
