# Task #47: run the optional Researcher 4 forward-only width shadow

**Readiness:** BLOCKED on an independently accepted real task #21 event and
task #11's later source-certified outcomes. The runner is opt-in and does
not modify C1+B. Existing calendar history is not a valid fresh holdout.

## Before running

1. Obtain a real task #21 event producer root containing
   `data/raw/full_history_c1_b_shadow_event_v1/EVENT_LEDGER.jsonl`,
   the accepted event manifest at `.../manifests/<event_id>.json`,
   its original event/inbox, receipts and model CSV, the frozen C1+B scorer
   ledger and prediction gzip, and the byte-exact `frozen_assets/` directory.
   Synthetic fixtures and manually authored manifests are **not eligible**.
2. Require a separately reviewed versioned source/consumer readiness
   certificate, tied to that producer's **durable event-ledger entry hash**,
   accepted manifest SHA, exact source receipt-set SHA, and timestamp
   between the latest input receipt/cycle and the model decision. This
   certificate is still an *attestation*, not cryptographic proof of external
   first availability; independent audit remains mandatory.
3. Keep the frozen parent calibration state unchanged. The state was trained
   only on historical out-of-fold labels through 2026-06-29; no prospective
   outcomes may refit it or change the nine predeclared multiplier choices.
   Source lineage, final settlement operator and market decisions are owned
   by the existing #21/#11 workstreams.

## Readiness and capture

Run from **this branch's** repository worktree:

```powershell
python scripts/research/audit_researcher4_width_readiness_v1.py --producer-root ../coordination-enforcement-v1/.worktrees/event-driven-c1b-shadow-producer-v1
python scripts/research/run_researcher4_width_prospective_v1.py inspect
python scripts/research/run_researcher4_width_prospective_v1.py scan --producer-root ../coordination-enforcement-v1/.worktrees/event-driven-c1b-shadow-producer-v1 --cert-dir C:/approved/ready_certs/
```

After #21 produces new accepted events, optionally start
`python scripts/research/run_researcher4_width_prospective_v1.py watch
--producer-root <approved producer root> --cert-dir <approved ready cert dir>`.
This is **downstream only**, it never invokes #21 to produce forecasts or
collect source data. A missing manifest directory returns
`WAITING_FOR_FIRST_ACCEPTED_PRODUCER_MANIFEST` without creating upstream
files. The `--mode replay` option allows fixture/recovery diagnostics and
is permanently ineligible for prospective evaluation.

Individual event:

```powershell
python scripts/research/run_researcher4_width_prospective_v1.py capture --producer-root C:/approved/producer --manifest C:/approved/producer/data/raw/full_history_c1_b_shadow_event_v1/manifests/EVENT_ID.json --readiness-cert C:/approved/ready_certs/EVENT_ID.json
```

A separate readiness-certificate JSON must have exactly:

```json
{
  "schema_version": 1,
  "producer_event_manifest_sha256": "64-char-sha256",
  "producer_event_ledger_entry_hash": "64-char-sha256",
  "source_receipts_sha256": "64-char-sha256",
  "consumer_ready_time_utc": "2026-11-05T17:58:00Z",
  "builder_output_verified": true,
  "real_source_verified": true,
  "verified_by": "independent reviewer identity"
}
```

The runner refuses conflicting event IDs, scorer and frozen B artifact hashes,
future source receipts, missing model input lineage, inconsistent model
coefficients, future local readiness, and *live* captures more than 3,600
seconds after the decision. It stores hash-bound C1/B/width probabilities in
append-only, fsynced JSON files in the Git-ignored
`data/raw/researcher4_width_prospective_v1/` folder, including a copy of the
frozen calibration state. Preserve that folder and all #21 underlying
source files with versioned, read-only backups: **Git commits of code alone
do not preserve ongoing prospective receipts.** Hashes show integrity, not
independently trusted wall-clock creation time.

The candidate is only studied on 05:00–19:00 civil-local 15-minute grid
decisions; all other accepted daytime updates are recorded as unsupported
coverage, with no width candidate distribution. It is not enabled for actual
trading or default model output.

## Outcomes — source evidence, never labels in forecast inputs

After the climate day completes, the #11 outcome owner may supply a
`--certificate` referencing a *normalized* extracted local source JSON
under `--source-root`. The certificate must provide exactly these fields:
`schema_version`, `station`, `event_local_date`, `label_f`,
`label_kind` (`EXACT_SETTLEMENT` or `ACIS_PROXY`),
`source_artifact_path`, `source_artifact_bytes`,
`source_artifact_sha256`, `first_public_time_utc`,
`source_received_time_utc`, `source_product`,
`source_version`, `measurement_operator`, `source_final`,
`rules_sha256`, `independent_verifier`, `operator_proof_path`,
`operator_proof_bytes`, and `operator_proof_sha256`. The three
`operator_proof_*` fields are null for ACIS.

The `source_artifact` must be a normalized JSON with the exact same
`schema_version`, `station`, `event_local_date`, `label_f`,
`label_kind`, `first_public_time_utc`, `source_received_time_utc`,
`source_product`, `source_version`, `measurement_operator`,
`source_final`, plus `raw_source`:
`{"path":"raw/example.txt","bytes":1234,"sha256":"..."}`.
All values are cross-checked, and the original raw artifact bytes must be
present. This allows reproducible label-extraction checks but does not
constitute a source-specific NWS/CLI parser or independent settlement proof.

For `EXACT_SETTLEMENT`, `operator_proof` must be a separate JSON containing
`schema_version`, `station`, `event_local_date`,
`source_product`, `source_version`, `measurement_operator`,
`rules_sha256`, `parsed_source_sha256`,
`raw_source_sha256`, `revision_policy` (exact
`FINAL_VERSION_BOUND`), and `revision_evidence` (relative
`path`, `bytes`, `sha256` of an original revision/version artifact).
This includes KAUS/KDEN/KLAX, which cannot rely on the original frozen
rules' `UNPROVEN_SOURCE_SEMANTICS`. The separate evidence may be provided
later without modifying the historical fixed-LST rule file.

```powershell
python scripts/research/run_researcher4_width_prospective_v1.py outcome --source-root C:/approved/outcome_sources --certificate C:/approved/certificates/STATION_DATE.json
python scripts/research/run_researcher4_width_prospective_v1.py evaluate
```

All source first-public and receipt times must be UTC, after the completed
fixed-LST climate day, and after each scored prediction capture. Outcome
labels are never an input to the frozen model or the historical width state.
Multiple final versions are quarantined rather than retrospectively
selecting whichever produces the better candidate score. A self-authored
evidence JSON may pass structural parsing but **never independently proves
source authenticity**; the final result always requires an independent #11
source/operator audit.

## Evaluation, diagnostics, and advancement

The evaluator watches the entire *ledger-accepted* daytime #21 event universe,
including accepted events absent from Researcher 4's capture. One station-date
is complete only if **every accepted in-support event is captured and
source-ready with a later exact outcome** and at least **80%** of all accepted
daytime updates fall within #45's studied 15-minute grid. Require all eight
complete stations each date. A skipped manifest cannot create an apparently
complete day. The first accepted real event starts the calendar clock even
if source readiness fails or the candidate is out-of-support.

The next **90-calendar-day window** starts the day after that first
accepted event. After it closes and seven days of label-publication grace
elapse, the scorer selects the **first 75** fully qualified eight-station
dates or emits `COVERAGE_NO_GO`. This is a newly frozen successor
protocol; the 2026-09-21 original frozen B 75/90 window is irrecoverable.
Within selected dates: equal-station/date paired 40–110 F threshold CRPS,
station-stratified date-bootstrap CI (4,000 resamples, seed 20261105),
supplemental *seven-day shared-calendar-block* CI, station gains/safety,
p99 CRPS degradation, central 50/90% interval coverage, PIT, morning/midday/
afternoon and month diagnostics, and KDEN monitoring. The 7-day block CI
upper bound must also be below zero. The frozen practical CRPS gain remains
at least 0.01 F. Center-based MAE is unchanged by construction.

Output snapshots are immutable and keyed by input-set, complete producer
event-universe, protocol and monitoring-phase SHA. They can advance after
the horizon with no raw-event changes without overwriting a previous
snapshot. An apparent pass means
`METRIC_PASS_REQUIRES_INDEPENDENT_SOURCE_CONFIRMATION`; it is **not**
permission to promote the model, merge to main, or claim profitability.

## Reproduce local validation

```powershell
python -m pytest -q tests/test_researcher4_width_prospective_v1.py tests/test_researcher4_online_width_v1.py tests/test_researcher4_online_width_shadow_v1.py
python -m py_compile scripts/research/researcher4_prospective_core_v1.py scripts/research/score_researcher4_width_prospective_v1.py scripts/research/run_researcher4_width_prospective_v1.py
```

All fixture forecasts and labels are synthetic and use disposable temporary
paths. No tests require network access or modify task #21 or #11.
