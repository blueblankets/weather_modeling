# NDFD prospective capture continuity audit — 2026-10-31

Experiment: `ndfd_edited_maxt_c1b_v1`

Branch: `codex/ndfd-edited-maxt-c1b-v1`

Status: source integrity and receipt timing only; no forecast or market score.

## Capture gap and date close

The last poll before the UTC date boundary was sequence 244, received at
`2026-10-30T23:01:17Z`. The next listing was sequence 246 at
`2026-10-31T02:46:52Z`, a gap of 225.58 minutes (3 hours 45 minutes 35
seconds). Sequence 245 finalized the October 30 UTC prefix at that time. It
listed 48 product keys: 46 were locally ready and two were recorded as missed
as-of keys:

- `wmo/maxt/2026/10/30/YGUZ98_KWBN_202610302316`
- `wmo/maxt/2026/10/30/YGUZ98_KWBN_202610302347`

These keys were not locally received before the UTC-date close. Their issue
times and S3 `LastModified` values do not establish earlier public or local
availability, so they remain excluded from all earlier decisions.

Poll 246 listed the October 31 prefix and captured five objects, with WMO issue
times from `00:16Z` through `02:16Z`. Their successful local GET receipts were
between `02:46:53Z` and `02:47:00Z`. The ledger therefore preserves their first
observed local availability after the gap; it does not backdate them to issue
or archive modification time.

## Integrity and archive timing

The initial full parser reparse completed at `2026-10-31T02:49:34Z` and passed for 94
unique objects / 296,550,993 bytes on the 252-entry ledger. The ledger tail is
`3d027200184b3766baefb2ef3127133c72a429a64e97f771e3e5ff341b1b3f27`.
Seven missed-as-of keys are now recorded across the two finalized UTC dates:
five from October 29 and two from October 30. The audit artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261031T0247Z.json`
has SHA-256
`3eec47f7304dc1f61c67d2d73756ff3d69044e267909213cacfba15da961475a`.

The 94-object S3 timing snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261031T0249Z.json`
(SHA-256
`09957fd30f8b2d756e5a1933a8612351cbccec35978c2852f7aa657f68dd22f8`). Its
input ledger SHA-256 is
`402575865ccba710f4745abea69c7d4ce7aa0e9c9ee662398aa05884f2d46ead`. S3
`LastModified` minus WMO issue time ranges from 1.73 to 7.38 minutes (median
4.475 minutes). Local GET receipt minus S3 `LastModified` ranges from 0.02 to
458.97 minutes (median 88.33 minutes). These are archive-storage and local
receipt comparisons, not proof of historical public-read timing.

## Operational status and scope

The ledger has no `SESSION_END`; the 75-event-local-date capture remains
incomplete. The lock file still names PID 5548, started at
`2026-10-29T03:33:04Z`. This shell could not enumerate that process, and the
collector's Windows lock check treats access-denied process inspection as
alive. No lock was cleared and no second collector was launched. Ledger
activity establishes that a writer progressed through poll 246, but its
current process identity was not independently confirmed.

No labels, Kalshi prices, payouts, settled outcomes, or forecast scores were
read. Keep successful local GET receipt times as the as-of cutoff. The exact
settlement/source-version gate and separate preregistration remain required
before any scoring.

## Follow-up poll and refreshed integrity audit — 2026-10-31 02:57Z

Poll 252 completed at `2026-10-31T02:52:01Z`, listed six objects, and captured
`YGUZ98_KWBN_202610310246` (WMO issue `02:46Z`, local GET receipt
`02:52:01Z`, SHA-256
`84cc2e01808a2fb86e308beb7a3eb7df42452f8bb2eb23c72ff50070b6d78bd8`).

A refreshed full parser reparse passed for 95 objects / 299,674,617 bytes on
the 254-entry ledger prefix ending at sequence 253, tail
`047caaeec054040c13c83f1e850c9e437bfb1f2aeeee475bcc971bd72521c0ad`. The
audit artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261031T0256Z.json`
has SHA-256
`1a284b5a60bc8c9fc0babf58f85c7bd1863a01d36a932a3e046211809e56b6b0`.

Poll 254 completed at `2026-10-31T02:57:02Z`, listed six products, and added
no object. It is the final row of the current 255-entry ledger, tail
`9aaf3b175b0bd42957fe335895d8567fe888230ba7561cec8779cda23608882d`; no
`SESSION_END` is present. The 95-object timing snapshot
`data/derived/ndfd_edited_maxt_c1b_v1/s3_lastmodified_timing_candidate_asof_20261031T0257Z.json`
has SHA-256
`5e23d33d73314dfa7c3b7ccefe8bd87e71bab86331dbe2df15a5f0725d21c747` and
binds ledger SHA-256
`058ea026c30af8d9cef10a0c5883ceaf92c64a2329c358bebdd2f67d796c42b7`. For 95
objects, issue-to-`LastModified` median is 4.45 minutes and
`LastModified`-to-local-receipt median is 87.94 minutes (range 0.02–458.97).
Historical public-read timing remains unverified; these storage/receipt
statistics do not authorize backdating or scoring.

## Resumed-ledger observation and integrity checkpoint — 2026-10-31 03:12Z

Poll 257 completed at `2026-10-31T03:12:05.549Z`. It captured
`YGUZ98_KWBN_202610310306` with successful local GET receipt
`03:12:05.964Z`, 3,123,433 bytes, and SHA-256
`95227adf62a5394f8e8c774803ac3f7e6f59b91c5a099179a02e6839cee6b9ec`.
The object-ready entry is sequence 258. A full parser reparse passed for 96
objects / 302,798,050 bytes on the 259-entry ledger, tail
`d3a0013d9722faa21b86686a7b840896db70bceb5a669b4ed1d5b4578f0172d1`.
Artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261031T0312Z.json`
has SHA-256
`6c2911fe22fdc188d793353bdbd687f7dc7d7728f2a3cf4de5cfdd12302`.
Seven missed-as-of keys remain; no `SESSION_END` is present.

The lock still names PID 5548 from the original session. This shell's process
enumeration and process-info calls disagree: Toolhelp reports no matching PID,
while `OpenProcess` returns access-denied error 5, which the lock code treats
as alive. A bounded `once` recovery attempt was refused by the built-in lock
with “collector already running”; it did not alter the lock or ledger. Because
poll 257 subsequently advanced the same ledger, preserve the lock and treat
the collector as possibly active. No second collector was launched.

No labels, market prices, payouts, settled outcomes, or forecast scores were
read. Keep successful local GET receipt times as the as-of cutoff. The exact
settlement/source-version gate and separate preregistration remain required
before any scoring.

## Process confirmation and interval refresh — 2026-10-31 03:22Z

Poll 260 completed at `2026-10-31T03:22:07Z` with HTTP 200, seven listed
product keys, and no new object. A privileged process check found Python PID
5548 running; its local start time (`2026-10-28 22:33:03`, America/Chicago)
matches the lock's recorded UTC start (`2026-10-29T03:33:04.791Z`). This and
the scheduled ledger advancement confirm the original collector is live. Its
lock was preserved and no second collector was started.

The full parser reparse remains bound to the 96-object ledger prefix through
sequence 258 (03:12Z); poll 260 did not change the raw-object set. The separate
receipt-timed interval materializer reverified all 96 raw hashes on the 261-
entry ledger through poll 260 and mapped 2,328 station-band rows across five
forecast-valid dates, with no ambiguous or multi-date intervals. The audit is
in `INTERVAL_ALIGNMENT_AUDIT.md`; its JSONL artifact SHA-256 is
`4e1516201ea24d0914e50e542cb2a7ba896d08c1eb7522c9204c71a06f2c9a22`.

Seven missed-as-of keys remain. Capture still has not reached 75 complete
event-local dates. No labels, prices, payouts, outcomes, or model scores were
read or produced; keep the settlement/source-version and separate
preregistration gates closed.

## Poll 266 and receipt-time refresh — 2026-10-31 03:52Z

Poll 266 completed at `2026-10-31T03:52:12.641Z`, returned HTTP 200, and
listed eight product keys. It accepted `YGUZ98_KWBN_202610310346` at local GET
receipt `2026-10-31T03:52:13.529Z` (3,123,146 bytes; SHA-256
`9947e27962816b18a56fcf33dda29b8260037ab3e9a34858c88ec5d540905ba5`). The
on-disk hash matched the `OBJECT_READY` record at sequence 267. The ledger now
has 268 entries, ending at `e5815ebb2ae5bb621e986680e95fa9f35adcdaa8c3a6b882715c4cf2e0711d39`.

The receipt-time interval materializer reverified all 97 unique raw objects
(305,921,196 bytes) and produced 2,352 station-band rows over five
forecast-valid dates. All rows have a successful local GET receipt and an
unambiguous fixed-LST date. The snapshot is
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261031T0352Z.jsonl`
(SHA-256 `a5f00ae800c7f9a0cbf33c18be3acb72c8d237a3355511da4ff432e7e662e4d1`).
Across 96 adjacent receipt-ordered transitions, 47/1,944 comparable values
changed in 13 transitions; two transitions had no comparable values. This is
source-content evidence only, not forecast skill or proof of first public
availability. Seven missed-as-of keys and the 225.58-minute gap remain. PID
5548 was confirmed live, and the lock was preserved. No labels, prices,
payouts, outcomes, or model scores were accessed or produced; the 75-date,
settlement/source-version, and experiment-preregistration gates remain open.

## Poll 271 and full parser/availability refresh — 2026-10-31 04:14Z

Poll 271 started at `2026-10-31T04:12:16.170Z`, completed at
`2026-10-31T04:12:16.765Z`, returned nine product keys, and accepted
`YGUZ98_KWBN_202610310407`. Its successful local GET receipt was
`2026-10-31T04:12:17.282Z`; the raw object is 3,126,500 bytes with SHA-256
`e296cc2159323f7a37e4167eb049c95053cc00c9408130fb657f4c6798a65755`. The
`OBJECT_READY` record is ledger sequence 272 with entry hash
`2f34cec55f9970c85d82d050bd32d5209a0365505309a831eac251edf74e945a`.

Full parser reparse **PASS** covers all 98 objects / 309,047,696 bytes on the
273-entry ledger, with seven missed-as-of keys still explicit. The ledger tail
is `2f34cec55f9970c85d82d050bd32d5209a0365505309a831eac251edf74e945a`; audit
artifact `capture_full_parser_reparse_asof_20261031T0413Z.json` has SHA-256
`03072d539ea21761e628b3ceb7da9350b985270bd288a47eef85bf2089e850fd`.

The receipt-timed alignment snapshot reverified 98 objects and maps 2,376
station-band rows unambiguously across five forecast-valid dates. Across 97
adjacent object transitions, 47/1,968 comparable values changed in 13
transitions; two transitions had no comparable values. This remains
source-content evidence only, not forecast skill or proof of first-public
availability. Snapshot `interval_alignment_asof_20261031T0414Z.jsonl` has
SHA-256 `043daba4520a84be181888a09206b1f095b1306bb9aad2417ac746c12bf4a0c4`.

The bounded receipt-only availability audit at cutoff
`2026-10-31T04:14:49Z` covers 2,280 rows on the existing 05:00–19:00 local
15-minute grids. All 456 October 29 rows and all 456 October 30 rows had a
locally received source before their decision time. All rows for October 31
through November 2 were after this capture cutoff. Overall, 912/2,280 rows
were available by cutoff; this is a cutoff artifact, not an availability rate
for five complete dates and not skill. The manifest records that no labels or
market data were read and no scores were created. Artifact
`decision_feature_availability_asof_20261031T0414Z.jsonl` has SHA-256
`aba2d553c8f392af59102984fbc4b30e1a60a4d0d5d2a4877dca3547e137459b`.

The 225.58-minute capture gap remains. The original collector lock is
preserved; do not start a second collector. The 75-complete-event-date target,
exact prospective event-rule/source and outcome binding, and separate
experiment preregistration remain open. No labels, quotes, prices, payouts,
outcomes, model scores, or market comparisons were used or produced.

## Parser-readiness timing sensitivity — 2026-10-31 04:35Z

I compared the adopted successful local GET-receipt eligibility clock with
`parser_completed_utc` and the ready-entry `timestamp_utc`. The audit uses the
98-object alignment snapshot and the availability snapshot with its existing
04:14:49Z cutoff; the current hash-chained ledger had 277 entries and tail
`e483237ec4dc0b5dc51f3c2c140af1ac85678af40e47595518508f1734ddcd38` (poll
276 at 04:32:20Z). The seven missed-as-of keys and the 225.58-minute gap remain
explicit.

All 98 objects have a parser-completion timestamp later than local GET receipt.
GET-to-parser completion latency has a 0.432-second median, 0.646-second p90,
0.697-second p95, and 2.407-second maximum. On the bounded 2,280-row grid,
912 rows had a GET-received source by the cutoff; parser completion and the
ledger marker also make 912 rows eligible. Neither basis changed an
availability classification or selected source in any row. This result is
specific to the audited object set, 04:14:49Z cutoff, and existing 15-minute
grid; it does not establish five complete dates, forecast skill, or market
value.

The ready-entry ledger timestamp is assigned immediately before append and
flush/fsync. It is therefore a recorded marker, not a measured point when a
downstream consumer could read or use the feature. The audit keeps GET receipt
as the adopted source as-of rule and does not claim historical first-public
availability. Artifact `data/derived/ndfd_edited_maxt_c1b_v1/parser_acceptance_timing_asof_20261031T0434Z.json`
has SHA-256
`31a119555642df553c945f05df41b7566a9984060cd19a42788f1531560adcad`.
The regression test covers comparison across all three timestamp fields.

The collector lock still names PID 5548, and no `SESSION_END` entry is
recorded. A read-only Win32 process check at 04:36Z confirmed PID 5548 is the
original Python collector started at 2026-10-28 22:33:03 local, matching the
lock. After this timing artifact's ledger tail, poll 277 completed at
04:37:21Z with HTTP 200, nine listed keys, and no new object; the 278-entry
ledger now ends at `c6a286a6e7205451cd6b0ddee6e62da1bdb2a09ae6987cc61f84a8c2f7904849`.
The 98-object timing result remains bound to the earlier sequence-276 tail.
This review did not change the lock or start another collector; preserve the
existing capture state. No labels, quotes, prices, payouts, outcomes, scores,
or market comparisons were used or produced.

## Parser-acceptance row lineage sidecar — 2026-10-31 04:48Z

I added a separate source-only sidecar over the frozen 04:14Z interval
alignment. It binds all 2,376 station-band rows to the 98 source objects and
adds each object's parser-completion time, pre-append ledger timestamp, and
GET-to-parser duration. The parent alignment hash is
`043daba4520a84be181888a09206b1f095b1306bb9aad2417ac746c12bf4a0c4`; its
declared ledger prefix has 273 entries and ends at
`2f34cec55f9970c85d82d050bd32d5209a0365505309a831eac251edf74e945a`.

The sidecar preserves `successful_get_response_receipt` as the availability
basis. The earlier bounded sensitivity audit found that parser completion and
the ledger marker did not change availability or selected source for any of
the 912 eligible rows at the 04:14:49Z cutoff. The sidecar does not measure
downstream feature-consumer acceptance; the ledger timestamp is assigned
before append/fsync and is not a consumer-ready time. Artifact
`data/derived/ndfd_edited_maxt_c1b_v1/parser_acceptance_alignment_asof_20261031T0447Z.jsonl`
contains 2,376 rows and has SHA-256
`f79e20c19e495d91b37931070a26186912b4a36ec8cd654caed01f247fc9a51a`.

Poll 279 completed at `2026-10-31T04:47:22.154Z` with HTTP 200, nine listed
keys, and no new object. Its sequence-279 hash is
`75c671450b580915d29c6e9c2d13772fdbff378d28c897a6cc4e507204c1c934`; the
280-entry ledger now ends there. A read-only process check at 04:49Z confirmed
that PID 5548 is still running and matches the preserved collector lock. The
seven missed-as-of keys and 225.58-minute capture gap remain. Do not start a
second collector. The 75-complete-event-date target and the exact prospective
event-rule/source, outcome-binding, and separate-preregistration gates remain
open. No labels, quotes, prices, payouts, outcomes, scores, or market
comparisons were used or produced.

## Poll 280 and 99-object audit/alignment refresh — 2026-10-31 04:56Z

Poll 280 completed at `2026-10-31T04:52:23.069Z` with HTTP 200 and ten listed
keys. It discovered `YGUZ98_KWBN_202610310446`; the collector received the
3,128,401-byte object at `04:52:23.577Z` and completed parsing at
`04:52:23.932Z`. The object SHA-256 is
`e23710501b66bb7cc1d8f0e93f2317d903f7f8336f763d337ded1c7a2da1f729`. Its WMO
issue time is `04:46Z`; encoded band endpoints are `2026-11-01T00:00Z`,
`2026-11-02T00:00Z`, and `2026-11-03T00:00Z`. The ready record is sequence
281, hash `5d6ce5309b75762e7638933fde0c5ba64dfa0d3f1ba1f608ca8a4e07cd4b6401`.

The full parser reparse **PASS** now covers 99 objects / 312,176,097 bytes on
the 282-entry ledger through that tail. The audited UTC-date counts are 43
objects for Oct 29, 46 for Oct 30, and 10 for Oct 31. Two UTC dates are
finalized; seven missed-as-of keys remain. Artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261031T0454Z.json`
has SHA-256
`173c492d4adbee8a21b4c06e1c9e9f45fb61abb7d55d528c86c7b9ad1629d756`.

The receipt-timed alignment reverified 99 raw hashes and maps 2,400 station-band
rows across the same five event dates. Its source-content summary compares
1,992 values across 98 adjacent transitions: 47 changed over 13 transitions,
and two transitions had no comparable values. The last observed value change
is still in the Oct 30 issue sequence; the new issue extends the forecast
horizon and is not evidence of skill. The alignment artifact
`interval_alignment_asof_20261031T0455Z.jsonl` has SHA-256
`d1278452d8c56fe72cc53943e3ef91dae8f8ed03767ead039c447f2406ba2196`.

The bounded receipt-only availability snapshot uses cutoff
`2026-10-31T04:55:00Z` and the existing civil-local 05:00–19:00 schedule. It
finds a locally received source for 912/2,280 rows: 456/456 for Oct 29 and
456/456 for Oct 30, but 0/456 for each of Oct 31, Nov 1, and Nov 2 because
those decisions follow the capture cutoff. This remains a bounded availability
audit, not the canonical event-driven schedule or a score. Artifact
`decision_feature_availability_asof_20261031T0455Z.jsonl` has SHA-256
`8f92177f6ab9219dde9e5414ecc547b0d00428f40f0a832900de5925df8fa09a`.

A new parser-lineage sidecar binds all 2,400 alignment rows to the 99 objects
and the 282-entry ledger prefix while retaining the successful-GET eligibility
rule. Parser completion and the pre-append ledger marker are recorded, but
downstream feature-consumer acceptance remains unmeasured. Sidecar
`parser_acceptance_alignment_asof_20261031T0456Z.jsonl` has SHA-256
`8e3e0d9b83a94621bf40fb770c81d537ece18c30a5ea4ac712ff2d7b7f96d29c`.
The earlier 912-row clock-sensitivity result is still limited to its original
98-object alignment and cutoff.

The metadata-only request for the eight Nov 1 event tickers at 04:53Z failed
local DNS resolution (`getaddrinfo failed`) for all eight; there was no HTTP
status or exchange response. It requested no prices, payouts, or outcomes.
Manifest `data/derived/ndfd_edited_maxt_c1b_v1/prospective_event_source_metadata_asof_20261031T045324Z.json`
has SHA-256
`6158b1c85912821b1cd266dc2255c33327999ac9ed9ea8526b3f2a91ee76166b`.

At 04:56Z a read-only Win32 check confirmed PID 5548 is still the original
collector matching the preserved lock. Keep it running; do not start a second
collector. The 75-complete-event-date target, exact event-rule/source and
outcome binding, and separate preregistration remain open. No labels, market
quotes, payouts, outcomes, or scores were used or produced.

Poll 282 completed at `2026-10-31T04:57:24.805Z` with HTTP 200, ten listed
keys, and no new object. Hash-only audit **PASS** verified the same 99 objects
/ 312,176,097 bytes on the current 283-entry ledger, whose sequence-282 tail
is `df9c82186640d5d495f1364b2ef3cb51ee8eb4b66e6b991e20ca92d5c56b51a0`.
Artifact `data/derived/ndfd_edited_maxt_c1b_v1/capture_hash_audit_asof_20261031T0458Z.json`
has SHA-256
`e3be625ab05490180051d3593b6687c0b7e2e96d24381bd251c84f9dc41cc098`.
Because poll 282 added no object, the full parser reparse remains valid for
the unchanged 99-object set. The original PID 5548 was confirmed alive at
04:58Z; the existing collector and lock remain untouched.

## Latest adjacent-issue content comparison

I compared the two latest locally received issues, `YGUZ98_KWBN_202610310407`
(receipt `04:12:17.282Z`) and `YGUZ98_KWBN_202610310446` (receipt
`04:52:23.577Z`), using exact station, band, interval-start, and interval-end
identities from `interval_alignment_asof_20261031T0455Z.jsonl`. All 24
station-band intervals matched, and **0/24 values changed**. The newer object
extends the source horizon but does not revise values for these exact matching
intervals. This is a one-transition source-content finding only; it does not
measure forecast skill, settlement accuracy, or Kalshi value.

## 05:02Z poll follow-up

Poll 283 completed at `2026-10-31T05:02:25.371Z` with HTTP 200, ten listed
keys, and no new object. A fresh hash-only audit **PASS** verified all 99 raw
objects / 312,176,097 bytes on the 284-entry ledger; its sequence-283 tail is
`8632e98446a3f6717fba995465c65d116c5fb0f83e83eba12ffd22a9f202287a`. Seven
missed-as-of keys remain, and the two-date finalization count is unchanged.
Artifact `data/derived/ndfd_edited_maxt_c1b_v1/capture_hash_audit_asof_20261031T0505Z.json`
has SHA-256
`21a6b84c13c0a19b9a43a2cad67eb69cb562616ab261f51d6047aa077104e651`.

A read-only elevated process check at 05:05Z matched PID 5548 to the original
`ndfd_edited_maxt_c1b_v1.py run` process and the existing lock. The collector
and lock were left untouched. No labels, prices, payouts, outcomes, or scores
were accessed or produced.

## Downstream consumer-readiness handoff

Task #21's event-envelope review clarified that eligibility needs a separate
time for when a downstream feature consumer validates and durably appends its
row. The successful GET receipt is source receipt; parser completion is
upstream validation; the pre-append ledger timestamp is not consumer
acceptance. None can substitute for the consumer-ready clock.

I added `build_ndfd_consumer_readiness_sidecar_v1.py` and generated
`consumer_readiness_sidecar_asof_20261031T0511Z.jsonl`. It binds all 2,400
aligned rows / 99 objects to the parser lineage artifact (SHA-256
`8e3e0d9b83a94621bf40fb770c81d537ece18c30a5ea4ac712ff2d7b7f96d29c`) and its
282-entry source-ledger prefix. Every row explicitly records
`downstream_consumer_feature_ready_utc: null` and status
`unmeasured_by_source_capture`; the manifest reports 0/2,400 consumer-ready
rows. Its event rule requires consumer-ready time at or before each decision;
a missing timestamp fails closed. The existing successful-GET source rule and
bounded 05:00–19:00 availability audit are unchanged. Artifact SHA-256 is
`ea0c7e24c0343fa0f837e5bebde51e8b8fdee6e0d4d5151cd03e9478d1e3cd38`.

The focused readiness-sidecar tests passed (3 tests). This is timing lineage
and an explicit integration dependency, not forecast skill or Kalshi value; no
labels, prices, payouts, outcomes, or scores were used.

## 05:12Z poll follow-up

Poll 284 at `2026-10-31T05:07:26.097Z` and poll 285 at
`2026-10-31T05:12:26.726Z` each returned HTTP 200 with ten listed keys and no
new objects. The 05:12Z hash-only audit **PASS** verified all 99 raw objects /
312,176,097 bytes on the 286-entry ledger, ending at sequence 285 with tail
`0dd05f1d17be37f01a205ebd5b7a7819bf7a0cd159f9a61da3e771f049b7389e`. Seven
missed-as-of keys remain. Artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_hash_audit_asof_20261031T0512Z.json`
has SHA-256
`b98a9c8435650cff908450e36e57a4e867bc4595e558dfc6d339770bee07c80a`.

At 05:12:23Z the existing PID 5548 still matched the original collector
creation time and lock. No restart or lock change was made. No source object
changed; the 04:54Z full parser audit and existing alignment remain valid for
the unchanged 99-object set.

## Poll 287, 100-object parser audit, and candidate-consumer smoke — 2026-10-31 05:26Z

The full parser reparse artifact `capture_full_parser_reparse_asof_20261031T0521Z.json` passed for 100 unique verified objects / 315,303,183 bytes on the 288-entry source-ledger prefix through sequence 287, tail `d48e39c0f0e5de3250fd0fecf6206c4e6ffc1c89cea559b673469366c41d6a6a`. Its SHA-256 is `f4beb15a2a0bf1fd9ce7b73c3f2bb206fef2aa48170eef848724efa8fa6b1b2d`. Poll 288 completed at `05:22:29.335Z`, returned HTTP 200 with 11 product keys, and added no object. Seven missed-as-of keys remain, and two UTC dates are finalized.

The 05:06Z issue `YGUZ98_KWBN_202610310506` was locally received at `05:17:27.972Z` (3,127,086 bytes; SHA-256 `91cd8bde0ac3942c30a4373099d5d47a6eb32ccf2c263d10ccf6c59d396dfc6e`) and its source parser completed at `05:17:28.409Z`. The receipt-timed alignment `interval_alignment_asof_20261031T0524Z.jsonl` reverified all 100 raw hashes and mapped 2,424 station-band rows to five fixed-LST event dates on the 289-entry ledger through sequence 288, tail `b5b9ccd4591231b1565e03f7fb17bda11df42f4765491af9acb66f46613bec56`. There are no ambiguous, cross-date, midnight-ending, or no-receipt rows. Artifact SHA-256 is `5c01549aae378b56b55adee07b2eb6c3321e07d6eb290226aef6d239d3119283`.

Across 99 adjacent issue transitions, 49 of 2,016 comparable station-band values changed in 14 transitions; two transitions had no comparable intervals. The latest 04:46Z-to-05:06Z pair changed 2 of 24 exactly matching intervals, both at KBOS, with maximum absolute change 0.9°F. This measures source revisions only; it is not forecast skill or settlement evidence. The bounded successful-GET availability snapshot at `05:24:12Z` reports 912/2,280 rows on the existing 05:00–19:00 civil-local audit grid (SHA-256 `c8b99eea1207f32223643e68c9d5c8f3e9121d622b678a54b2236bd827b9dad7`). This legacy grid remains an availability slice, not the canonical event-driven schedule.

The parser-lineage sidecar `parser_acceptance_alignment_asof_20261031T0524Z.jsonl` binds all 2,424 rows to GET receipt, parser completion, and pre-append ledger clocks (SHA-256 `24b5c1f40b2cce963ab6920c9eb319231a471919bb0adb0a6be2bf031145d9ff`). The separate frozen C1+B consumer-readiness sidecar binds the same source alignment and explicitly records downstream consumer readiness as unmeasured for 2,424/2,424 rows; its SHA-256 is `78d1a3783554e28ecb97fa1acf8e8fdd385c0c325e4168f696c3973250502f76`. Missing C1+B consumer-ready time continues to fail event eligibility closed.

I implemented `scripts/research/ndfd_candidate_feature_consumer_v1.py`, a no-network incremental reader for the already-running source ledger. It verifies the hash-chain delta from a durable cursor, excludes all pre-bootstrap objects instead of backdating their readiness, validates each source object into an immutable ndfd_candidate_interval_max_v1 station-by-band batch with one row per configured station and encoded GRIB band (24 rows for the three-band smoke issue), and records `feature_ready_utc` only after the file is flushed, atomically renamed, and re-hashed. The batch ID includes adapter version, feature schema, adapter-config hash, source key, and source-object hash. A crash after batch finalization but before acceptance-ledger append is retryable: identical bytes are accepted idempotently; conflicting bytes fail closed. The focused test suite passed 12 tests, including bootstrap exclusion, cursor resume, chain tamper detection, config-bound identity, and output idempotence.

A real-object isolated smoke used the 05:06Z issue above. It materialized 24 candidate rows and recorded `feature_ready_utc=2026-10-31T05:26:25.915Z`, after GET receipt and parser completion. The feature batch ID is `0c094ef4034b811a1ff537f6f9ab8b102d7e6ab2d4e5a12338d4c0564581d2d0`; its 39,526-byte JSONL has SHA-256 `bd1d11efe747004e54765ea0e7e661bc691e1b8987a8878cca40495746a96ce8`. The hash-bound smoke manifest is `candidate_feature_consumer_smoke_20261031T0526Z.json` (SHA-256 `959fc9422aa799222eed2766117a4584e2842901d1b562509b330a5f2f0d4ab5`). This timestamp is readiness for the separate NDFD candidate feature adapter only; it does not show the frozen C1+B consumer or probability producer accepted the feature. Commit 76dfdd46e2347110ed88cf6c22b991604dac2e8b was pushed before launch. At 2026-10-31T05:30:47.799Z, the default consumer bootstrapped at source-ledger sequence 289 / tail 57356df51d08d085205363e67b64f87298e6f93b252b56a82c62c129ee99ae81 and excluded all 100 prestart objects. A second once run verified the saved cursor without reprocessing. Hidden daemon PID 8652 started at 2026-10-31T05:31:09.646Z. At startup, its durable consumer ledger contains only the bootstrap entry because no post-bootstrap source object had arrived. Its bootstrap manifest is candidate_feature_consumer_bootstrap_asof_20261031T0531Z.json.

The first live post-bootstrap source poll was sequence 290 at 05:32:30.810Z (HTTP 200, no new object). PID 8652 advanced and durably recorded its cursor at 05:32:34.693Z, binding source-ledger offset 928,949 and tail bba0eaef12c866df40f067666e7b822e52341a95c3d25b1196746239221a0a8e. The consumer still has zero post-bootstrap feature batches and no stderr output; this is a successful empty-poll/resume checkpoint, not evidence of feature ingestion. Snapshot candidate_feature_consumer_cursor_asof_20261031T0533Z.json binds this state.

PID 5548 was confirmed at `05:27Z` as the original Python NDFD collector with creation time matching its lock. The lock was preserved and no second source collector was started. The 75-date target, seven missed-as-of keys, 225.58-minute capture gap, exact prospective event-rule/source/outcome binding, and separate feature-test preregistration remain open. No labels, Kalshi prices, payouts, settled outcomes, or forecast/trading scores were read or produced.
