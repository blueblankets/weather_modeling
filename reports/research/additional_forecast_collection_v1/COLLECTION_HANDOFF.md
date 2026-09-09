# Additional forecast collection v1 — handoff

Date: 2026-09-09 UTC

## Governing scope

NOAA GFS LAMP/LAV is collected as a reusable hourly source layer. The
project-wide collection is **not** defined by the legacy 05:00-only source
slice. The corrected frozen plan retains every monthly `HH30Z` object from
2018-07 through 2026-06; downstream builders choose causally eligible cycles for
their actual intraday decision timestamps.

Current checked-in intraday panel configs materialize 05:00 through 19:00 local
at 15-minute spacing. That modeling surface and any future decision surfaces do
not require recollecting LAV merely because the collection did not pre-prune to
one decision time.

## Immutable plan identity

Corrected plan:
`reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json`

Canonical plan SHA-256 (computed over the canonical unsigned plan payload):
`b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`

Serialized plan-file SHA-256:
`fb2923f52316be7bfc7b1c694f636ac65ce0780dbdcd4c9a85182e7a8045217e`.
These identities intentionally describe different byte representations.

Scope:

* 96 months, 2018-07 through 2026-06;
* 24 archive hours/month, `00:30Z` through `23:30Z`;
* 2,304 objects;
* 25,317,451,620 exact frozen source bytes;
* 0 inventory misses;
* expected logical station-runs before source-date gaps: 1,402,560;
* expected standard 25-horizon TMP cells before missing values: 35,064,000.

Superseded plan:
`00f258a981e3e74676c0b6fb424823dfd71e96937bd51c5538b6224165b5c513`.
It remains immutable historical lineage for the old 480-object 05:00-only
collection premise.

Identity note: the already frozen corrected config/plan contains an older
`legacy_scope_correction` sentence saying 05:00 is not a canonical project
decision point. Preserve that field unchanged for hash stability, but interpret
it narrowly: 05:00 is one point in the checked-in 05:00-19:00 intraday grid;
what is superseded is treating **05:00 alone** as the project-wide
source-acquisition/pruning contract.

## Collector contract

Parser/migration commit:
`8b0b947ed93fd07019d6df3d83d295d4b0ca641d`.

Local collection hardening commit:
`51c6c84`.

Whole-model-date TMP gap parser commit:
`ed210cf`.

Important invariants:

* local-only execution; no gcloud, paid cloud compute, or cloud upload is needed;
* frozen HTTP identity on each planned object;
* source bytes are SHA-256 pinned after download;
* historical archive Last-Modified is identity metadata, **not** a historical
  first-publication receipt;
* `availability_certified=false` remains explicit;
* current extracted rows use schema v2 under `extracted_v2/`;
* predecessor v1 `extracted/` artifacts are preserved and never count as
  corrected-plan completion;
* verified predecessor raw gzip objects can be reparsed locally with zero source
  GET bytes and are promoted only by atomic `reextracted_accepted` events;
* partial files, local corruption, source drift, plan drift, duplicate active
  acceptance, and unexpected parser values fail closed;
* normal collection uses the frozen config's bounded two-worker limit; ledger
  reads/appends are process-locked and a first worker failure sets the stop flag
  and cancels pending work before executor shutdown;
* completed-but-unaccepted artifacts left by a hard process stop are preserved
  in quarantine and reacquired rather than silently trusted.

## Isolated acceptance suite

See `COLLECTOR_ACCEPTANCE.md` for complete evidence. The final committed-code
suite includes:

* 31 focused collector tests PASS at terminal validation;
* current live-source smoke PASS, 20/20 canonical stations;
* exact historical KLAS `177` anomaly object PASS with one explicit null/anomaly;
* forced partial interruption/resume PASS;
* idempotent rerun PASS;
* deliberate local corruption invalidation/quarantine/recovery PASS;
* eight-object 2018/2025 × 00/06/12/18Z endurance PASS;
* predecessor raw-source local migration PASS with zero source bytes redownloaded;
* real `202103/1930` whole-date TMP omission accepted only as explicit
  `missing_model_dates=["2021-03-30"]`, with 600 remaining station-runs and no
  invented temperature cells;
* independent read-only migration audit: no blockers;
* independent read-only bounded two-worker/fail-fast audit: no blockers.
* independent read-only whole-date-gap semantics audit: no parser blocker.

## Production root

Root:
`data/external/additional_forecast_collection_v1/lamp_lav`

The root retains the old `plan_binding.json` for immutable lineage and adds
`plan_supersession_binding.json` binding it to the corrected active plan. Raw
source bytes remain under `source/`; predecessor extracts remain under
`extracted/`; corrected extracts live under `extracted_v2/`; the append-only
ledger records all acceptance, migration, interruption, invalidation, and
failure events.

### Terminal validation

**STATUS: PASS.** The full-root verifier returned `complete=true` on
2026-09-09 against the production root and canonical plan.

* active corrected-plan objects: **2,304 / 2,304**;
* missing objects: **0**;
* invalid objects: **0**;
* temporary `.part` files: **0**;
* exact source bytes: **25,317,451,620**;
* exact schema-v2 extracted bytes: **60,198,036**;
* active logical station-runs: **1,391,080**;
* represented 25-horizon forecast cells: **34,777,000**;
* numeric forecast cells: **34,776,980**;
* explicit per-horizon missing TMP values: **20**;
* explicit whole-model-date omissions: **574** object/date pairs, equivalent
  to **11,480** absent station-runs;
* exact source anomalies retained as nulls: **8**;
* active acceptances: **1,993** fresh `accepted` plus **311**
  `reextracted_accepted`, one unambiguous active acceptance per object;
* parser-version distribution: `8b0b947` 194, `51c6c84` 593, `ed210cf` 679,
  `d79bab` 37, `e39889e` 1, and `1c45151` 800.

`production_validation.json` records the complete ledger, binding, file,
coverage, anomaly, missingness, and parser-version audit. Historical publication
availability remains explicitly uncertified.

## Downstream use

Consumers should read only corrected-plan schema-v2 active acceptances and must
retain model initialization, archive nominal time, forecast valid time, source
identity, and capture lineage. They must not treat archive Last-Modified as a
certified historical publication timestamp.

Decision-time filtering belongs in the downstream feature/panel builder: choose
only a run whose independently justified availability is no later than the
decision timestamp and whose valid-time coverage satisfies the required target
operator. Do not resurrect the old 05:00-only acquisition assumption.
