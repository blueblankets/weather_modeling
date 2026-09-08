# Legacy acceptance reuse / extraction migration validation

Date: 2026-09-07

## Reason for the migration

The 311 previously accepted raw NOAA LAV gzip objects are valid source evidence,
but their extracted JSONL artifacts predate the corrected parser contract. The
corrected parser preserves documented `999` TMP missing fields as nulls and
records explicit source-anomaly metadata, so corrected-plan extraction is an
explicit record schema v2.

The collector therefore does **not** treat a superseded-plan v1 extraction as a
corrected-plan completion. It reuses only the verified raw gzip bytes and writes
new extraction records under `extracted_v2/`. Legacy files under `extracted/`
remain untouched.

## Safety contract

For a superseded acceptance, local reuse requires:

* the predecessor plan hash to be explicitly listed by the corrected plan;
* source URL, ETag, Last-Modified, and Content-Length to match the corrected
  frozen-plan identity;
* the local raw source size and SHA-256 to match the predecessor acceptance;
* a current HEAD identity check to continue matching the corrected frozen plan.

If those pass, the collector reparses the same local gzip bytes and writes a new
`extracted_v2` artifact atomically. It does not issue a GET for the source.

The ledger migration is a single fsync'd `reextracted_accepted` replacement
event. It binds the predecessor plan hash, predecessor extracted SHA-256, and
identical source SHA-256 before replacing the active acceptance. Ordinary
duplicate `accepted` events still fail closed.

Corrected-plan verification requires:

* the active acceptance to be bound to the current corrected plan hash, not only
  a superseded hash;
* extracted-record schema v2;
* raw and v2-extracted size/SHA checks;
* streamed v2 row checks for row schema, source filename/source SHA, canonical
  station coverage, row count, missing-value count, and anomaly count;
* an exact current plan binding, or an exact old binding plus corrected
  supersession binding.

## Real bounded migration smoke

Source object: `lamp_lav/201807/0830`.

The test root was initialized with a copy of the real predecessor acceptance,
its real raw gzip, its real legacy extracted gzip, and the predecessor plan
binding. The corrected bounded plan then ran against that root.

First corrected run:

* result: **PASS**;
* source download bytes: **0**;
* downloaded objects: **0**;
* locally re-extracted objects: **1**;
* verify complete: **true**;
* plan binding valid: **true**;
* source bytes: 8,454,951;
* v2 extracted bytes: 24,332;
* source SHA remained
  `7a8b2e42628f112c83c8e07e70419c25ddd86982dfe27b3d7a55a8018cccb46f`;
* legacy extracted SHA remained
  `4769dcb41c9a1f41230edf3937d9e9e85ffb4c7296e1935ce401604889ad116f`;
* new v2 extracted SHA is
  `b0abd4076317127f875ad880ed27d3da3844d479afcbffe593d06a3b3c7302d7`.

Ledger event sequence is exactly:

1. predecessor `accepted`;
2. corrected `reextracted_accepted`.

The active replacement records `extracted_record_schema_version=2` and
`source_reused_without_download=true`.

Second corrected run:

* result: **PASS**;
* locally re-extracted objects: 0;
* skipped valid objects: 1;
* downloaded bytes: 0;
* verify complete: true.

This demonstrates real-source local migration plus idempotence without
redownloading or modifying the legacy raw/extracted bytes.

