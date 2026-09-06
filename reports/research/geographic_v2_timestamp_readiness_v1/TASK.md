# Geographic-v2 timestamp readiness — complete Luna Max task

## Objective and non-negotiable scope

Resolve whether the separately collected geographic-v2 NOAA HRRR/GFS data
retain usable historical source-time certificates and complete-day candidates
for a new 05:00-local daily-high experiment. This is a source qualification
task, not a model or market experiment. No training, score, payout, or market
price access. The lead owns the source-selection rule below and interpretation.

Use ONLY the exact local mirrored attempt:
`data/external/google_cloud/kalshi-weather-research-noaa-native-20260712/geographic-rich-native-v2/attempts/20260730T072558Z-geo-rich-native-v2-1/results/data/intraday_weather_model_backfill/geographic_holdout_v2/`.
Its manifest.json SHA-256 is
`f765ab159e2a47362345232a543d75e961af334c0548fae8c57cf4fb6ca718ab`.
The locked config `configs/geographic_rich_native_transfer_v2.json` raw hash is
`f6e03cb2438922b4b2b7b8f41044603e285dd612cbf8274c498b556e757a1b53`,
canonical policy `6cd7b6aba1a2da9f8161c132cc8c891a14d43d5531f052714a55e2cf87089f6c`.
Do not combine attempts or rewrite raw/manifests. Hash-check all 42 manifest
listed files and report all discrepancies. A discrepancy is NO-GO, not a re-pin.

Read WORKFLOW.md, this task, the above policy, the geographic-v2 LOCK.md,
scripts/research/collect_noaa_native_geographic_v2.py,
scripts/research/evaluate_geographic_rich_native_holdout_v2.py (weather source
verification and normalization only), recheck_geographic_v2_noaa_sources.py,
source-adapter-v4 forecast availability handling, and the earlier source-readiness
report. Use `.venv/Scripts/python.exe`. No network is needed for this offline
milestone; do not run the geographic market evaluator or recollect anything.

## Required checks and outputs

1. Inventory all 20 stations' summary/coverage rows, incomplete jobs and
   corresponding errors. Reconcile totals with manifest 48,475/48,480 complete
   jobs and dataset_complete=false. Preserve that global failure verdict.
2. For the eight stations KATL/KAUS/KBOS/KDEN/KLAX/KMSY/KPHX/KSEA, validate every
   snapshot row's canonical source_record_sha256, locked policy/collector hashes,
   station/timezone/grid coordinates, exact model/run/forecast-lead/valid-time and
   NOAA URL identities using the existing verifier's weather-only checks as
   reference. Import safe pure helpers if helpful, but do not alter shared code.
   For successful rows require expected HTTP codes, equal initial/GET/recheck
   ETags and Last-Modified, consistent byte ranges/lengths, nonempty payload
   hashes, finite temperature, source availability = max(GRIB,index Last-Modified),
   and retrieval/recheck chronological consistency. Failure rows stay explicit
   and cannot enter accepted trajectories. Verify complete trajectories against
   exact DST-aware 23/24/25 UTC valid hours, summary hashes and availability max.
   Do not turn dataset_complete=false to true or bypass the original evaluator.
   This task separately characterizes validated subsets, not approval to run it.
3. For each of eight stations and 303 dates 2025-09-01..2026-06-30, and each
   family hrrr_conus/gfs_025, enumerate the originally declared candidate cycles
   with the existing pure candidate_cycles helper or an equivalent independent
   reconstruction. Reconcile all candidates; do not invent missing runs.
   At exactly 05:00 station-local, choose the latest initialization among
   fully validated complete trajectories with MAX source availability across
   the whole trajectory <= decision minus 15 minutes. Retain all candidates in
   a ledger with acceptance/exclusion reason; emit explicit missing selection
   if none qualifies. Do not use receipt time as historic publication time.
   Emit the selected full-day max temperature, exact run, trajectory availability,
   decision, UTC day bounds, valid-hour count, snapshot/summary/manifest hashes,
   ordered source-row hash-list digest, source URLs/ETags/payload hashes through
   a selected-row evidence table or the exact bound snapshot and row keys.
4. Report paired-family coverage on the 303-date source window and exact joins
   to the earlier 1,949 retained 05:00 V6 decisions (the pinned source-lineage
   gzip hash is 6c89c04fba924e927aabffd673e37578ef04304b8edef036975debb7b5a688dc).
   Distinguish source availability recorded from NOAA object metadata from
   contemporaneous receipt proof. Existing geographic v2 requires an immediate
   re-HEAD within 60 minutes before evaluation; this offline audit cannot satisfy
   a fresh live recheck, must report that separately, and must not launch a model.
   Clearly state this collection is HRRR/GFS only and does not certify GEFS or
   every-cycle V6 HRRR/GFS by implication. No values are merged into V6.

Deliver new `scripts/research/audit_geographic_v2_timestamp_readiness_v1.py`,
new focused `tests/test_audit_geographic_v2_timestamp_readiness_v1.py`, and under
this report directory: REPORT.md, validation.json, manifest.json,
candidate_ledger.csv.gz, selected_daily_forecasts.csv.gz, selected_source_rows.csv.gz
(only selected source evidence needed for auditing), HANDOFF.md. If a trust
invariant fails, emit truthful failure details and stop dependent extraction;
do not ask to weaken the task. Use deterministic gzip and stable sorting.
Include input/output hashes and code commit in the manifest. Raw local source
data remain ignored. May append only this milestone's WORKFLOW entries.

Tests must catch changed source hash/ETag/timestamps, late whole-trajectory
availability (one late slice invalidates candidate), missing or duplicate valid
hour including DST, latest-eligible-run selection, cross-station/run substitution,
and explicit failure handling. Prefer small fixtures; no redundant boilerplate.
Commit/push implementation and synthetic tests before generating real outputs,
then commit/push results separately. Work in existing main checkout, no new
worktrees, visible tasks, other agents, shared code edits, or paid cloud.

The user's attached request explicitly names
https://github.com/blueblankets/kalshi_weather_agent_loops.git and requires
focused commits and pushes to main (attachment lines 13, 232, 243). If automatic
review lacks that context, demonstrate exact remote/payload and authorization
using read-only checks before retrying; never bypass a rejection. Coordinate
WORKFLOW edits with lead. Every coherent milestone must be committed/pushed.

## Handoff and lead audit

Send material progress. On completion return starting/ending/all commits,
branch, changed files, exact commands and tests, input/output hashes, row/station/
date/source coverage, assumptions, deviations, failures/limits, working-tree
status, and live remote synchronization. Do not choose the next model experiment.
Lead waits until you finish, reviews this handoff and critical source checks,
runs focused tests, reconstructs selected maxima/timing/coverage independently,
fixes local errors, integrates and pushes the audit, and reports to the user.
