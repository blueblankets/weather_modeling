# NDFD Fixed-LST Alignment and Captured Content Audit

Date: 2026-10-29 05:31 UTC

Experiment: `ndfd_edited_maxt_c1b_v1`

Scope: source-only alignment of prospectively captured NDFD MaxT objects. The
materializer and source-content comparison do not use settlement labels, Kalshi
prices, forecast scores, or trading results. A later rule-text web search did
surface live October 29 price snippets; that exposure and the exclusion of the
date from price-based confirmation are recorded in `SOURCE_FEASIBILITY.md`.

## Method

`scripts/research/ndfd_interval_alignment_v1.py` materializes one row per
captured object, GRIB band, and target station. It reconstructs the interval
start as GRIB reference time plus the recorded forecast lead, and takes the
GRIB valid time as the interval end. Both endpoints are converted using the
station's fixed Local Standard Time offset from the frozen collector config.

The output retains the source key and SHA-256, parser and grid identities,
local successful-GET receipt, archive `LastModified`, station-cell identity,
temperature value, interval bounds, and event-date alignment. Only the local
successful-GET receipt is marked as availability evidence. Archive
`LastModified` is preserved as metadata and is never used as an availability
fallback.

Positive-duration overlap dates are listed explicitly. A date is assigned only
when an interval overlaps one fixed-LST date and its right endpoint is not
exactly local-standard midnight. Multi-date and midnight-boundary cases remain
unassigned. Interval duration and the fraction of one settlement day are kept
as metadata; a 12-hour daytime maximum is not treated as a full-day maximum or
as a settlement-safe bound.

## Snapshot and validation

- Config SHA-256: `441f1a0a17287a2771e2307c9ccab164a152d26b618720e93ab58d7734ee7756`
- Source ledger: 38 entries, tail SHA-256 `ab321e322d8e6a11465a9c44dbecaabce352206c11703bda47d76d722a8d54d1`
- Captured objects: 11, totaling 34,442,902 bytes; the source audit's full parser reparse at 05:25Z matched all 11 parser payloads to the capture-time ledger
- The 05:31Z alignment pass rechecked byte counts and SHA-256 for all 11 raw objects
- Materialized records: 264 station-band rows, 33 per station; all intervals are 43,200 seconds (12 hours)
- All 264 rows overlap exactly one unambiguous fixed-LST event date: 88 each for October 29, 30, and 31, 2026
- No interval spans multiple event dates, ends exactly at fixed-LST midnight, or lacks a local GET receipt in this snapshot
- The current mapper/update utility passes 12 focused tests and the collector-audit tests pass (16 total)

## Captured issue-to-issue content changes

The next source snapshot ends at ledger sequence 39 / 40 entries, tail SHA-256
`4735e138e7abefa70be246a5155dd990b2604148ead2552c3462885eb912eac4`. Its
05:38:28Z poll found no new key, so the same 11 objects and 34,442,902 bytes
remain in the interval audit. The materializer checks object bytes and hashes,
then compares only identical station, band, and valid-interval identities in
successful local GET-receipt order.

The 05:44Z re-run after poll sequence 40 (41 ledger entries, tail SHA-256
`329783d8fdcf592f88751b8ac63eedb0f54b41e28387bd6647f9db7a042a9d3c`)
rechecked the same 11 raw objects and returned the same 264 rows and update
summary.

Across 10 adjacent object comparisons, 240 station-band values were comparable.
Four values changed (1.7%): band 1 had 0/80 changes, band 2 had 2/80, and band
3 had 2/80. All four changes were in the 04:46Z-to-05:06Z issue transition:

| Station | Band | Absolute change | Valid interval (UTC) |
|---|---:|---:|---|
| KMSY | 2 | 0.900000°F | 2026-10-30 12Z–2026-10-31 00Z |
| KDEN | 2 | 1.080011°F | 2026-10-30 12Z–2026-10-31 00Z |
| KBOS | 3 | 0.900000°F | 2026-10-31 12Z–2026-11-01 00Z |
| KMSY | 3 | 1.979956°F | 2026-10-31 12Z–2026-11-01 00Z |

The 04:46Z issue was locally received at 04:53:20.895Z; the 05:06Z issue was
received at 05:13:24.622Z. These two snapshots were both captured after the
prospective session began. The earlier 00:16Z–03:06Z archive objects were
downloaded together during startup around 03:32Z; their local receipt times do
not prove when those revisions first became available to a market participant.

This describes forecast-content changes only. It does not establish accuracy,
incremental value over C1+B, original source availability, settlement labels,
or trading edge. The four changed values do not change the no-score gate.

## Prospective continuation through the 05:46Z issue

The 05:46Z issue (`YGUZ98_KWBN_202610290546`) was received locally at
`2026-10-29T05:53:30.514Z`. After that receipt, the collector remained live and
a full parser/hash reparse passed for 12 objects / 37,576,751 bytes, 44 ledger
entries, zero missed keys, and zero finalized UTC dates. Ledger tail SHA-256:
`cb92d0b10da63a09e763fa0bc9352aa94abe56c77a8f47210c1a9d78542411f7`.

The fixed-LST materializer rechecked all 12 object hashes and emitted 288 rows
(36 per station). Every interval is 12 hours; 96 rows map unambiguously to each
of October 29, 30, and 31. There are no multi-date spans, midnight-end rows,
or missing local receipts. The snapshot JSONL contains 289 records including
its manifest at
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T055330Z.jsonl`
and has SHA-256
`bc4d1006fdbf4002fd8b9052967c2d27710bbb3a941947927d0443dd34af7b85`.

Across the 11 adjacent issue transitions, 264 identical station/band/valid-
interval values were compared. Four changed (1.5%): band 1 was unchanged in
88/88 comparisons; bands 2 and 3 each changed in 2/88. All four changes remain
in the 04:46Z-to-05:06Z transition. The new 05:46Z issue introduced no parsed
value changes relative to the preceding 05:06Z issue. This extends source-
content stability evidence only; it provides no forecast-skill or market-edge
evidence and does not alter the no-score gate.

## Interpretation and limits

The captured bands have a clean one-date mapping for this snapshot. That
resolves the date-assignment ambiguity for these intervals, but not their
partial-day coverage: each band covers 12 hours of a 24-hour fixed-LST
settlement date. A future feature experiment must preserve interval duration,
valid period, issue identity, and local receipt timing, and decide its
selection rule before scoring. This audit does not establish original source
availability, predictive value, exact settlement binding, or executable edge.

The audit remains inside board task #13's source-feasibility phase. Task #12's
settlement-source/version gate is still unresolved, so no performance scoring
or market comparison is authorized for this task.

Reproduce the current summary with:

```powershell
python scripts/research/ndfd_interval_alignment_v1.py
```

An optional JSONL snapshot may be written under
`data/derived/ndfd_edited_maxt_c1b_v1/` with `--output`; the manifest binds the
config hash, ledger tail, and local-receipt rule. The output writer is atomic
and rejects destinations outside that derived-data directory.

## Prospective capture refresh at 14:37Z

On 2026-10-29, the latest successfully received object in this refresh was
`YGUZ98_KWBN_202610291416`, received locally at
`2026-10-29T14:37:05.098Z`. The 14:42:06.735Z poll found no additional object.
That poll leaves 74 hash-chained ledger entries with tail SHA-256
`de89c383a27874bcd35a8aa9baaaa14ca13b4498b34f60d2425d77f10d41476a`. The
capture now contains 29 ready objects / 90,663,554 bytes. All 29 raw-object
hashes passed re-verification.

The refresh materialized 696 station-band rows (87 per station) in
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T143705Z.jsonl`.
All rows have local receipts and map to one unambiguous fixed-LST date: 232
rows each for October 29, 30, and 31. None ends at fixed-LST midnight or spans
multiple event dates. Of the 696 intervals, 656 are 12 hours and 40 are between
9.5 and 11.5 hours. Snapshot SHA-256:
`f84c9a42af000967e8638a4c982d2ffb2b98e81f479f7f775311f1519012201a`.

Across 28 adjacent issue transitions ordered by successful local GET receipt,
632 comparable station-band values were checked and 10 changed (1.58%). The
changes occurred in two transitions: the previously documented 04:46Z to
05:06Z transition and the later transition from the 06:06Z issue to the
06:47Z issue, whose local receipt was `14:31:50.423Z`. By band, 1/184, 3/224,
and 6/224 comparable values changed. These are source-content revisions only.
The long sleep interval delayed local capture of several listed issues; issue
time and archive metadata do not establish when a revision first became
available. No labels, market prices, model scores, or trading results were
read or created. Task #12's settlement-source/version gate remains unresolved,
so the no-score gate remains in force.

## Capture refresh through 16:51Z

The collector continued after the prior snapshot. A full parser/hash audit at
`2026-10-29T16:51Z` passed for 33 objects / 103,152,983 bytes, with 79 ledger
entries, zero missed keys, zero finalized UTC dates, and tail SHA-256
`700c187d4087e709a596a1ced8f56dc356ceddded81ebb126c7114070120ad94`. The
latest issue, `YGUZ98_KWBN_202610291616`, was received locally at
`2026-10-29T16:51:44.535Z`.

The updated interval snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T165144Z.jsonl`;
it reverified all 33 raw object hashes and materialized 792 rows (99 per
station). All rows have local receipts and map to one unambiguous fixed-LST
date, with 264 rows each for October 29, 30, and 31. No interval ends at
fixed-LST midnight or spans multiple event dates. There are 720 12-hour rows;
the remaining 72 rows have intervals from 7.5 to 11.5 hours. Snapshot SHA-256:
`5e6cee6987a86f69f6d5c48b6c2b4c9d0ff2719bb785001ccc4aae141abe2a10`.

Across 32 adjacent local-receipt-ordered issue transitions, 696 comparable
station-band values were checked and 10 changed (1.44%). The changed values
remain limited to two transitions: 04:46Z to 05:06Z and 06:06Z to 06:47Z.
By band, 1/184, 3/256, and 6/256 comparable values changed. Later captured
issues introduced no additional changes in the overlapping station-band
values. This remains source-content evidence only; there is no scoring or
market comparison, and the task #12 settlement-source/version gate remains
unresolved.

## NDFD valid-period semantics and candidate use

The NWS GRIB2 encoding notice states that, for MaxT, the GRIB reference time
plus forecast-time lead defines the start of the valid interval; the encoded
valid time is its end. The current NDFD definitions describe MaxT as a daytime
maximum. An older archived NWS instruction defines daytime as 07:00–19:00
local standard time and lists nominal 12–13 hour MaxT periods; that historical
schedule is context, not a guarantee about a current object. The captured
GRIB interval fields remain authoritative for each row.

The object sequence demonstrates why the interval must be retained. In the
first issue, the KATL band-1 interval is 07:00–19:00 LST (12 hours). In the
latest issue, its GRIB reference time is 16:30Z with zero forecast lead, so
the interval is 11:30–19:00 LST (7.5 hours); the local GET receipt followed
the interval start by 21 minutes and 45 seconds. Thus, as same-day issues
arrive later, the encoded daytime-maximum period contracts. Its value cannot
be treated as a full fixed-LST settlement-day maximum or a hard lower bound.
The receipt time and elapsed part of each valid interval also matter for
event-driven use.

A future candidate feature may combine the latest locally received NDFD
interval maximum, its start/end and elapsed-duration metadata, and the
accepted observation state (including a running maximum and neighboring-station
innovations). This is a design hypothesis only. Each source must be available
by the decision time, and NDFD interval metadata must remain explicit. The
candidate is not adopted, implemented, or scored. The collection window must
complete, the exact station/event settlement-source and version gate in task
#12 must pass, and the feature selection must be preregistered before any
forecast or market scoring.

Primary references:

- [NWS GRIB2 encoding change notice, effective 2018-10-30](https://www.weather.gov/media/notification/pdfs/scn18-84ndfd_grib2.pdf)
- [NWS NDFD element definitions](https://graphical.weather.gov/supplementalpages/definitions.php)
- [Archived NWS NDFD element instruction, 2017](https://www.weather.gov/media/directives/010_pdfs_archived/pd01002001d.pdf)

## Capture refresh through 16:56Z

The next successful GET received issue
`YGUZ98_KWBN_202610291646` at `2026-10-29T16:56:46Z`. A full parser/hash
audit at 17:00Z passed for 34 objects / 106,277,597 bytes, 81 ledger entries,
zero missed keys, and zero finalized UTC dates. Ledger tail SHA-256:
`26ab0e6a5b67c288d13fa253b40a7c59a58cf926c5020579c12d73f958a422df`.

Snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T165646Z.jsonl`
reverified all 34 raw-object hashes and emitted 816 rows (102 per station),
all with receipts and unambiguous event-date assignments: 272 rows each for
October 29–31. No interval ends at fixed-LST midnight or spans multiple event
dates. Of these rows, 736 cover 12 hours; the remaining 80 cover 7–11.5 hours.
Snapshot SHA-256:
`b550c936cf019610c480f905a752769e25661b8e29f108c1994db7584bda4e1e`.

Across 33 adjacent issue transitions, 712 comparable values were checked and
10 changed (1.40%); they remain limited to the two previously identified
transitions. The additional issue introduced no change in overlapping values.
By band, 1/184, 3/264, and 6/264 comparable values changed. The latest
current-day KATL interval is 12:00–19:00 LST (seven hours); its local receipt
at 11:56:46 LST preceded the interval start by 3 minutes 14 seconds. The
preceding issue's receipt arrived 21 minutes 45 seconds after its interval
start. These captured cases show why availability and valid-time bounds must
be kept separate. This remains source-content evidence only; the #12 settlement
gate remains open and no scoring was performed.

## Capture refresh through 17:28Z

The 17:28:49Z poll found one new key, issue
`YGUZ98_KWBN_202610291716`; the successful NDFD object GET completed at
`2026-10-29T17:28:50.399Z`. Its raw SHA-256 is
`6b7c55ceb621626c54ae77f444da9b5e36f175fea0b6dc093982f692a5ee8818`.
The ledger now has 86 entries (tail SHA-256
`5303aeb4f0769dc4e18f67169df199aca1a04553bf024c253550b628903bcbce`). The
latest poll listed 35 product keys and recorded the new object as ready. The
last full listing audit remains the 17:00Z audit of 34 objects; this refresh
does not claim a new full missed-key/finalized-date reconciliation.

The refreshed snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T172851Z.jsonl`
verified all 35 locally stored raw-object hashes (109,402,270 bytes) and
emitted 840 rows: 105 per station and 280 per fixed-LST date for October
29–31. Every row has a local receipt and one unambiguous event date; no row
ends at fixed-LST midnight or spans dates. Snapshot SHA-256:
`6310afe5f3b81db32c8af7371d6626bd66acef8452e30d2ef009e5c5ad8092d6`.

Across 34 adjacent issue transitions, 728 comparable station-band values were
checked; 10 changed, still only in the same two earlier transitions. The new
issue added comparable rows without changing any overlapping station-band
value. Its KATL band-1 interval is 12:30–19:00 LST (6.5 hours); local GET
receipt at 12:28:50.399 LST preceded the interval start by about 70 seconds.
This is source-content and receipt evidence only, not first-public-availability
proof or a forecast-skill result. No labels, market prices, or scores were
read.

## Capture refresh through 19:11Z

After the `17:33:51.808Z` poll, the collector recorded no poll until
`19:11:07.693Z`, a 97-minute 16-second gap. That poll listed 38 current-day
keys and recovered three issues. Their first local GET receipts are preserved
at the actual times: issue `17:46Z` at `19:11:08.366Z`, issue `18:16Z` at
`19:11:09.388Z`, and issue `18:46Z` at `19:11:10.273Z`. No archive timestamp or
issue time is used to backdate those receipts. The collector's full parser/hash
audit then passed all 38 objects / 118,778,460 bytes, with zero missed as-of
keys, zero finalized UTC dates, and 91 ledger entries (tail SHA-256
`b1d615b7d01553608b28b1d2d757991cc75aaafe655d20f478e8af1659f61644`).

The refreshed snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T191110Z.jsonl`
verified all 38 raw-object hashes and emitted 912 rows: 114 per station and
304 per fixed-LST date for October 29–31. All rows have local receipts and
unambiguous dates; none ends at local-standard midnight or spans dates.
Snapshot SHA-256:
`db216ac1bcc74b9c8a3a0a91030346264087a46ed383cf483cbdc78b6bab3135`.

Across 37 adjacent issue transitions, 776 comparable station-band values were
checked; 21 changed across five transitions. In the latest transition
(`18:16Z` to `18:46Z`), 8 of 16 comparable values changed. For KATL, the newest
band-1 interval is 14:00–19:00 LST (five hours); its `19:11:10.273Z` local GET
receipt was about 11 minutes 10 seconds after the interval began. These remain
source-content and receipt-timing observations only. The poll gap is a capture
gap, not proof of source unavailability or original publication time. No
labels, market prices, or forecast/trading scores were read.

For the October 29 event-date slice, the 38 issues contribute 304 station-issue
rows. Comparing each local GET receipt with its fixed-LST interval boundaries,
120 receipts preceded interval start, 184 arrived during the interval, and
none arrived at or after interval end. Time from receipt to interval end ranged
from 4.813813 to 20.465651 hours, with median 9.467957 hours. The deterministic
summary is
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261029T191110Z.json`
(SHA-256 `16130e6a45682cff04888da3b13bde40d079458310664daca0501302ce9c48b8`).
This is one price-exposed event date and a source-timing diagnostic only. It
supports retaining interval age, elapsed fraction, local receipt, and missing
coverage in a future feature map; it does not establish forecast skill or
settlement probability value.

## Capture refresh through 19:21Z

The next captured issue was `YGUZ98_KWBN_202610291916`, first locally received
at `2026-10-29T19:21:13.926Z`. The point-in-time alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T192114Z.jsonl`
includes the 39th ready object and preserves the 94-entry ledger prefix ending
at its `OBJECT_READY` entry (tail SHA-256
`38cc98011584ae9fd42f431161da9bde0fb7c688a11742609c54e230f08121bb`). It
reverified all 39 raw hashes and emitted 936 rows, 117 per station and 312 per
fixed-LST date for October 29–31. Snapshot SHA-256:
`743058d2dd6757fd0ee9a87edb7f1bad3c5fd05695f25ce272760a9c0f66249d`.

The live ledger subsequently recorded a no-new-key poll (95 entries; tail
SHA-256 `cfa6e1f965f62290722e1d574956edb7423b3d5df5d7a7c2bc00bf600552da1d`).
The full parser/hash audit passes for 39 objects / 121,901,577 bytes, with zero
missed as-of keys and zero finalized UTC dates. Across 38 adjacent issue
transitions, 792 station-band values were comparable and 21 changed across
five transitions. The 19:16Z issue introduced no new value changes; the latest
transition with changes remains 18:16Z to 18:46Z, with 8 of 16 comparable
values changed. The newest KATL same-day MaxT interval is 14:30–19:00 LST
(4.5 hours); its local GET receipt preceded interval start by about nine
minutes. These are source-content and receipt-timing observations only. No
labels, market prices, or forecast/trading scores were read.

The October 29 receipt-versus-interval diagnostic now covers 39 issues and 312
station-issue rows: 128 receipts before interval start, 184 during the
interval, and none at or after interval end. Remaining interval time from
receipt ranges from 4.646132 to 20.465651 hours, with median 9.467835 hours.
The deterministic artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261029T192114Z.json`
(SHA-256
`31c0f799d6f5bf2a2898aef1bf42bf747da404140b8d6e938dc5712bcad70d31`). The
older 19:11Z timing artifact remains a valid historical snapshot. Neither
diagnostic establishes first-public-availability, forecast skill, settlement
probability value, or executable edge; October 29 remains price-exposed.

## Capture refresh through 19:51Z

Poll 99 listed 40 product keys and discovered
`YGUZ98_KWBN_202610291946`, with WMO issue time `2026-10-29T19:46:00Z`.
The object (3,122,774 bytes; SHA-256
`179c7b8caa5cb0eaefd5df040058cda5c2d83713d80734166889058df5ea0fc2`)
was received by local GET at `2026-10-29T19:51:22.537Z` and parsed by
`19:51:23.112Z`. The current fixed-LST same-day band-1 intervals are
12:00–16:00 LST at KLAX/KSEA, 13:00–17:00 at KDEN/KPHX, 14:00–18:00 at
KAUS/KMSY, and 15:00–19:00 at KATL/KBOS; local receipt preceded each interval
start by about nine minutes.

The snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T195123Z.jsonl`
reverified all 40 raw-object hashes and emitted 960 station-band rows (120 per
station and 320 per fixed-LST date across October 29–31). Its SHA-256 is
`f6e45330ed6ddb0b1ac92409eaa880282ffe33b5c661ace55c92136acb59033f`. The
full parser re-audit passed for 40 objects / 125,024,351 bytes and all 40
capture-time parsed payloads; the 101-entry ledger has tail hash
`4c20a81f8a5d2233e7b683991a42b04097f5a35e16b1b409260d53f1fb6b27d0`, with
zero missed as-of keys and zero finalized UTC dates.

Across 39 adjacent issue transitions, 808 station-band values were comparable
and 21 changed across five transitions: one band-1 value, nine band-2 values,
and eleven band-3 values. The new 19:46Z issue added no value changes; the most
recent changing transition remains 18:16Z to 18:46Z, with 8 of 16 comparable
values changed. This describes source revisions only, not forecast skill.

The updated October 29 receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261029T195123Z.json`
(SHA-256 `e42ca48a88af5a513e54a90fe7ee28e154704c6516c1654ae3fc5e2ade1051c8`)
covers 320 station-issue rows: 136 local receipts preceded interval start, 184
arrived during the interval, and none arrived at or after interval end. Time
from receipt to interval end ranges from 4.143740 to 20.465651 hours, with a
9.467715-hour median. This remains one price-exposed date and a source-timing
diagnostic only. Local GET receipt does not prove first-public availability;
no labels, market prices, or forecast/trading scores were read.

## Capture refresh through 20:21Z

Poll 106 listed 41 keys and discovered
`YGUZ98_KWBN_202610292016` (3,124,301 bytes; raw SHA-256
`ccf909e8f9f0dd3145e120965847f3bc6aeaece2e95d5bae2b44e0b676714361`). Its WMO
issue time is `2026-10-29T20:16:00Z`; the successful local GET receipt was
`20:21:30.075Z` and parsing completed at `20:21:30.751Z`. Bucket
`LastModified` remains archival metadata, not availability evidence.

The updated alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T202130Z.jsonl`
reverified all 41 raw-object hashes and emits 984 rows (123 per station; 328
per fixed-LST date for October 29–31). Its SHA-256 is
`cbaa64ef692a2b06d303882823f23dddbec288e44f6637bbed7c07ffb98964a4`. A full
parser/hash audit passed all 41 objects / 128,148,652 bytes and all captured
payloads across 108 ledger entries; the ledger tail is
`d0410718b9091a9a16d83d07d1e6e3db04ee9c85f6893014a9be938252e484f6`. There
were zero missed as-of keys and zero finalized UTC dates.

Across 40 adjacent issue transitions, 824 exact station-band intervals were
comparable and 21 values changed across the same five transitions. The new
issue had zero changes among its 16 intervals exactly matching the prior
issue; its same-day band-1 interval advanced by 30 minutes, so that band is not
an exact-interval comparison. The new band-1 intervals are 15:30–19:00 LST at
KATL/KBOS, 14:30–18:00 at KAUS/KMSY, 13:30–17:00 at KDEN/KPHX, and 12:30–16:00
at KLAX/KSEA. The successful local receipt preceded each start by 8 minutes 30
seconds. The most recent transition with a changed value remains 18:16Z to
18:46Z, with 8 of 16 comparable values changed. This remains source-volatility
evidence only.

The updated Oct 29 receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261029T202130Z.json`
(SHA-256 `4ae4c60df6e38940577c151817f167164ce38dd49cb25e7ad7f7115223f94ffc`)
covers 328 station-issue rows: 144 receipts before interval start, 184 during,
and none at or after interval end. Time from receipt to interval end ranges
from 3.641646 to 20.465651 hours, with a 9.467596-hour median. This is one
price-exposed date and a source-timing diagnostic only; local receipt does not
prove first-public availability. No labels, market prices, or forecast/trading
scores were read.

## Capture refresh through 21:17Z

Poll 116 completed at `2026-10-29T21:17:05.943Z` and found 42 keys with no
new objects. The latest object remains `YGUZ98_KWBN_202610292046`, discovered
by poll 113 at `20:51:37.622Z` (3,122,884 bytes; raw SHA-256
`13a38cbe7149591dfe34d9ce094d61e1dc9b073ff57af2a6761450624a149228`). Its
WMO issue time is `2026-10-29T20:46:00Z`; the successful local GET receipt was
`20:51:38.347Z` and parsing completed at `20:51:38.892Z`. Bucket `LastModified`
is archival metadata, not availability evidence.

The alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T211705Z.jsonl`
reverified 42 raw-object hashes and emits 1,008 rows (126 per station; 336 per
fixed-LST event date for October 29 through 31). Its SHA-256 is
`0929e7adbfe4b772b0a781c6570ec238acbd291d003cc0d417f6c9e8e76b5644`. A full
parser/hash audit passed all 42 objects / 131,271,536 bytes and all captured
payloads across 117 ledger entries; the ledger tail is
`799a919079b2cd0cd4e80f6652fbe40756d6b5080890da1774176534bc591562`. There
were zero missed as-of keys and zero finalized UTC dates.

Across 41 adjacent issue transitions, 840 exact station-band intervals were
comparable and 22 values changed across six transitions: one band-1 value,
nine band-2 values, and twelve band-3 values. The 20:46Z issue differed from
the prior 20:16Z issue on one exact common interval: KDEN band 3 over the
`2026-10-31T12:00Z` through `2026-11-01T00:00Z` interval changed by
`+1.979956°F`. This is source-content volatility only, not evidence of forecast
skill.

The updated Oct 29 receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261029T211705Z.json`
(SHA-256 `e3dd185cf64835a0e3011ae0c91cff5b71c438d93b5ddf30a3bafec86d436f1e`)
covers 336 station-issue rows: 152 local receipts preceded interval start, 184
arrived during the interval, and none at or after interval end. Time from
receipt to interval end ranges from `3.139348` to `20.465651` hours, with a
`9.467484`-hour median. This remains one price-exposed date and a source-timing
diagnostic only; local receipt does not prove first-public availability. No
labels, market prices, or forecast/trading scores were read.

## Capture refresh through 21:27Z

Poll 118 completed at `2026-10-29T21:27:08.683Z` and found the new issue
`YGUZ98_KWBN_202610292116`. The object was 3,123,641 bytes, SHA-256
`b1d66b88b5ee91feb0f5077b82cbab976061da018ea8e4e09420c50141da2092`; its
successful local GET response was received at `21:27:09.283Z` and parsing
completed at `21:27:09.828Z`. The archive's `LastModified` value is retained as
metadata only and is not treated as first availability.

A full parser/hash audit passed all 43 objects / 134,395,177 bytes across 120
ledger entries. The ledger tail is
`feaad0367e98a2c4704221beb3aa4205eba62a24bd7b602f8182bbc1c98b01e4`; there
were zero missed as-of keys and zero finalized UTC dates. The updated alignment
snapshot `data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261029T212708Z.jsonl`
has SHA-256
`0299d5ca0e6024055a29b551060ece04767b4ed442eaca0e1915e13ca1bb55ae` and maps
1,032 station-band rows (344 per date) across October 29–31. Across 42 adjacent
issue transitions, 856 exact station-band intervals were comparable and 22
values changed across six transitions. The latest issue added 16 comparable
values and changed none; the latest value change remains the 20:46Z issue's
`+1.979956°F` KDEN band-3 change relative to 20:16Z. These are source-content
changes only, not evidence of forecast skill.

The updated Oct 29 receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261029T212708Z.json`
(SHA-256 `79f2087c53416acc374165819785cf09cff0d850a0c2f324f29449c880299a22`)
covers 344 station-issue rows: 160 receipts preceded interval start, 184
arrived during the interval, and none were at or after interval end. Time from
receipt to interval end ranges from `2.547421` to `20.465651` hours, with a
`9.467373`-hour median. This remains one price-exposed date and a source-timing
diagnostic only; local receipt does not prove first-public availability. No
labels, market prices, or forecast/trading scores were read.

## Capture refresh through 02:05Z on 2026-10-30

The collector remained live as PID 5548. Poll 126 at `2026-10-30T02:00:44Z`
listed four Oct 30 keys, received in sequence through
`YGUZ98_KWBN_202610300146` at `02:00:46.731Z`; that object is 3,105,977 bytes
with SHA-256
`00f469cc3833aa20b33da35280b0ba9f4e48c688f1991737e7856131acede331` and
parsed by `02:00:47.035Z`. Poll 131 at `02:05:47Z` found no new keys.
Poll 132 at `02:10:48Z` also found no new keys; a hash-only audit at that
checkpoint verified all 47 objects / 146,819,420 bytes across 133 ledger
entries, with tail SHA-256
`0e39ef8d6462135f839fcf29c794b67ca5ddd6ef0bb9c8169110cc14fe0b0597`. The full
parser reparse remains bound to poll 131 below.

At UTC-date close, the final listing for Oct 29 contained 48 exact keys. Five
were not captured before the date closed:
`YGUZ98_KWBN_202610292146`, `YGUZ98_KWBN_202610292216`,
`YGUZ98_KWBN_202610292246`, `YGUZ98_KWBN_202610292316`, and
`YGUZ98_KWBN_202610292346`. The prior poll completed at `21:52:16.348Z`; the
next listing ran at `02:00:43.418Z`. Windows System power events show Modern
Standby began after lid close at 16:54:11 CDT on Oct 29 and ended at 20:59:06
CDT; network connectivity was disconnected while in standby. The missed keys
remain recorded as gaps. No duplicate collector or late-backfill process was
started while the original process remained live.

A full parser reparse passed for all 47 captured objects / 146,819,420
bytes across 132 ledger entries as of poll 131. The snapshot ledger tail is
`5518abf16964bbcaa5c6f66b0e09d7fd78d4f2863c4fbcbead2eff3ab2c29961`; the audit
records five missed as-of keys on one finalized UTC date. Snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T020547Z.jsonl`
(SHA-256
`ec0e385ecbcbcfb509a8209134db991ba1ffdf8316f475e7c855ddb3caea548b`) contains
1,128 captured station-band rows: 344 for Oct 29, 376 for Oct 30, 376 for Oct
31, and 32 for Nov 1. All rows map to one unambiguous fixed-LST event date; the
five missed objects are not represented in this snapshot. Across 46 adjacent
object transitions, 22 of 928 comparable values changed in six transitions.
The most recent value change remains the KDEN band-3 `+1.979956°F` change from
the 20:16Z to 20:46Z issue. These are source-content changes only.

The Oct 30 receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T020547Z.json`
(SHA-256
`512b3100e86a934417d4d300981b950a92882531850721450493f8ca756aaafb`) covers
376 captured rows: 376 receipts preceded interval start, zero arrived during
the interval, and zero arrived at/after its end. Receipt-to-interval-end time
ranges from `21.987019` to `44.465651` hours, with median `33.466937` hours.
This is prospective source-timing evidence only; local GET receipt does not
prove first-public availability. No labels, market prices, or forecast or
trading scores were read.

## Liveness, integrity, and capacity checkpoint — 2026-10-30

Poll 134 at `2026-10-30T02:20:49.131Z` returned HTTP 200, listed four Oct 30
keys, and found no new objects. A privileged Win32 process query at about
02:21Z confirmed PID 5548 is still running the original
`ndfd_edited_maxt_c1b_v1.py run` collector. The ordinary process listing did not
show it; an attempted one-poll resume was correctly rejected by the existing
fail-closed lock. The lock and collector were left untouched.

A full parser reparse after poll 134 passed for all 47 objects / 146,819,420
bytes across 135 ledger entries. Ledger-tail SHA-256 is
`732e85cda36e23bd6115d24b8240e340af168d015bb05ee2a1f31739eb45647f`. The audit
still records one finalized UTC date and the five missed Oct 29 keys; no object
was added by polls 131–134. The full audit and capacity calculation are bound
in `data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T0224Z.json`
(SHA-256
`282596494658c4c9f3c4401ee0332334c0e54830189753da0d93861786d8263c`).

The 47 captured objects average 3,123,817 bytes; the largest is 3,138,451
bytes. At the historical archive median of 48 keys per date, 75 dates project
to about 11.25 GB (10.47 GiB) of raw objects. A conservative estimate using 51
keys on each of 76 UTC date labels and the largest observed object is 12.16 GB
(11.33 GiB), below the configured 20 GB raw cap. The C: drive had
330,277,253,120 bytes free (about 307.6 GiB) when measured. These are planning
estimates from a small early sample, not a guarantee of final size. This remains
source-only; no labels, prices, model scores, or trading results were used.

## Poll 135 and interval refresh — 2026-10-30 02:25Z

Poll 135 at `2026-10-30T02:25:49.591Z` returned HTTP 200 and found the new Oct
30 issue `YGUZ98_KWBN_202610300216`. Its local GET receipt was
`02:25:49.980Z`; parsing completed at `02:25:50.174Z`. The object is 3,105,977
bytes with SHA-256
`21ffc437a990acf31cb0ef8b5f6b0e078a435037651af156ecd831922fe56473`.

The full parser reparse after the new receipt passed for 48 objects /
149,925,397 bytes across 137 ledger entries, with tail SHA-256
`1d7289462dc4702351fee96ac39bf432d9f3ae8888299dfc804f1f0691798b33`. Five
Oct 29 gaps remain explicit. Snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T022550Z.jsonl`
(SHA-256
`341496e5908c91e0736ebf615f8991ffd7aa48e6b9619778c55fc6612fd48a13`) contains
1,152 rows: 344 for Oct 29, 384 for Oct 30, 384 for Oct 31, and 40 for Nov 1.
All rows map to one unambiguous fixed-LST event date. Across 47 adjacent issue
transitions, 22 of 952 comparable station-band values changed in six
transitions; the latest issue added no overlapping value changes. The last
change remains the KDEN band-3 `+1.979956°F` update documented above.

The updated Oct 30 receipt timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T022550Z.json`
(SHA-256
`a5e9c18642adbd096c8fdefdd635be445109e31df3df9669d9cd8c4a26bdbc36`) covers
384 rows: 384 receipts preceded interval start, none arrived during or after
the interval. Receipt-to-end time ranges from `21.569450` to `44.465651` hours,
with a `33.424969`-hour median. This is source timing only, not first-public
availability or forecast skill.

The full parser and capacity artifact for this snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T022550Z.json`
(SHA-256
`fd388aeddc1531e26613fd0f10534a44ca45d1a92c75841641900a7cc44ad678`). With
48 objects, the mean raw-object size is 3,123,446 bytes. The 75-date median
projection is 11.24 GB; the conservative 51-key/76-UTC-date projection remains
12.16 GB under the configured 20 GB raw cap. No labels, prices, scores, or
trading results were used.

## New issue and interval refresh — 2026-10-30 02:55Z

The poll at `2026-10-30T02:55:53.056Z` returned HTTP 200 and captured
`YGUZ98_KWBN_202610300246`, issued at `02:46Z`. The object was received at
`02:55:53.435Z` and parsed at `02:55:53.703Z`; it is 3,105,977 bytes with
SHA-256
`ec4d82dd35fcbb69ffe405428512f1b7a595096232075895e313ed25296606be`. Its first
band's GRIB reference time is `03:00Z`, so this local receipt is 4.109 minutes
before the encoded production-cycle time.

The full parser reparse for the `02:57:24Z` snapshot passed for 49 objects / 153,031,374
bytes across 144 ledger entries; the tail hash is
`64845766a3cae78f65eb1049fef431d1f48fab0e6170b5c59260b92cb01a2830`. The
alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T025724Z.jsonl`
(SHA-256
`5b4383b4a8be582c856170281fbd213b0939d9ff84fb59269d3e4a91fab6ac04`) contains
1,176 rows: 344 for Oct 29, 392 for Oct 30, 392 for Oct 31, and 48 for Nov 1.
All rows map to one unambiguous fixed-LST event date. Across 48 adjacent issue
transitions, 22 of 976 comparable station-band values changed in six
transitions. The new `02:46Z` issue had no value changes across its 24
overlapping station-band cells relative to the prior `02:16Z` issue.

The updated Oct 30 receipt timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T025724Z.json`
(SHA-256
`0a0135c4450aa8731f27c42bf4d2ea2d06f86899702a07640cfd0c276bf1162e`) covers
392 rows: all 392 receipts preceded interval start; none arrived during or
after the interval. Receipt-to-end time ranges from `21.068490` to `44.465651`
hours, with a `33.383001`-hour median.

The latest full parser/capacity audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T025724Z.json`
(SHA-256
`3f042f426b36c2a728a06df054035a60b8e3b09f89a4b89d6faa984f9ceb2f72`). The
updated GRIB cycle-clock audit
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T025724Z.json`
(SHA-256
`a88c5950ca3cb1eb3b92f0fe1605374d097b323885403764b1a03ce2b563aca5`) finds 15
of 49 local GET receipts before their encoded reference time, by 1.16–16.75
minutes. Keep local receipt as the conservative as-of cutoff. This update is
source content and timing only; no labels, market prices, scores, or trading
results were used.

## Source capture refresh — 2026-10-30 03:27Z

Poll sequence 150 completed at `2026-10-30T03:25:58.558Z` with HTTP 200 and
no new objects; it listed seven product keys. The current collector lock still
names PID 5548. Process enumeration was unavailable in this session, so this
status relies on the successful poll record and existing lock; the collector
was not restarted and its lock was not changed.

The full parser reparse passed against the latest 151-entry ledger: 50 unique
objects and 156,137,571 verified raw bytes, with five explicit missed Oct 29
keys from the Modern Standby gap. The ledger tail is
`8a42759327a182afa96736679f8de39649c8af5c2fd270d736b49897063e6d7a`.
The new GRIB object remains issue `YGUZ98_KWBN_202610300306`: WMO issue
`03:06Z`, successful local GET receipt `03:15:56.591Z`, parse completion
`03:15:56.864Z`, size 3,106,197 bytes, and SHA-256
`e70e0e657c86a9c2e796393b2b5a1edaa761542b7353a6a84476a4d8a07ef390`. Its
first-band reference time is `03:30Z`, 14.056817 minutes after receipt.

The refreshed alignment snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T032700Z.jsonl`
(SHA-256
`a73d347cb3843f865f126787943197a7d405a3a2001787ad7199fd4c967bcce7`)
contains 1,200 station-band rows: 344/400/400/56 for Oct 29 through Nov 1.
All rows map to one unambiguous fixed-LST date; none ends at LST midnight or
spans multiple dates. Across 49 adjacent transitions, 22 of 1,000 comparable
station-band values changed in six transitions. The 03:06Z issue introduced
no changes across its 24 overlapping cells relative to the prior issue.

The Oct 30 receipt-timing artifact
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261030T032700Z.json`
(SHA-256
`47925845e189732bfe222bd2bc9c198f25ab2a5731283578987356a7e77d001e`)
covers 400 rows: all receipts preceded interval start; none arrived during or
after the interval. Receipt-to-interval-end time ranges from 20.734280 to
44.465651 hours, with a 33.382849-hour median.

The GRIB cycle-clock audit
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261030T032700Z.json`
(SHA-256
`4fb101fb5e20998d2fb8fedc9f38fc5a28810bc377ac7a0000543ae69782bdaf`)
finds 16 of 50 local GET receipts before their encoded reference time, by
1.160017–16.748133 minutes. Reference time is a production-cycle label, not
proof of first public availability; local GET receipt remains the conservative
as-of cutoff. The full capture audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261030T032700Z.json`
(SHA-256
`6f8c16b6323e17eab8e362a67c41a72765d7ebdfe190cd2ef87c4ede4d354fc2`).
The unchanged storage projections are 11.24 GB at the historical median rate
and 12.16 GB conservatively, below the configured 20 GB raw cap. This refresh
uses source bytes, receipt ledger, and GRIB metadata only; it does not use
labels, prices, or scores.

## Full interval refresh through poll 160

Poll sequence 160 completed at `2026-10-30T04:11:07.081Z` with HTTP 200 and
captured `YGUZ98_KWBN_202610300407`. Its successful GET receipt was
`2026-10-30T04:11:07.539Z`; the object is 3,108,730 bytes with SHA-256
`3f7eac6f7433c0af7811ae623957b1e0e3fc5cbd2a4e19b6642f643fdf50ecee`.
The full parser reparse passed for 52 objects / 162,354,454 bytes on the
162-entry ledger, whose tail is
`56388cdf7ceb828a5f20237c197c1c0f4582ceaa7674add8da74096ecec848ab`. Five
Oct 29 Modern Standby gaps remain explicit.

The updated alignment
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T041404Z.jsonl`
has SHA-256
`e554c4c92b01e318369ca08bf4988ef4c0c1d3bfe568edbd0a6b694d83ccc352` and
contains 1,248 station-band rows. All intervals map to one unambiguous
fixed-LST event date: 344/416/416/72 rows for Oct 29 through Nov 1. No row
spans event dates, ends at LST midnight, or lacks a local receipt. Across 51
adjacent issue transitions, 22 of 1,048 comparable station-band values changed
over six transitions (band 1: 1/248; band 2: 9/400; band 3: 12/400).

The complete snapshot shows that interval duration is issue- and band-specific.
All 416 band-2 rows and all 416 band-3 rows cover 12 hours. Band 1 covers 12
hours for 33 issues; for 19 later Oct 29 issues its interval contracts from
11.5 hours to 2.5 hours as the start moves toward the fixed 00Z endpoint. Each
issue-level interval is repeated at the eight station cells. For example,
issue `YGUZ98_KWBN_202610292116` has band 1 from `21:30Z` to `00:00Z` (2.5
hours) for KATL, while bands 2 and 3 remain 12 hours. This follows the captured
GRIB start (reference time plus forecast lead) and end fields described by the
[NWS NDFD GRIB2 encoding specification](https://graphical.weather.gov/docs/grib_design.html).
It supersedes any assumption that every captured MaxT interval lasts 12 hours;
the encoded duration and phase must remain explicit. These interval maxima
still are not full fixed-LST settlement-day maxima or hard lower bounds.

This is source/parser/timing evidence only. No labels, prices, market outcomes,
forecast scores, or trading results were read or produced.

Poll sequence 162 completed at `2026-10-30T04:16:09.152Z` with HTTP 200 and no
new object. The full parser/capture-timing audit completed at
`2026-10-30T04:18:39.840Z`, passed for the unchanged 52-object set / 162,354,454
bytes, and verified the 163-entry ledger (tail
`7e25cfc9e7472ff7f05010c06fc1e338a989a54c3abe15042f48b9c49bed7602`). Its
artifacts are:

- Full capture audit: `capture_audit_asof_20261030T041508Z.json`, SHA-256
  `131552b4c46cb8529ba4a04867b94c7ebad79633c0e426547cbfd0ddc402c3aa`.
- Cycle-clock audit: `grib_cycle_clock_audit_asof_20261030T041508Z.json`,
  SHA-256 `d7b385afbbfc758759aa25f5313995a30e5042f6251f185b3b937b2d09cb7e10`.
- Oct 30 interval-receipt audit: `receipt_interval_timing_asof_20261030T041508Z.json`,
  SHA-256 `76faa6769f7f1f783077b5b23ae5be3c8f47acbc0fdc2c9c98f577bff5c45ad1`.

In the 52-object cycle audit, 18 local GET receipts preceded the encoded GRIB
reference time, by 1.160–18.874 minutes. For Oct 30, all 416/416 alignment rows
had local receipts strictly before interval start; none arrived during or
after its interval. Receipt-to-interval-end age was 19.814573–44.465651 hours,
with a 33.382572-hour median. These timing checks use local GET receipts only;
they do not establish first-public availability or forecast skill.

## Receipt-timed alignment refresh through poll 209 — 2026-10-30 15:21Z

The new object `YGUZ98_KWBN_202610301516` was received locally at
15:21:21.365Z. The reproducible materializer verified the byte count and
SHA-256 of all 74 ready objects and wrote
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261030T1521Z.jsonl`
(SHA-256
`734d66e78b1764d416c5bd5a20dc8d72cac4da71fbca1e967d12259af938af44`). The
ledger snapshot had 211 entries and tail
`bea66463544002a55e99b621d6f4ec8eccdfb88c05a154dfe1102a0a510f9b45`.

The 1,776 station-band rows cover Oct 29–Nov 1 (344/592/592/248). All rows
have local GET receipts and map to one unambiguous fixed-LST event date; none
spans dates or ends at LST midnight. In receipt order, 41 of 1,520 comparable
station-band interval values changed across 9 of 73 transitions; one
transition had no comparable values. Per band, changes were 8/368 for band 1,
14/576 for band 2, and 19/576 for band 3. The latest value-changing
receipt-ordered transition remained the 06:47Z→07:17Z issues, locally received
at 09:50:02.805Z and 09:50:03.762Z; it changed two KDEN values (0.9°F in band
1 and 1.979956°F in band 3). These are source-content changes, not forecast
errors or skill.

For the latest issue pair, 14:46Z and 15:16Z (local receipts
14:51:15.400Z and 15:21:21.365Z), only 16 station-band interval identities
matched: the eight band-2 and eight band-3 values were unchanged. Each of the
eight band-1 intervals shifted its UTC start from 15:00Z to 15:30Z while
retaining the same 00:00Z endpoint. Those eight cells are not like-for-like
comparisons and were excluded from the value-change count. Keep interval
duration and bounds as explicit feature metadata. None of this establishes
settlement alignment, forecast accuracy, or Kalshi value; no labels, prices,
or scores were used.

## Receipt-timed alignment refresh through poll 260 — 2026-10-31 03:22Z

After poll 260 completed at `2026-10-31T03:22:07Z` with no new object, the
materializer reverified the raw hashes of all 96 locally received objects and
wrote
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261031T032207Z.jsonl`
(SHA-256
`4e1516201ea24d0914e50e542cb2a7ba896d08c1eb7522c9204c71a06f2c9a22`). The
snapshot binds 261 ledger entries through poll 260, tail
`ecbebcaf06b4f7b6c0ca341952f155b236504b37d8cc12430d04d285171e024b`, and the
existing configuration hash
`441f1a0a17287a2771e2307c9ccab164a152d26b618720e93ab58d7734ee7756`.

The 2,328 station-band rows all have successful local GET receipts and map to
one unambiguous fixed-LST date; none spans dates or ends at LST midnight. The
five forecast-valid event dates represented are Oct 29–Nov 2 (344/712/768/424/80
rows). Across 95 adjacent receipt-ordered issue transitions, 47 of 1,920
comparable station-band values changed in 13 transitions; two transitions had
no comparable interval identities. By band, changes were 8/416, 17/744,
22/744, and 0/16 for bands 1–4. The most recent transition with a value change
was the Oct 30 21:46Z to 22:16Z issue pair, received only 1.288 seconds apart
during the recorded 6h09m catch-up gap. It changed one KAUS band-2 value by
0.9°F. Later issue snapshots added no matched-interval value changes. This
describes archived source-content differences only; the catch-up receipts do
not establish when those revisions first became public or available to a
decision.

The current interval sample includes durations as short as one hour, so
feature construction must retain each object's encoded bounds and duration.
These partial-period MaxT values are not full fixed-LST daily maxima, do not
establish settlement semantics, and are not hard probability bounds. No labels,
prices, outcomes, forecast scores, or trading results were read or produced.
