# Researcher 5: native #21 event → #51 research-shadow A adapter

**Status: SOURCE/FORMAT + NATIVE LEDGER ATTESTATION IMPLEMENTED; NOT A REAL ACCEPTED SOURCE EVENT, NOT CONFIRMATION, NOT A PRODUCTION PROMOTION.** Researcher 5 #64 itself is **REJECTED**, and this is a post-score software handoff only. No original #64 scorer, scores, registration, #51 result, accepted C1+B model, native #21 producer, task #11 outcome source, or task #47 operational bridge was modified. This adapter does not export or re-register the rejected #64 head.

Before any R5 A/head calculation, the bridge now requires the canonical #21
manifest to be uniquely present in #21's hash-chained `EVENT_LEDGER.jsonl`.
It verifies the manifest-bound canonical input, one-row frozen scorer batch and
prediction bytes, then requires the referenced `SHADOW_RUN` in the frozen C1+B
model ledger with matching input, prediction, model and scorer hashes. This is
repository-local durable-acceptance/byte attestation only; it does not turn an
asserted source receipt clock or raw-to-feature derivation into an independently
authenticated external fact.

## Why a separate bridge is necessary

The native task #21 accepted-event schema is not the legacy research #51 `source_receipts` schema. #21 uses `source_id`, `source_kind`, `source_key`, `artifact_sha256`, `local_receipt_time_utc`, optional `available_time_utc`, and `forecast_cycle_time_utc`. The old #51 shadow checker expects `family`, `product_id`, `first_received_utc`, `parsed_ready_utc`, `feature_ready_utc` fields. **Do not map #21's receipt time to all three old readiness stages or invent a product family from `source_key`.** That would falsely certify A availability.

In native #21, `validate_event()` checks all 29-feature `feature_lineage` but the downstream accepted event manifest stores receipt records **without** those per-feature source IDs. It does store `event_json_path`, `event_json_sha256` and original canonical event_id. Therefore native A linkage must verify and re-read the *unchanged original event JSON*, rather than infer which HRRR forecast belongs to a B feature from manifest-only metadata. This avoids changing the owner-maintained #21 producer, #47 integration bridge or #11 weather/outcome workflow.

## Exact native inputs, and fail-closed checks

Entry point:

```
python scripts/research/verify_researcher5_native_hrrr_shadow_v1.py \
  --producer-root <read-only-#21-checkout-or-snapshot-root> \
  --accepted-manifest <accepted-event-manifest.json> \
  --a-proof <A-source-bound-record.json> \
  --output <ignored-research-batch.json>
```

Use only a real owner-handover verified **accepted** #21 event and immutable reference files within the specified producer root; never use a dirty/unreviewed producer worktree. The adapter checks the accepted manifest status, original event path and SHA, canonical `event_id`, station/date/decision UTC and fixed-LST membership, exact original 29 frozen B features plus two operator inputs, full source lineage, original feature-builder source bytes, all receipt paths/byte lengths/SHA-256 and receipt/issue timestamps, and exact `hrrr_minus_operator_base_f` forecast `source_id`. A model field may cite `$event` only as defined in the native envelope. The native accepted-event and frozen-model ledger chains are replayed and authenticated before A validation. External source authenticity, receipt-clock authority and raw-to-feature correctness remain upstream/independent responsibilities.

The version-one separate A path record is an object with *exact* keys:

```
{
  "schema_version": 1,
  "event_id": "<the accepted original #21 event SHA256>",
  "station": "KPHX",
  "source_id": "<the exact source_id in native B HRRR feature_lineage>",
  "source_cycle_utc": "<the same cited issued forecast cycle UTC>",
  "source_artifact_sha256": "<same raw HRRR SHA as native receipt>",
  "feature_ready_utc": "<actual independently recorded A extraction-ready UTC>",
  "extractor": {
    "builder_id": "<A extractor version>",
    "artifact_path": "scripts/<actual extractor implementation>",
    "artifact_bytes": 1234,
    "artifact_sha256": "<byte hash of extractor>"
  },
  "values": {
    "hrrr_path_peak_lead_minutes": 180.0,
    "hrrr_path_end_minus_peak_f": -2.0,
    "hrrr_path_next3h_change_f": 3.0,
    "hrrr_path_next3h_range_f": 3.0
  },
  "missing_reason": null
}
```

All four A features are numeric together or `null` together. The same native B HRRR feature must have **exactly one** forecast receipt source ID for unambiguous cycle provenance. A's source ID, raw artifact SHA and forecast cycle must match that original B lineage source. A feature-ready time must be **no earlier than the actual cited raw local receipt** and no later than the model decision. The extractor's own code path, version and SHA are checked. Other forecast/observation receipts may be present; their first receipt and any declared available time must precede decision. Missing A with a valid HRRR receipt requires an explicit reason (`path_derivation_failed`, `path_not_ready`, `source_path_not_covered`) and same source/cycle/bytes; true absent HRRR requires `no_hrrr_source` and no cited cycle. Invalid, partial or ambiguous A fails closed. This is not equivalent to the legacy #51 three-stage parser/feature-ready gate, which the native producer does not provide.

## Bound output, operational status, and tests

The bridge loads the **already-frozen** all-history B and #51 last-development-fold head transfer at their original attestations. It computes the same physical A gate and ±1°F bounded center head, untouched B scale/floor, and 40–110°F integer survival distributions, and returns a paired result with explicit flags:

`LEDGER_ATTESTED_NATIVE_ACCEPTED_SOURCE_CONSISTENT_RESEARCH_ONLY_NO_CONFIRMATION`, `eligible_as_fresh_independent_model_confirmation=false`, `accepted_event_ledger_independently_replayed=true`, `raw_to_29_or_A_feature_values_independently_certified=false`, `source_receipt_timestamps_authenticated=false`, `native_21_parser_or_feature_ready_times_invented=false`, `fits_model=false`, and `original_51_OOF_test_model_identical_to_this_transfer=false`.

The transfer uses frozen final all-history B coefficients, which differ from the 28 historical fold-specific B coefficients; therefore it **cannot inherit #51's −0.015949°F retrospective CRPS**. It also cannot declare that an event, source receipt or raw-to-feature computation was independently authentic just because internally consistent hashes were provided. For actual prospective confirmation, upstream owner must verify native producer ledger/replay + source record authenticity and a real hash-bound A extractor ready time. Separately #11 must provide authoritative exact operator weather outcome and contract-market evidence. No real accepted B+A event or source-bound label has yet been supplied; **zero** valid future confirmation dates.

`tests/test_researcher5_native_hrrr_shadow_v1.py` materializes exact #21 commit `23c35d5` into disposable Git worktrees and creates a synthetic accepted event through #21's actual `process_event()` path. It verifies the valid ledger-bound path and fail-closed behavior for a declared-only manifest copy, event-ledger rollback, broken fork/hash chain, rehashed event acceptance identity tamper, altered frozen-model run identity and prediction-byte tamper. These are **synthetic interface/cryptographic tests, not independent weather evaluation**. The original #51 development score and its status, and rejected #64 development score, remain unchanged; the operational baseline is still frozen C1+B and the only first-cohort candidate wired into #47 remains B+#45.
