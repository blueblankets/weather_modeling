# 2026-11-05 06Z RRFS production availability observation

## Scope

This was a bounded public-source availability and field-decoding check for the
2026-11-05 06Z operational RRFS cycle, leads f006 and f007. It is not a model
candidate evaluation. The collection configuration was committed before the
watcher started as an audit/recovery record; no outcome, label, market price,
prediction, score, or skill result was opened or produced.

The observer polled at 120-second intervals beginning 2026-11-05 07:45:00Z and
was configured to stop at 13:30Z. All four target index endpoints returned
HTTP 200 on the first poll, so the watcher stopped at 07:45:01.354401Z. The
observer received the NOMADS/S3 indexes for f006 at 07:45:00.601464Z and
07:45:00.895581Z, and f007 at 07:45:01.165031Z and 07:45:01.354401Z. This is
one local observer receipt per endpoint and lead, not proof of first-public
availability or continuous availability.

## Field audit

The bounded auditor fetched the exact indexed ranges from both NOMADS and the
NOAA operational S3 bucket. f006 range responses completed by
07:46:29.872813Z; f007 responses completed by 07:46:44.357446Z. The audit JSON
was written at 07:46:55.111159Z after both decode checks completed. It does not
record an internal decoder-finish timestamp, so that file time is the local
audit-completion marker rather than a source-system readiness time.

| Lead | Valid interval (UTC) | Step range | Bytes per endpoint | Payload SHA-256 |
|---|---|---|---:|---|
| f006 | 11:00–12:00 | 5–6 | 1,639,618 | `bad5faea2c96f73c93a6199d441dc04d5c9623db2a59c1a2881e21a7af04fd50` |
| f007 | 12:00–13:00 | 6–7 | 1,639,902 | `604ca559181c65c8f50abad93e5ca92747427506e6b9ead327802adca885dbe2` |

For each lead, the NOMADS and S3 range payloads were byte-identical. Both
expected TMAX fields decoded; all 1,905,141 grid values in each were finite,
and all eight frozen station grid points were present and matched. The two
payloads totaled 6,559,040 bytes across both endpoints.

## Interpretation

The indexes were locally observed about 3 hours 15 minutes before f006's
valid interval and 4 hours 15 minutes before f007's. Exact-range retrieval and
local decoding followed shortly after. This shows one cycle's public path and
research-side readiness before those forecast intervals. It does not establish
when NOAA first published the objects, whether the C1+B producer received or
accepted them, recurring cycle reliability, or any incremental model value.
The source remains a candidate for a later one-feature test once the accepted
event schedule/producer gate is available. No RRFS feature or score is adopted.

## Reproduction artifacts

- Precollection configuration: `SOURCE_AVAILABILITY_PREDECLARATION_20261105T06Z.json`
- Watcher manifest: `availability_20261105T06Z_f006-f007/manifest_d6ab459c121e3b1ed9e83be3566bc66dc9bc4058dfa4ae4b5a8d87fea120c4b3.json`
- Append-only request ledger: `availability_20261105T06Z_f006-f007/availability.jsonl`
- Exact field/index and decode audit: `TMAX_CYCLE_AUDIT_20261105T06Z_prod_f006-f007.json`
- SHA-256 values: audit JSON `c4853c715eb5e87eab407c7be9e2065b343b1073529bfa8084dca6d8d573ebba`; watcher manifest `653f8c65653d9829558f9564922d1c2cf87b43a0c37463a66e0cd10c1b85158d`; request ledger `d6ab459c121e3b1ed9e83be3566bc66dc9bc4058dfa4ae4b5a8d87fea120c4b3`
- Watcher: `scripts/research/watch_rrfs_tmax_index_availability_v1.py`
- Decoder/auditor: `scripts/research/audit_rrfs_tmax_cycle_v1.py`
