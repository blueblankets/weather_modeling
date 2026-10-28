# AWC Capture Lineage Audit

Status: **READ-ONLY IN-PROGRESS CAPTURE SNAPSHOT**

Initial audit snapshot: **2026-10-28 22:39:55 UTC** · Latest read-only follow-up: **23:01:07 UTC**, cycle `5977428`

## Finding

The owner worktree's AWC capture output advanced through cycle `5977423`, which
finished at 22:39:55 UTC with four successful requests and no retryable errors.
The 24-hour run started at 20:42:13.795 UTC and has not completed. Its recorded
PID `7632` was not visible to this audit shell, so this report does not claim
that the process is currently live or terminated.

The local first-seen ledger contains 658 unique reports from 66 of the 71
frozen graph stations. Its session boundary matters: 367 rows were first
captured between 20:39:13 and 20:40:43 UTC, before the 24-hour manifest start.
The remaining 291 rows were captured at or after the manifest start, across 65
stations and including all eight target stations. Keep the earlier rows as a
separate pre-session capture partition until the smoke-run provenance is
explicitly bound; do not count them as part of the 24-hour session by default.

There are two logged inter-cycle gaps longer than ten minutes, despite the
five-minute polling interval: 21 minutes 13 seconds between cycles `5977403`
and `5977407`, and 24 minutes 30 seconds between `5977414` and `5977419`. The
poll ledger otherwise has 79 valid events: 78 HTTP 200 responses and one HTTP
400 that was followed by a successful repeat of the same group. These gaps
still need to be resolved in the owner's continuity and restart audit.

## Incremental follow-up — 22:50:03 UTC

A later read-only check found cycle `5977425`, finished at 22:50:03.889 UTC,
with four successful requests, no retryable errors, and five new first-seen
reports. The cumulative ledger then held 678 unique report keys: 367 before the
manifest start and 311 at or after it, still across 65 post-manifest stations
and all eight targets. All five new rows referenced successful response hashes
from that cycle and were locally captured after source receipt. All 311
post-manifest rows matched raw METAR coded UTC time to API `obsTime`.

The poll ledger then had 87 valid events across 20 cycles: 86 HTTP 200 responses
and one HTTP 400 followed by a successful same-group retry. The earlier two
long polling gaps remain. PID `7632` remained invisible to this shell and the
24-hour duration is not complete. This follow-up does not resolve the
pre-manifest provenance, historical source-availability, station-gap, or
earlier long polling-gap questions. Stable file identities for this follow-up
are recorded in the JSON companion.

## Incremental follow-up — 22:55:37 UTC

A read-only recheck found cycle `5977427`, started at 22:55:03.890 UTC and
finished at 22:55:37.142 UTC. Its four requests all returned HTTP 200 with no
retryable errors, yielding 13 new first-seen rows and four immutable response
snapshots. The cumulative ledger held 691 unique report keys: 367 captured
before the manifest start and 324 at or after it. The post-manifest subset
spanned 65 stations and all eight targets. All 13 new rows referenced
successful response hashes and were captured after source receipt; all 324
post-manifest raw coded times matched API `obsTime` at UTC day/hour/minute
resolution.

The poll ledger held 91 valid events across 21 cycles: 90 HTTP 200 responses
and one HTTP 400 followed by a successful same-group retry. Numeric cycle ID
`5977426` is absent between `5977425` and `5977427`, but the measured start-to-
start cadence remained five minutes. The collector computes each ID as the
five-minute UTC epoch bucket at cycle start (`int(utc_now().timestamp()) //
interval_seconds`). Cycle `5977425` began just before a bucket boundary, while
`5977427` began just after the next one; the absent bucket therefore does not
show a missed scheduled poll. This interpretation does not resolve the two
earlier long polling gaps. The response and ledger identities are recorded in
the JSON companion. PID `7632` remains unverified, and the 24-hour run remains
incomplete.

## Incremental follow-up — 23:01:07 UTC

The next read-only check found cycle `5977428`, started at 23:00:37.143 UTC and
finished at 23:01:07.521 UTC. It made five requests: three initial groups
succeeded, the fourth returned HTTP 504, and the retry of that same group
succeeded with HTTP 200. The cycle recorded one retryable error, four
successful immutable response snapshots, and 50 new first-seen rows. The
cumulative ledger held 741 unique keys: 367 pre-manifest and 374
post-manifest, across 65 stations and all eight targets. All 50 new rows
matched successful response hashes and were locally captured after source
receipt; all 374 post-manifest raw coded times matched API `obsTime` at UTC
day/hour/minute resolution.

The poll ledger held 96 valid events across 22 cycles: 94 HTTP 200, one HTTP
400, and one HTTP 504. The 504 was on group 3, attempt 1; attempt 2 of that
same group returned HTTP 200 and 65 records. This is evidence that the
collector retried this transient timeout successfully, but it does not by
itself establish forced-interruption resume or completion of the 24-hour run.
Both earlier long polling gaps remain unresolved. Ledger hashes are recorded
in the JSON companion. The stdout log reflected cycle `5977428`, but its
writer-held file could not be hashed during this check. No process liveness or
termination claim is made.

## Integrity and timestamp checks

At the initial 22:39:55 UTC snapshot:

- Both JSONL ledgers parsed with no invalid lines or duplicate report keys.
- Every first-seen report's source-response hash matched a successful poll
  event; none of the local capture timestamps preceded the recorded AWC
  `receiptTime`.
- Six stations have no post-manifest first-seen row yet: `K1L0`, `K7N0`,
  `KAUD`, `KCFO`, `KMQE`, and `KNZW`.
- The 367 pre-manifest rows include ten cases where the raw METAR coded UTC day,
  hour, or minute differs from API `obsTime`. They involve `K1YT`, `KBKF`,
  `KGXF`, `KMGE`, `KSEQ`, and `KTCM`. All 291 post-manifest rows matched at the
  UTC day/hour/minute level.
- In one post-manifest `KHUM` row, AWC `receiptTime` precedes API `obsTime` by
  216 seconds. This is another reason to retain local first capture, source
  receipt, API report time, API observation time, and raw report time as
  separate fields.
- API `reportTime` differs from `obsTime` by zero to 900 seconds in this
  snapshot. AWC's product documentation says the coded METAR time is the actual
  report time in UTC. The raw coded time and `obsTime` should therefore be
  cross-checked; a disagreement is a data-quality exception, not an invitation
  to choose whichever timestamp is more convenient.

The local ledger, poll-event, and stdout file sizes, hashes, and write times
are bound in `AWC_CAPTURE_LINEAGE_AUDIT_20261028.json`. Each file was stable
while this read-only snapshot was parsed. No owner files were edited, no lock
was removed, and no collector was restarted.

## Limits and next dependency

This is a capture-lineage audit only. The latest follow-up does not establish
complete neighbor feature coverage at each decision, satisfy the 75-date
confirmation gate, or show weather skill or executable Kalshi value. The owner
must bind the earlier smoke-run records separately, explain the two long gaps,
and complete the full 24-hour integrity/resume audit before this capture is
accepted. The raw METAR time used for modeling must pass consistency checks
against API `obsTime`.

## Sources

- [Aviation Weather Center METAR report format and time fields](https://aviationweather.gov/help/data/)
- [Aviation Weather Center Data API](https://aviationweather.gov/data/api/)
