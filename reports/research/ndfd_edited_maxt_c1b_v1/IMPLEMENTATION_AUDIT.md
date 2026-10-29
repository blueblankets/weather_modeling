# Collector Fixed-LST Window Audit

Date: 2026-10-29  
Experiment: `ndfd_edited_maxt_c1b_v1`

## Finding

The project settlement window uses fixed Local Standard Time (LST), but the
initial session-window calculation used each station's civil `ZoneInfo` date.
Near a daylight-saving transition, civil midnight and LST midnight differ by
one hour. A collector starting in that hour could wrongly skip an event date
that had not yet begun in LST.

## Current session impact

The live session started at `2026-10-29T03:32:02.112Z`. For the frozen targets,
the LST UTC offsets are KATL/KBOS −5, KAUS/KMSY −6, KDEN/KPHX −7, and KLAX/KSEA
−8. At the recorded start, every station was still on its October 28 LST date,
so the first complete date of October 29 is correct. The planned end
`2027-01-12T08:00:00Z` is midnight after January 11 at the most westerly fixed
offset; the DST transition has already passed. The ledger's start date and end
therefore match the fixed-LST window for this session. The active run was not
restarted, and its receipt history was not rewritten.

## Code correction

New sessions derive the standard offset from January and July `ZoneInfo` samples
for the frozen U.S. station zones, use that fixed offset to count full event
dates and calculate the planned end, and record the station offsets in
`SESSION_START`. This corrects session boundaries around DST without changing
civil-local decision clocks or the currently recorded session. The calculation
is scoped to the eight configured U.S. target stations.

No labels, market prices, or model scores were read for this audit.

## Full parser-output revalidation — 2026-10-29

Review of the capture audit found that `audit(..., reparse=True)` reparsed each
GRIB object but compared only its native grid identity to the capture-time
ledger. A parser could therefore return different station temperatures or
valid-time fields without failing the full audit. The audit now compares the
canonical serialized form of the entire reparsed payload with the recorded
payload and reports `audit_mode` plus `reparsed_verified_objects` explicitly.

Four focused tests pass: identical full payloads pass; changed station values
and changed interval metadata fail closed; hash-only mode skips parsing and
reports zero parser-verified objects. A live full reparse at `05:21Z` passed
for all 11 stored objects / 34,442,902 bytes, with zero missed keys and zero
finalized dates. The same source-capture process (PID 5548) was still live at
`05:21:21Z`. The running collector was not stopped or restarted, and no labels,
market prices, or model scores were accessed.

## Prospective integrity checkpoint — 2026-10-29 20:17Z

Poll sequence 105 completed at `2026-10-29T20:16:28.405Z` with HTTP 200,
40 listed product keys, and no newly discovered objects. The subsequent full
parser/hash audit passed all 40 objects / 125,024,351 bytes across 106 ledger
entries. The ledger tail SHA-256 is
`2c922bda99c724d618ee14d9661c1dfea7f1b751119365aebadfa822c0252fff`; the audit
reported zero missed as-of keys and zero finalized UTC dates. No labels or
market data were read, and no forecasts were scored.

## Full parser re-audit after poll 106 — 2026-10-29

The new issue `YGUZ98_KWBN_202610292016` was locally received at
`20:21:30.075Z`. The full audit then passed 41 objects / 128,148,652 bytes,
with 41 parser-verified payloads across 108 ledger entries. The latest ledger
tail hash is
`d0410718b9091a9a16d83d07d1e6e3db04ee9c85f6893014a9be938252e484f6`; no
as-of keys were missed and no UTC dates were finalized. No labels, prices, or
model scores were used.
