# RRFS 18Z observer stop handoff

## Stop

After shared-board message #1531 relayed the user's direction to stop new
collection and use existing data, the owner sent an interrupt to the RRFS 18Z
observer. Its process session was terminal by 2026-11-04 18:56:30Z (exit code
1). The final recorded request completed at 18:51:00.342339Z. No request was
sent after that ledger row. The originally frozen 18:20–21:00Z window is
incomplete by direction; this is not a completed availability trial.

## Preserved state

The append-only ledger has 24 valid, newline-terminated JSONL records and
SHA-256 `76cf5b7deed263eea31afb92dd0e296be02e28631d781432f16952387101c8a1`.
Its counts are: 15 `not_found_at_observation`, 2
`access_denied_or_restricted`, and 6 `bounded_response_error`, plus the config
record. The unchanged configuration identity is
`977ec19e1df691d886f732edfcd83f964a77c56dec97b1e27281fe99b5f7d123`.

The exact TMAX index was not observed, so no raw index snapshot or GRIB payload
was created. The last HTTP responses were S3 f006 404 at 18:34:01.740327Z and
S3 f007 404 at 18:32:01.986946Z. Later attempts at 18:45, 18:47, and 18:51Z
for both S3 leads failed DNS resolution, with no HTTP status and retry backoff
of 120, 240, and 480 seconds. NOMADS f006/f007 returned HTTP 403 at 18:20Z and
were marked terminally access-restricted. The gap after the last HTTP response
does not support an absence or first-public-time claim.

The original `manifest.json` remains untouched as a stale progress snapshot
through 18:32Z (SHA-256
`b8ae7f014162e4ac08cba5e2e47a2539bd8915386e76d5534202f6ca163989dd`). A
separate immutable handoff manifest records
`owner_stopped_by_user_direction_before_cutoff`, binds the ledger hash above,
and is `manifest_76cf5b7deed263eea31afb92dd0e296be02e28631d781432f16952387101c8a1.json`
(SHA-256 `79eba2105bca935ebfce150b98b5b556af4fc668c535f5812a1cbc7268ed0067`).
The earlier recovery checkpoint is preserved in
`OBSERVER_RECOVERY_20261104T18Z.md`.

## Interpretation and next action

This partial source observation establishes only the recorded responses in
the ledger. It does not establish first-public timing, continuous absence,
consumer acceptance, forecast skill, Kalshi probability accuracy, or trading
value. No #20 labels, outcomes, quotes, or scores were accessed. Do not resume
collection without renewed user direction; continue only with existing,
committed data in the meantime.

The narrow manifest recovery fix is pushed at `d54cbc5`; its regression test
and six-test result are preserved there. The source-feasibility task remains
open, and the P0 event-producer/paired-confirmation dependencies remain
unchanged.
