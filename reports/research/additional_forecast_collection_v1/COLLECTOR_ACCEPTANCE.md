# Additional forecast collector v1 — acceptance evidence

Date: 2026-09-09 UTC

## Scope under test

The accepted collector scope is the corrected NOAA GFS LAMP/LAV **full hourly
source surface** for the 20 canonical stations and 2018-07 through 2026-06.
Source acquisition is not pruned around one 05:00-local decision. The checked-in
current intraday panels cover 05:00 through 19:00 local at 15-minute spacing,
while exact source eligibility/as-of selection belongs downstream.

Corrected frozen plan:

* path:
  `reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json`;
* canonical plan SHA-256:
  `b1e939b5328046daebf505a59b059c209b633d2696b8a6df02eef5d81de1290f`;
* serialized plan-file SHA-256:
  `fb2923f52316be7bfc7b1c694f636ac65ce0780dbdcd4c9a85182e7a8045217e`;
* objects: **2,304** = 96 months × all 24 `HH30Z` archive hours;
* fresh HEAD inventory misses: **0**;
* exact frozen source bytes: **25,317,451,620**;
* historical publication availability remains uncertified.

The immutable predecessor 480-object plan remains historical evidence only:
`00f258a981e3e74676c0b6fb424823dfd71e96937bd51c5538b6224165b5c513`.

The corrected config/frozen-plan identity was frozen before the final wording
clarification and therefore still contains the literal metadata string
`05:00 local was a legacy/testing slice and is not a canonical project decision
point`. Do **not** read that frozen lineage string as saying 05:00 is absent from
the current intraday grid: the checked-in current panel configs include 05:00 as
one point within the broader 05:00-19:00 surface. The corrected meaning is that
05:00 **alone** must not define source acquisition. The frozen bytes are left
unchanged because editing them would change the accepted plan/config identity.

## Focused code gates

Committed parser/migration implementation:
`8b0b947ed93fd07019d6df3d83d295d4b0ca641d`.

Committed bounded local-collection hardening:
`51c6c84` (`harden and parallelize local LAV collection`). This uses the
already configured `download_worker_count=2`, serializes ledger reads/appends
with a process-local lock, stops/cancels queued work on the first worker failure,
keeps deliberate interruption injection serial/deterministic, and preserves then
redownloads any completed-but-unaccepted crash-window artifact rather than
trusting or deleting it.

Committed whole-model-date gap handling:
`ed210cf` (`fix: preserve whole-date LAV temperature gaps`). The parser permits
a source model date to be absent only when **every requested canonical station**
has the expected UTC row but no TMP row for that date and no station produced a
temperature record for the date. The date is then represented explicitly by the
acceptance record's `missing_model_dates`. A partial/mixed station TMP omission
still fails closed.

Validation:

* `pytest -q tests/test_collect_additional_forecast_v1.py` -> **31 passed** at
  terminal validation;
* `python -m py_compile scripts/research/collect_additional_forecast_v1.py` ->
  **PASS**;
* `git diff --check` -> **PASS**;
* independent read-only migration review -> **no blockers**;
* independent read-only two-worker/fail-fast review -> **no blockers**.
* independent read-only whole-date-gap review -> parser semantics **no blocker**;
  production was resumed only after the parser change was committed so
  `parser_version_commit` remains truthful.

The current extracted record contract is schema v2 and writes to
`extracted_v2/`. Legacy `extracted/` artifacts remain immutable lineage and
cannot satisfy corrected-plan verification.

## Current live-source smoke

Evidence:
`reports/research/additional_forecast_collection_v1/live_smoke_corrected_final.json`.

Result: **PASS**.

* current product discovered:
  `lmp.20260908/lmp.t0030z.lavtxt.ascii`;
* HTTP status: 200;
* content length: 4,584,622 bytes;
* payload SHA-256:
  `f826d16467896b1e9050e62f03ee292e1fd064101fa8259e0c1bcda1d1d09f82`;
* all **20 / 20** canonical stations parsed;
* initialization: `2026-09-08T00:30:00Z`;
* standard valid-time range: `2026-09-08T01:00:00Z` through
  `2026-09-09T01:00:00Z`;
* parser commit recorded as `8b0b947...`.

The live HTTP metadata prove current access and parser compatibility. They do
not retroactively certify first-publication times for historical archive bytes.

## Historical KLAS anomaly acceptance

Bounded plan:
`historical_smoke_plan_202309_0930.json`.

Final isolated root:
`data/external/additional_forecast_collection_v1/acceptance/historical_klas_202309_0930_final`.

Result: **PASS** on committed collector `8b0b947...`.

* source object: `lamp_lav/202309/0930`;
* source bytes: 11,963,827;
* active station-runs: **600** = 30 dates × 20 stations;
* explicit missing TMP values: **1**;
* explicit source anomalies: **1**;
* anomaly: exact KLAS 2023-09-01 09:30Z horizon 9 raw token `177`;
* no temporary partial files;
* no quarantine created by the successful bounded run.

The repair is exact-match only. Any other out-of-range TMP remains a hard parse
failure. See `KLAS_202309_PARSER_ANOMALY.md`.

## Historical whole-date TMP omission acceptance

The production run encountered a different upstream condition in
`lmp_lavtxt.202103.1930z.gz`: on **2021-03-30 19:30Z**, all 20 canonical station
blocks contain the UTC horizon row but omit the TMP row. The same canonical
stations have normal TMP rows on surrounding model dates, and the 18:30Z cycle
on 2021-03-30 also contains normal temperature guidance.

Fail-closed classification: this is a **whole-model-date temperature gap**, not
25 invented null horizons and not permission to tolerate station-specific
missing TMP rows. The exact archived source accepted after the parser correction
has:

* source SHA-256:
  `91a3a979d4050f17197ac71ea4d92a3407876a8b2ba3f2cd732ee843f0b141ac`;
* source bytes: **10,172,469**;
* parser commit: `ed210cf30d90314ae682ba8de8c969b1f8e5c34c`;
* station-runs: **600** = 30 represented dates x 20 canonical stations;
* `model_date_count=30`;
* `missing_model_dates=["2021-03-30"]`;
* explicit per-horizon missing TMP values: 0;
* source anomalies: 0.

Regression tests prove that an all-station whole-date TMP omission is preserved
as a missing model date while a partial-station missing TMP row still raises
`coverage_incomplete`.

## Interruption, resume, idempotence, and corruption recovery

Bounded plan:
`resume_corruption_plan_201807_0030.json`.

Final isolated root:
`data/external/additional_forecast_collection_v1/acceptance/resume_corruption_201807_0030_final`.

Result: **PASS** on committed collector `8b0b947...`.

The test deliberately interrupted the source download after 1 MiB. The ledger
recorded `interrupted`; the next run quarantined the stale `.part`, recorded
`partial_recovered`, downloaded and accepted the exact frozen source, and left
zero live `.part` files. A subsequent run skipped the valid object
idempotently.

The accepted source was then deliberately corrupted locally. The next run:

1. detected the local size/SHA mismatch;
2. appended `invalidated`;
3. moved the bad source and its derived extraction to append-only quarantine;
4. redownloaded the source under the frozen HTTP identity;
5. reparsed schema-v2 extraction; and
6. restored one valid active acceptance.

Final ledger event counts are:

* `interrupted=1`;
* `partial_recovered=1`;
* `accepted=2`;
* `invalidated=1`.

Final active source bytes: **8,661,164**. Final v2 extracted bytes: **24,321**.
Quarantine contains the deliberate corruption artifacts plus the stale partial;
there are zero active partial files.

## Multi-era / multi-hour endurance

Bounded plan:
`endurance_plan_8_objects.json`.

Final isolated root:
`data/external/additional_forecast_collection_v1/acceptance/endurance_8_objects_final`.

Result: **PASS** on committed collector `8b0b947...`.

Objects span two eras and hours outside the superseded five-hour slice:

* months: `201807`, `202506`;
* archive hours: `00:30Z`, `06:30Z`, `12:30Z`, `18:30Z`;
* objects accepted: **8 / 8**;
* source bytes verified: **85,494,757**;
* v2 extracted bytes: **200,392**;
* explicit missing TMP values: 0;
* explicit source anomalies: 0;
* retries: 0;
* active partial files: 0.

This smoke is deliberately outside the old 08:30-12:30 acquisition slice and
therefore tests the corrected all-hour collection semantics directly.

## Legacy raw-source migration without redownload

Bounded plan:
`historical_smoke_plan_201807_0830.json`.

Final isolated root:
`data/external/additional_forecast_collection_v1/acceptance/migration_201807_0830_final`.

Result: **PASS** on committed collector `8b0b947...`.

The root was seeded with the real predecessor acceptance, raw gzip, legacy v1
extraction, and old plan binding for `lamp_lav/201807/0830`.

First corrected run:

* downloaded source bytes: **0**;
* downloaded objects: 0;
* locally re-extracted objects: **1**;
* source bytes: 8,454,951;
* v2 extracted bytes: 24,332;
* corrected verify: complete=true;
* corrected plan binding: valid=true.

Second corrected run:

* downloaded source bytes: 0;
* locally re-extracted objects: 0;
* skipped valid objects: **1**;
* corrected verify: complete=true.

Immutable lineage hashes:

* source SHA-256:
  `7a8b2e42628f112c83c8e07e70419c25ddd86982dfe27b3d7a55a8018cccb46f`;
* predecessor v1 extracted SHA-256:
  `4769dcb41c9a1f41230edf3937d9e9e85ffb4c7296e1935ce401604889ad116f`;
* corrected v2 extracted SHA-256:
  `b0abd4076317127f875ad880ed27d3da3844d479afcbffe593d06a3b3c7302d7`.

The atomic ledger sequence is predecessor `accepted` followed by
`reextracted_accepted`, with `download_attempts=0`,
`source_reused_without_download=true`, and
`extracted_record_schema_version=2` on the replacement.

## Full production-root acceptance

The final authority for full collection completion is **not** the HEAD inventory
and not any bounded smoke. It is:

```text
python scripts/research/collect_additional_forecast_v1.py \
  --config configs/additional_forecast_collection_v1_lamp_lav_full_source.json \
  verify \
  --plan reports/research/additional_forecast_collection_v1/frozen_collection_plan_full_source.json \
  --output-root data/external/additional_forecast_collection_v1/lamp_lav
```

Final PASS requires all of the following simultaneously:

* expected objects = active corrected-plan objects = 2,304;
* `missing_objects=[]`;
* `invalid_objects=[]`;
* `temporary_part_files=[]`;
* exact corrected plan/supersession binding validates;
* every current extracted artifact is schema v2 and its row-level source,
  station, row-count, missing-count, anomaly-count, and source-SHA contract
  verifies;
* local source and extracted size/SHA checks pass.

The 2026-09-09 full-root run satisfies every requirement: `complete=true`,
2,304 active objects, no missing/invalid/temporary files, valid supersession
binding, 25,317,451,620 source bytes, and 60,198,036 schema-v2 extracted bytes.
The active ledger represents 1,391,080 station-runs and 34,777,000 forecast
cells, of which 34,776,980 are numeric and 20 are explicit missing TMP values.
It records 574 whole-model-date omission pairs and eight exact source anomalies.
All six parser commits represented by the active collection pass the same strict
row-level verifier. Exact terminal evidence is in `production_validation.json`.
