# RRFS 18Z observer recovery

The predeclared source-only window is recorded in
`SOURCE_AVAILABILITY_PREDECLARATION_20261104T18Z.json`. Its configuration is
unchanged: 2026-11-04 18Z, leads f006/f007, production NOMADS and NOAA S3,
18:20–21:00Z, and two-minute polling. The durable ledger uses config SHA-256
`977ec19e1df691d886f732edfcd83f964a77c56dec97b1e27281fe99b5f7d123`.

## Interruption

The original observer exited with code 1 at approximately 18:34Z. Windows
denied `os.replace` while the process tried to replace the mutable progress file
`manifest.json`. The append-only `availability.jsonl` remained valid. Before
resumption, the last complete source observations were S3 f006 HTTP 404 at
18:34:01.740327Z and S3 f007 HTTP 404 at 18:32:01.986946Z; NOMADS f006/f007
had returned HTTP 403 at 18:20Z and were terminally marked access-restricted.
No target TMAX index or payload was present in the ledger.

The old `manifest.json` is preserved as a stale progress snapshot. It says
`watching` and contains S3 404 observations only through 18:32Z. It is not a
final manifest and is no longer rewritten. Its SHA-256 is
`b8ae7f014162e4ac08cba5e2e47a2539bd8915386e76d5534202f6ca163989dd`.

## Recovery

Commit `d54cbc5` changes progress handling so the JSONL ledger is the in-flight
record. At completion the watcher writes one immutable manifest named with the
SHA-256 of the complete ledger; rerunning the same finalization is idempotent,
and conflicting bytes at that path fail closed. Six focused tests passed,
including the new hash-binding/idempotence check, and `git diff --check` passed.
The checkpoint was pushed to
`codex/rrfs-operational-temperature-feasibility-v1` before resumption.

The observer resumed at 18:45Z using the same arguments, output directory, and
ledger. Its first S3 f006/f007 requests recorded bounded DNS errors
(`getaddrinfo failed`, no HTTP status) with the configured 120-second retry;
these are transport failures, not 404 observations. At that checkpoint the
ledger contained 20 newline-terminated records and had SHA-256
`17c66ea70cc54ba94407d682a405c48ca7894b236fc4258d5e4c7b2648b8ebbe`.
The observer remains set to stop at the original 21:00Z cutoff; terminal status
and the end manifest are pending.

This recovery changes only local manifest-writing behavior. It does not change
the frozen observation, add requests outside the configured polling loop, or
permit claims about first-public time, continuous absence, producer acceptance,
model skill, Kalshi probabilities, or execution value.
