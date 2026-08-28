# Canonical Source Recovery Overlay V3

Status: **PASS for exact source coverage; overall launch remains NO-GO**

The reviewed V6 launch path overlays a clean, read-only recovery prefix on the
four original checkpoint roots. It does not rewrite the original collections.
The normal adapter and both readiness validators reject duplicate canonical
keys, unpinned cloud objects, lineage drift, or a terminal gap without its
exact reviewed evidence record.

## Immutable publication

- GCS prefix: `gs://kalshi-weather-research-noaa-native-20260712/intraday-data-foundation-v1/source-gap-retries-v3/20260828T195254Z-3fd7765`
- Objects: 1,526
- Total size: 24,559,712 bytes
- Accepted recovered cycle artifacts: 1,522
- Control files: 4
- Generation-receipt canonical SHA-256: `735cf1bf22f1a96cc6f1b720e0fa2ceba682f1a0dde9649f8c11faaa960d02ab`
- Reviewed overlay-lock canonical SHA-256: `a35eeb517bb09eed19916894b281e7159423592c5bb2e29ff4956d58734fb3e7`
- Terminal-gap evidence SHA-256: `559a369b133b5221a2d9769571f4262c1429af6826008f4be4ae293810c40fb0`

The receipt records each object's exact generation, versioned URI, size, and
content hash. The object set is bijective with the recovered-cycle inventory
plus `publication_manifest.json`, `retry_attempts.jsonl`, `summary.json`, and
`terminal_source_gap_evidence.json`.

## Coverage result

| Family | Recovered | Exact terminal gaps | Readiness |
|---|---:|---:|---|
| GFS GDEX | 37 | 0 | GO |
| GEFS operational | 0 | 18 | GO by exact-cycle evidence |
| HRRR temperature | 742 | 24 | GO by exact-cycle evidence |
| HRRR supplemental | 743 | 24 | GO by exact-cycle evidence |

Every one of the 66 terminal gaps is matched one-to-one with the remaining
inventory and its reviewed lineage. HRRR evidence requires both the reviewed
Zarr probe and exact native-object absence checks. GEFS evidence requires the
exact AWS index result and NCEI day-catalog result. Broad terminal-status
allowlists remain prohibited.

## Readiness result

`FULL_HISTORY_PREFLIGHT_20260828.json` has manifest SHA-256
`4773f8b2afd349aa26d38986c53dd974c48489ffad617d788304fd5255b2e664`.
The independent launch validator returns `PASS` with:

- Package engineering: **GO**
- Source data: **GO**
- IAM/runtime: **NO-GO**
- Execution authorization: **NO-GO**
- Overall launch: **NO-GO**
- Raw payload reads: **0**

No full-history execution was started. The next gate is a dedicated,
least-privilege runtime identity, followed by a separate pinned authorization
artifact if the owner elects to launch.
