# NDFD cycle-reference and decision-eligibility addendum

As of: **2026-11-04 04:23Z**
Scope: `YGUZ98_KWBN` NDFD MaxT source eligibility only. This is a timing and
lineage clarification, not a model score or market-edge result.

## Audited source state

The hash-only audit and exact full-parser reparse both pass on the collector
ledger through sequence 343, tail
`9449ebc6488e6fb11ae05bc76d4224370ddc19b236cb7a7d4de72fca274f546b`: 109
verified objects / 343,482,212 bytes, with 187 missed-as-of keys. The hash-only
artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261104T0352Z.json`
has SHA-256
`F4E9C70E193FD3C6661B5D1E9F7CFBB6AD0684ED64FB86529C9CAF554DB91296`. The
full-parser artifact
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261104T0352Z.json`
has SHA-256
`18AEF87734DA49F8FCCCB283D61D2CE01E98240A6B894BD992B2C72236C1AFCD`.

Issue `YGUZ98_KWBN_202611040346` (3,136,728 bytes; raw SHA-256
`1ab470a673b9b57ff6567c13d827b8618a8ee9acb89b0c6aff658df3b562338c`) was
locally GET-received at `03:49:22.674Z`, parser-complete at `03:49:23.118Z`,
and accepted by the separate `ndfd_candidate_interval_max_v1` adapter at
`03:49:27.061Z` as 24 rows. The candidate batch SHA-256 is
`baf02e7befc9824938348fa2de34ab758f39839f5c5fd57552492c310ffce947`. It is
not a frozen C1+B 29-feature event. The fixed-LST alignment has 2,640 rows,
verifies 109 source hashes, and has SHA-256
`1CFC40BECC15F879D86129E8110825D15E45A699C5E204274E90E86B2DE7DC82`.
Across 108 adjacent transitions, 49/2,208 comparable station-band values
changed in 14 transitions. The 03:06Z-to-03:46Z transition matched 24/24
station/band/interval identities and changed zero MaxT values.

## Reference-time meaning

The official [NDFD GRIB2 encoding guide](https://graphical.weather.gov/docs/grib_design.html)
states that the Section 1 reference time represents the day/hour of the
current NDFD production cycle. The official [NWS MaxT GRIB2 change notice](https://www.weather.gov/media/notification/pdfs/scn18-84ndfd_grib2.pdf)
states that, for MaxT, the Section 4 forecast time plus Section 1 reference
time defines the start of the valid period. These documents identify the
production-cycle and valid-interval semantics; they do not establish the
bucket object's first public-read time.

The 03:06Z issue has GRIB reference `03:30Z`, 20.721 minutes after its local
GET receipt at `03:09:16.732Z` and after candidate-adapter readiness at
`03:09:21.470Z`. The 03:46Z issue has GRIB reference `04:00Z`, 10.622 minutes
after its local GET and 10.549 minutes after candidate-adapter readiness. In
both cases, local availability and adapter readiness precede the labeled
production cycle.

## Decision-eligibility rule

For a downstream decision consuming an NDFD feature, require all applicable
conditions:

1. The successful local GET receipt is no later than the decision. It records
   local observation of availability, not first public availability.
2. A known GRIB reference/production-cycle time is no later than the decision.
3. The applicable validated, durable consumer-ready time is no later than the
   decision. The candidate adapter's `feature_ready_utc` applies only to its
   separate candidate schema; it does not prove shared C1+B producer readiness.
4. The GRIB valid interval is mapped to the target under the frozen interval
   and fixed-LST rules; its bounds remain separate from issue, cycle, and
   receipt clocks.

Under this gate, the 03:06Z NDFD object is ineligible before `03:30Z` and the
03:46Z object is ineligible before `04:00Z`, even though their local GET and
candidate-adapter-ready timestamps are earlier. Preserve all clocks; do not
backdate receipt or infer first-public availability from GRIB reference time,
S3 `LastModified`, or the object key.

This NDFD-specific clarification replaces older receipt-only phrasing when
determining decision eligibility. It does not modify the capture protocol,
establish a shared C1+B event, or authorize scoring. Frozen C1+B readiness is
still 0/2,544; no labels, quotes, payouts, market scores, or edge claims were
used.

## Follow-up capture checkpoint — 2026-11-04 04:10Z

The source ledger advanced to 348 entries through tail
`c4d64855a0fdf8d7e019cab5ffc1bb0b04d0b2c7eb421e74b86dadf700f748bc`. Both
hash-only and full-parser audits pass for 110 verified objects / 346,619,258
bytes, six finalized UTC dates, and 187 missed-as-of keys. The hash-only audit
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261104T0410Z.json`
has SHA-256
`C7AE308F2A52349C363C1D3E24697A3FA7318C4A53D5201F68A4FF657C8E392C`; the
full-parser reparse
`data/derived/ndfd_edited_maxt_c1b_v1/capture_full_parser_reparse_asof_20261104T0410Z.json`
reparsed all 110 objects and has SHA-256
`47ADFD857CDC6BB60310BE9B706EE0E6C2530A612B3BC1EF021D7EE66CA76AD5`. The
aligned JSONL
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261104T0410Z.jsonl`
contains 2,664 normalized rows, has no cross-date or LST-midnight rows, and
has SHA-256
`C8A1D5755D41DDB4D56F70D7432DF2E06E7A6AB9C3652B65F9BEFD70A1E35DBE`. Across
109 adjacent transitions, 49/2,232 comparable values changed in 14
transitions; the latest 03:46Z-to-04:06Z transition matched all 24 exact
station/band/interval identities and changed zero values.

The new issue
`YGUZ98_KWBN_202611040406` (sequence 347; 3,137,046 bytes; raw SHA-256
`134a96ae14a90fe61604cdcec37a46e79012bfb8a48971b1fb87bbd75bfb4da9`) was
locally received at `04:09:26.552Z` and parser-complete at `04:09:26.808Z`.
Its GRIB reference/production cycle is `04:30Z`. The separate
`ndfd_candidate_interval_max_v1` adapter accepted 24 rows with
`feature_ready_utc=04:09:27.393Z`; feature batch
`efee7d9cf3a8b0e384fccb139824ad47f87525e898275d43ca8a879d235eef44` has SHA-256
`c72cae6264f00dc93f10515236f84999d3c59310de4cd9770e7e4ddd4997f956`. This
candidate-adapter readiness is not frozen C1+B consumer readiness. Both the
local receipt and candidate-adapter readiness precede the 04:30Z production
cycle, so the issue remains ineligible for decisions before 04:30Z under the
conservative cycle gate.

The full-parser pass binds the new issue into the audited source prefix, while
the candidate adapter's append-only ledger proves its 24-row acceptance and
readiness. Neither creates a shared accepted C1+B event. Frozen C1+B readiness
remains 0/2,544; no labels, Kalshi quotes, outcomes, scores, or edge claims
were used.

## User-directed capture stop and final audit — 2026-11-04 04:23Z

The final two polls after the 04:10Z checkpoint, at `04:14:27.982Z` and
`04:19:28.582Z`, found no new object. The candidate adapter advanced through
source ledger sequence 349 and tail
`4abbf63cf4fcfec8e420b24f553f05a781387e67f034769549a67e983320674a` at
`04:19:32.537Z`. Per user instruction, the #13 collector and its candidate
adapter were then stopped while idle between polls. No other task's collector
was stopped. The planned 75-date collection is incomplete; the last ledger
records six finalized UTC dates and 187 missed-as-of keys. No clean
`SESSION_END` was written because the processes were stopped between polling
iterations; the append-only ledger and objects remain intact. Do not resume
collection without a later owner direction.

The post-stop hash-only audit
`data/derived/ndfd_edited_maxt_c1b_v1/capture_audit_asof_20261104T0423Z.json`
passes on 350 ledger entries, the same 110 verified objects / 346,619,258
bytes, and tail `4abbf63cf4fcfec8e420b24f553f05a781387e67f034769549a67e983320674a`;
its SHA-256 is
`6c7f8bc0259d2372b22dccb643d0945c4e833921b916808315d36b7b7a4bb7a3`. The
04:10Z full-parser audit remains bound to this same 110-object set and verified
all 110 parses. The post-stop alignment
`data/derived/ndfd_edited_maxt_c1b_v1/interval_alignment_asof_20261104T0423Z.jsonl`
reverifies all 110 raw hashes across 2,664 rows, with no cross-date or
LST-midnight rows; its SHA-256 is
`039d1cd126eae07df2259269671e56e0b9a66e4f3f2616922a657fb80f3f6f2f`.

Collection is stopped, not complete, and the evidence remains source-only.
Frozen C1+B readiness remains 0/2,544; this work produced no weather score,
Kalshi quote/outcome score, or market-edge claim. Subsequent model research
should use already-held project data and add no source collection.
