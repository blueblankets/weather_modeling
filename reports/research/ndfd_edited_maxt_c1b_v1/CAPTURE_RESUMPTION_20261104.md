# NDFD source capture resumption — 2026-11-04

**Scope:** prospective, source-only collection for the existing NDFD edited
MaxT C1+B investigation. This checkpoint does not evaluate forecasts against
settlement labels or Kalshi prices.

## Result

The original 75-event-date capture session resumed in place on November 4. Its
session identity and planned end remain unchanged: it started at
`2026-10-29T03:32:02.112Z`, covers eight stations and 75 event-local dates
through January 11, 2027, and has planned end `2027-01-12T08:00:00Z`.

The last pre-outage poll completed at `2026-10-31T05:52:33.727Z`. The first
post-outage listing response completed at `2026-11-04T00:58:45.122Z`, a gap of
91 hours, 6 minutes, and 11.4 seconds. The collector does not backfill previous
UTC dates. It recorded those misses instead of assigning the later receipt
times to the missed issues.

After the old collector and consumer PIDs were confirmed absent, the same
capture and consumer commands resumed through the project's lock handling.
The replacement collector PID 40968 and consumer PID 11224 were confirmed live
at `01:19Z`, with process start times matching their lock records. Poll 309 at
`01:28:58.195Z` and the consumer cursor update at `01:28:59.792Z` show both
continued advancing. No lock was cleared while either process was live.

## Missed keys and captured objects

The ledger finalized six UTC dates. Missed-as-of counts are 5 for October 29,
2 for October 30, 36 for October 31, and 48 each for November 1, 2, and 3: 187
in total. The November 1–3 objects were not backfilled. These remain explicit
capture gaps.

Three new November 4 issues were locally received and parsed:

| Issue | Local GET receipt (UTC) | Parser completion (UTC) | Bytes | Raw SHA-256 |
|---|---|---|---:|---|
| `YGUZ98_KWBN_202611040016` | 00:58:45.583 | 00:58:49.416 | 3,130,884 | `b29b63f7e96abb46947af5d7d640b0d73e937f8c2504acc6c5129e765cb98b73` |
| `YGUZ98_KWBN_202611040046` | 00:58:49.821 | 00:58:50.104 | 3,130,884 | `9da216306ca391b3062d9b9e9d9c944c41b70e608362dfe8d314755e15c3b89f` |
| `YGUZ98_KWBN_202611040116` | 01:23:56.316 | 01:23:57.031 | 3,131,326 | `d2e7f345200decb0a3eca5d823e2cc9c44a223792c3dc2db0b657ba5eddbc014` |

The source audit through poll 309 passes in hash-only mode: 310 ledger entries,
104 verified objects, 327,816,774 bytes, and tail
`ac8705ba101cebdd3f0d2a107e8070c4b5ef9e57aadcc764ef57c2634ea43044`. The
current capture manifest reports six finalized dates and 187 missed-as-of
keys. A prior full parser reparse passed for the 101-object prefix through
sequence 295; the two objects at sequences 298 and 299 were separately
reparsed and matched. The new sequence-308 object also passes an exact-object
reparse, bound by
`ndfd_object_reparse_20261104T0124Z.json` (SHA-256
`08e542d81aad018f60869daa9e64a5e99faeabaa661d8e886d899c8e3ad995f7`).

The receipt-timed alignment verifies all 104 raw object hashes and contains
2,520 station-band rows across eight stations. Forty-nine of 2,088 comparable
values changed over 14 of 103 adjacent issue transitions; this is source
revision evidence only. The November 4 issue pairs 00:16→00:46 and 00:46→01:16
each have 24 matching station/band/interval identities and zero value changes.
No aligned row is ambiguous, spans multiple fixed-LST dates, ends at an LST
midnight boundary, or lacks a local GET receipt.

## Consumer readiness

The separate `ndfd_candidate_interval_max_v1` consumer has accepted four live
post-bootstrap batches (96 feature rows total). The three resumed-session
batches are:

| Source issue | Candidate `feature_ready_utc` | Batch SHA-256 |
|---|---|---|
| `YGUZ98_KWBN_202611040016` | `2026-11-04T00:59:29.135Z` | `5857e039b0d99f238980fb5310a88289326390901bd75d5eaa09b8eccf849320` |
| `YGUZ98_KWBN_202611040046` | `2026-11-04T00:59:29.159Z` | `0bae682057f674692a1b376e2adef072db3e1dcda7b5f361329547c86f6b6859` |
| `YGUZ98_KWBN_202611040116` | `2026-11-04T01:23:59.694Z` | `32ba6939305b11980f189c09c486cfca4a8256dd34565ce3287f1d9618c81051` |

These timestamps apply only to the candidate adapter. The frozen C1+B
consumer-readiness sidecar still records zero ready rows and 2,520 unmeasured
rows. The live checkpoint
`candidate_feature_consumer_live_checkpoint_asof_20261104T0130Z.json` binds the
four batches to source poll 309 and the consumer cursor at sequence 309; its
SHA-256 is `9ca416e543041589be55f32aa4c8e4360ff7a47b7cba62003258cfd6a954b08a`.

## Decision and remaining gates

The collection remains source-only. No labels, Kalshi prices, payouts,
outcomes, or forecast/trading scores were read or produced. The exact
event-level settlement source, measurement operator, outcome version, and
revision path remain unbound. Current general Kalshi material is not a
substitute for that event binding: the [Weather Markets help article](https://help.kalshi.com/en/articles/13823837-weather-markets)
describes the final NWS Daily Climate Report for daily highs, while the
[August 2026 TWC partnership announcement](https://news.kalshi.com/p/kalshi-weather-company-partnership)
describes TWC verification feeds without specifying the affected event rules
or effective dates. Keep the score gate closed until the exact event rule and
its named source's final, versioned record are bound, then preregister the
feature comparison before opening outcomes.

The next task action is to preserve the running capture and continue the
75-date collection while keeping every gap and receipt time explicit. Any later
NDFD or NDFD-by-neighbor-METAR model test is a separate, preregistered
experiment; the existing METAR arms remain frozen. Researcher 2 and Researcher
3 independently recommended the interaction as a distinct hypothesis only
after same-decision receipt overlap is demonstrated. That overlap and the
settlement gate are not established here.

## Latest consumer cursor and task #21 handoff — 2026-11-04 01:42Z

The latest hash-bound live checkpoint is
`candidate_feature_consumer_live_checkpoint_asof_20261104T0142Z.json` (SHA-256
`afa204ace5c15f036077499381abfebd3934b4cd334f149b7c53472411857cba`). It
records 312 source-ledger entries through poll sequence 311 (tail
`700ff5d774afb7f01ac5d3f4af94cf7e7855a1c861e572e664893bb57fc4cae4`) and 19
consumer-ledger entries through sequence 18 (tail
`8d5f1691de10ebd46e2979c969a0f2330f026ff70b5a6cbee886e88613546504`). The
consumer cursor matches source sequence 311. Polls 310 and 311 added no source
objects, so the 104-object set remains the one hash-audited through sequence
309. Four accepted candidate batches still total 96 rows. The last accepted
source issue is `YGUZ98_KWBN_202611040116`, with candidate
`feature_ready_utc=2026-11-04T01:23:59.694Z`.

This does not unblock task #21. Its accepted-event producer consumes the
frozen C1+B 29-feature model space and requires a stable event key plus
accepted-input readiness. The NDFD adapter emits a distinct
`ndfd_candidate_interval_max_v1` schema with 24 station/band rows per source
object; it has not produced the frozen 29-feature event row or a shared
accepted-event key. Frozen C1+B readiness remains 0/2,520. Task #21 is blocked
under Researcher 2 pending a clean handoff of its upstream raw-source builder
and an agreed accepted-event interface. Do not touch the owner's dirty
`freeze-b-prospective-shadow` worktree. Task #21 is P0; this NDFD feasibility
task remains P1. No scoring or promotion follows from these receipt or
consumer timestamps.

## Bound artifacts

- `capture_audit_asof_20261104T012930Z.json` — SHA-256
  `931a14f2eaae3a268a86d6720f8cb8231628f97957ecec3ea536788352c0a932`.
- `interval_alignment_asof_20261104T0129Z.jsonl` — SHA-256
  `a5713f0c70e763fc0b65de1d514d7d51fa31d2a2d2d366448d82884a4e5303d7`.
- `parser_acceptance_alignment_asof_20261104T0129Z.jsonl` — SHA-256
  `61fa365315eedf9fdd8941de35c3104a921092f6f3635f834f4fe135d59ff5cf`.
- `consumer_readiness_sidecar_asof_20261104T0129Z.jsonl` — SHA-256
  `faea0d9aba318e00574f2bb8864cd30da586e1a64cf8040c290e844479b69966`.
- `grib_cycle_clock_audit_asof_20261104T012930Z.json` — SHA-256
  `56cf1bae20536e233af9119c3f8de35385ef688d68ca01a45de4a7ebbf95743a`.
- `receipt_interval_timing_asof_20261104T012930Z.json` — SHA-256
  `de7716709566e0948efea538bc19b01ceb869fde39fcb15ee55ba4ea5346f5cd`.

The artifacts in the preceding list are bound to the source ledger prefix
ending at sequence 309. This checkpoint changes no project-wide decision and
does not relax a scoring gate.

## Current capture and candidate-consumer checkpoint — 2026-11-04 01:59Z

The original collector (PID 40968) and candidate consumer (PID 11224) were
confirmed by process ID and creation time at 01:55:57Z. Both start times match
their existing locks. An attempted duplicate launch was refused by the lock
guard; no lock or ledger was changed by that attempt. The original processes
continued normally.

Poll 314 received `YGUZ98_KWBN_202611040146` at `2026-11-04T01:54:04.098Z`
(3,131,326 bytes; SHA-256
`e7fb4b909b988167bd8235c082bf95bbaf058145983e06c79ed17a8479922226`). The
parser completed at `01:54:04.929Z`; the separate 24-row candidate adapter
durably accepted its batch at `01:54:05.421Z` (batch SHA-256
`df13cdab43e67e1b6ca0b8e89a62787f4b94eb4446007dc7a31f49978d008d53`). This
ready time belongs only to `ndfd_candidate_interval_max_v1`.

The hash-only integrity audit passes through sequence 316: 317 ledger entries,
105 verified objects, 330,948,100 bytes, and 187 missed-as-of keys. The new
01:46Z object was independently reparsed. The receipt-time alignment verifies
all 105 object hashes and contains 2,544 station-band rows. Across 104 adjacent
issue transitions, 49 of 2,112 comparable values changed in 14 transitions.
The 01:16Z-to-01:46Z transition has 24 identical station/band/interval
identities and 0 value changes. This is source-content evidence only.

At the checkpoint, the source ledger had 317 entries through poll sequence
316 (tail `f44be43628bf71982193bb99e9ba227dd6a28278b467726216a16fea34ec335f`)
and the candidate-consumer cursor matched sequence 316. Five separate
post-bootstrap candidate batches total 120 rows. The refreshed downstream
readiness sidecar records 0/2,544 C1+B consumer-ready rows; the candidate
adapter has still not produced the frozen 29-feature event row or a shared
accepted-event key. No labels, prices, outcomes, or model/trading scores were
read or produced. The settlement-source/version and preregistration gates
remain closed; #21's clean upstream handoff and accepted-event interface
remain the P0 dependency, while this source-feasibility work remains P1.

Follow-up verification at `2026-11-04T02:07:32Z` found both original
processes still present. Poll 317 completed at `02:04:06.733Z` with HTTP 200
and no new object; the consumer durably advanced through source sequence 317 at
`02:04:10.629Z` (source tail
`99c53120bf241bb2ec582b81a606cc30c02bb3f4661918d29ed71e811ca0b64a`). The
hash-audited set therefore remains unchanged at 105 objects.

## New bound artifacts — 2026-11-04 01:59Z

- `capture_hash_audit_asof_20261104T0159Z.json` — SHA-256
  `0e15d4992573022f908eda1b2aff328056d99c4d3753b9620221131575a33cb1`.
- `interval_alignment_asof_20261104T0159Z.jsonl` — SHA-256
  `e2c21a419cda7e205e285cc75917f544cf4dfbdc4fd561358aeb5ddc59ae03d9`.
- `parser_acceptance_alignment_asof_20261104T0159Z.jsonl` — SHA-256
  `a4cf52254e749a4175731c8aecbc7e5e82f4b42db30298723c8c2bed44f21762`.
- `consumer_readiness_sidecar_asof_20261104T0159Z.jsonl` — SHA-256
  `c5131932e7ea0b5cff6b0f5655ab65ad9a1d1a582b8fcc297fc5485b9f3f0704`.
- `candidate_feature_consumer_live_checkpoint_asof_20261104T0159Z.json` —
  SHA-256 `bec8e554ba8000b251574d93f77f2a51a9c52f224756ab6df0c61a5f336bbfbb`.

The refreshed artifacts are source-lineage and consumer-readiness evidence.
They do not change the model, evaluation population, source gate, or scoring
protocol.

## Follow-up capture checkpoint — 2026-11-04 02:51Z

The original collector (PID 40968) and candidate adapter (PID 11224) were
reverified present at `02:49:37Z`; both retain their original start times and
locks. No process was relaunched. The source collector completed poll 327 at
`02:49:12.856Z` with HTTP 200 and no new object. The adapter durably advanced
its cursor through source sequence 327 at `02:49:16.183Z`.

A fresh hash-only audit passes through poll 327: 328 ledger entries, 106
verified objects / 334,079,969 bytes, 187 missed-as-of keys, and ledger tail
`702f43c079026a740fb1e99c56736c27e2bff4690099f4d1c94428dba7fae703`. The
hash-bound audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_hash_audit_asof_20261104T0251Z.json`
(SHA-256
`eaafe2b139fef9cca78dcb7a6a05cca3eab7cbc15f3e5d9551aff046182ad002`).

The newly accepted source object is `YGUZ98_KWBN_202611040215`, source ledger
sequence 321, SHA-256
`cde6a347d2894d0dc2e52520a7a685b4131e025c3e58dde65c681d162f68b93c`. Its
successful GET receipt was `02:19:08.792Z`, parser completion `02:19:09.074Z`,
and candidate-adapter feature-ready time `02:19:10.824Z`. The 24-row adapter
batch SHA-256 is
`f68149f0a3a2772498583acf05c684001f1b4c7832289608c1f452c18deca6b5`.

Compared with the preceding `01:46Z` issue, the `02:15Z` candidate rows match
24/24 station, band, and exact interval identities; zero matched MaxT values
changed. All 24 intervals cover 12 hours (0.5 of the fixed-LST settlement day).
The comparison sidecar is
`data/derived/ndfd_edited_maxt_c1b_v1/interval_value_delta_20261104T0146Z_to_0215Z.json`
(SHA-256
`3363e9264ab79e5b0ac89bb3dd7ff01fc1c57a018c07c800e38d1cc818817aaf`).
Across the live adapter ledger there are six accepted batches / 144 candidate
rows. The latest full C1+B readiness sidecar remains 0/2,544 as of 01:59Z: these
rows use `ndfd_candidate_interval_max_v1`, not the frozen 29-feature event
schema or shared accepted-event key.

This is a source-capture and adapter-alignment update only. It includes no
weather or contract score, market quote, settlement outcome, or edge claim.
Task #21's clean upstream-builder handoff remains the decisive dependency for
turning these receipts into comparable C1+B events.

## Follow-up capture checkpoint — 2026-11-04 02:56Z

At `02:55:35Z`, the original collector (PID 40968) and candidate adapter (PID
11224) were still present with their original start times. The source ledger
now includes sequence 329 for issue `YGUZ98_KWBN_202611040246`, acquired during
the `02:54:12.880Z` listing. The successful GET receipt was `02:54:13.890Z`,
parser completion `02:54:14.233Z`, and candidate-adapter feature-ready time
`02:54:16.270Z`; the consumer cursor reached source sequence 329 at
`02:54:16.273Z`.

The source-only hash audit passes through sequence 329: 330 ledger entries, 107
verified objects / 337,212,728 bytes, 187 missed-as-of keys, and source tail
`63eb43a771ae16f05a6dfbf02e0781bc720e70db7dd2ff0c1a29a95001f1e9f0`. The audit
artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_hash_audit_asof_20261104T0256Z.json`
(SHA-256
`cfbbdc70a6863d71243cd29ca4fb724fb45b08cdfe55e1445316afa2248d86d5`).

The new object SHA-256 is
`19541ca7e5b12ebfbd68e0dbd5622683a52a630885e5cec6e672ccc8369081f3`; its
24-row adapter batch SHA-256 is
`a4ea127b81e2efac80efcd66d0768debcc0d5837005a740311cc3e9c78526976`. Compared
with issue `02:15Z`, 24/24 exact station/band/interval identities match and
zero MaxT values changed. All 24 matched intervals cover 12 hours (0.5 of the
fixed-LST settlement day). The hash-bound comparison is
`data/derived/ndfd_edited_maxt_c1b_v1/interval_value_delta_20261104T0215Z_to_0246Z.json`
(SHA-256
`be961a29b215581b64bd220667ae4a62a68dda4764d4b0160dfc9c558b80cc38`).

The candidate adapter now has seven accepted batches / 168 rows total. The
latest complete C1+B readiness sidecar is still 0/2,544 as of 01:59Z; the
candidate schema remains `ndfd_candidate_interval_max_v1`, not the frozen
29-feature event schema. This update remains source-only, with no weather or
contract score, quote, settlement outcome, or edge claim.

## Follow-up capture checkpoint — 2026-11-04 03:19Z

The original collector (PID 40968) and separate candidate adapter (PID 11224)
remained present when rechecked at approximately `03:24Z`. Issue
`YGUZ98_KWBN_202611040306` was listed in the request completed at
`03:09:16.280Z`; the successful local GET receipt was `03:09:16.732Z`, parser
completion was `03:09:17.029Z`, and durable candidate-adapter readiness was
`03:09:21.470Z`. The issue's object-ready sequence is 333. The adapter cursor
then reached poll sequences 334 and 335 at `03:14:21.528Z` and
`03:19:21.579Z`; poll sequence 336 completed at `03:24:18.608Z` with no new
object, and the consumer cursor advanced through it at `03:24:21.648Z`.

The hash-only capture audit passes on 336 ledger entries through source tail
`5fc9e06105344f94b6fe127054e6ca45387a709b0970d5b0523b6136de273f44`: 108
verified objects / 340,345,484 bytes, with 187 missed-as-of keys. The audit is
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261104T031915Z.json`
(SHA-256
`7fc64eb6246171f5a70c93093340b4815e6a289bfab29afbe711f1ffd377e7cd`).

The new raw object is 3,132,756 bytes, SHA-256
`a4cbf97025a2d9809a90e1dcb278219fc230cfec86637893c3a51f36807e4a3b`. Its
24-row candidate batch is SHA-256
`0aad9b5351cb1768a85d436bee621656db651f5234e9bb5bb8a4d6c3c7e707be`; the
candidate adapter now has eight accepted batches / 192 rows. The 02:46Z and
03:06Z batches match on all 24 exact station/band/interval identities, with
zero MaxT value changes; all matched intervals remain 12 hours (0.5 of the
fixed-LST day). The comparison artifact is
`data/derived/ndfd_edited_maxt_c1b_v1/interval_value_delta_20261104T0246Z_to_0306Z.json`
(SHA-256
`c55878c16609296446a45a177670a3648d386e5fba917775b1a80c07a46c5c93`). The
preceding 02:15Z-to-02:46Z comparison also changed zero values, so these three
Nov 4 issue snapshots are identical across the two adjacent transitions.

The refreshed alignment
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261104T0318Z.jsonl`
(SHA-256
`1d6ac76bbc9d5866be12cf40fba249a906c672d5649a60dc4811e59717151ea4`)
verifies all 108 raw hashes and contains 2,616 normalized station-band rows.
Across 107 adjacent source-object transitions, 49/2,184 comparable values
changed in 14 transitions; the latest transition with a change was the Oct 31
05:06Z issue. The Nov 4 subset contains 56 rows across seven issues; every
local GET receipt preceded its 12-hour interval, with no receipt during or
after the interval.

Cycle timing remains a separate clock. In the full 108-object audit, 39 local
GET receipts preceded the encoded GRIB reference time, by 1.16 to 20.72
minutes. For Nov 4, six of seven issues were locally received before the
reference time. The latest issue has WMO issue time `03:06Z`, GRIB reference
time `03:30Z`, local GET receipt `03:09:16.732Z`, and candidate-ready time
`03:09:21.470Z`; thus its nominal cycle label follows its local receipt by
20.721 minutes. Preserve WMO issue, GRIB reference, GET receipt, parser, and
adapter-ready clocks separately. The existing interpretation treats GRIB
reference as a production-cycle label rather than proof of first-public
availability; for a downstream event, still require the schema's forecast
cycle time to be no later than the decision. The clock audit is
`data/derived/ndfd_edited_maxt_c1b_v1/grib_cycle_clock_audit_asof_20261104T031915Z.json`
(SHA-256
`b8d5a3251242928627e1d64a35bb1c5cec9f243e9c4efe9257fafd7186c4d0c5`), and
the Nov 4 receipt-window audit is
`data/derived/ndfd_edited_maxt_c1b_v1/receipt_interval_timing_asof_20261104T031915Z.json`
(SHA-256
`b3799312ec006cf754c7b5bdbb84c409e54aee0ed16b5cadff0f37726c0dc925`).

This remains source-only. The latest complete frozen C1+B readiness sidecar is
still 0/2,544 as of 01:59Z; no frozen 29-feature event row or shared accepted
event key exists. No weather or contract score, quote, settlement outcome, or
edge claim was produced.
