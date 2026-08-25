# Canonical Evidence Recovery V2 Audit

Date: 2026-08-25

## Verdict

The Ox branch made valid, material progress. Its generation-pinned capture fix
is correct and independently tested. The complete eight-object full-history
evidence set has now been captured and published locally without modifying the
reviewed object-identity lock.

The full-history launch package validator passes, but launch readiness remains
`NO-GO`. The remaining source blocker is real collection coverage, not the
absence of the historical capture receipt.

## Independently verified

- All eight reviewed GCS generations are live-readable at the locked generation,
  size, and update time.
- All eight downloaded content objects match the reviewed size and SHA-256.
- All eight canonicalized metadata sidecars reproduce their locked SHA-256.
- Canonical evidence publication contains 17 files and 219,640,318 bytes.
- Fresh receipt canonical hash:
  `47d9e1b889a2c88f382c724a5cd8ffe15fb8e50c622eecead2bf7739721d5525`.
- Full-history preflight and independent launch validation pass structurally;
  readiness correctly remains `NO-GO`.
- Source remediation regenerates deterministically and validates 1,588 final
  non-OK rows against the unchanged evidence lock.
- ACIS KLAX daily-max is present at 5,775 bytes with SHA-256
  `f19b9161b80271bdc66d62c4ab66d68419183bbda28c0a75c8ffbce197013379`.

## Audit corrections

The evidence lock's historical `source_transfer_manifest_sha256` is provenance,
not object identity. The preflight and launch validator already use the stronger
binding: exact object URI, immutable generation, versioned URI, size, content
SHA-256, metadata SHA-256, and update time. Rotating the evidence lock and every
dependent package trust root was therefore unnecessary.

The remediation builder had one redundant historical-receipt equality check.
It now accepts a freshly generated receipt only after every security-relevant
entry and every local byte matches the unchanged reviewed lock. The independent
remediation validator pins the newly reviewed receipt hash.

## Not yet accepted

The reconstructed integration-smoke data is useful recovery evidence but is not
yet a canonical replacement:

- `gcs_transfer_manifest_partial.json` omits `hrrr_supp_v1` records.
- Its run-object URIs are not generation-versioned.
- The current V5 validator checks locally declared compressed hashes but does
  not independently bind every record to the reviewed terminal ledgers.
- Rebuilt forecast and observation outputs remain byte-different from the
  accepted hashes, although labels are byte-exact and row counts agree.

Do not rotate downstream panel/model/end-to-end byte pins on this evidence.
First bind all four smoke families to the locked terminal-ledger
`run_record_sha256` and `stored_object_sha256` values, then investigate the
forecast/observation byte differences.

## Current blockers

- GEFS: 18 final non-OK cycles.
- GFS: 37 final non-OK cycles.
- HRRR supplemental: 767 final non-OK cycles.
- HRRR temperature: 766 final non-OK cycles.
- Dedicated least-privilege IAM and separate execution authorization are absent.
- Geographic-holdout-v3 coverage remains absent.

Full-history execution remains prohibited.
