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
